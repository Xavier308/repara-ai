"""Búsqueda de issues por palabras, por parecido al escribir y por significado.

Cada método ordena los resultados a su manera; se juntan con Reciprocal Rank Fusion, que solo
usa la posición y evita comparar puntajes que no son comparables. Un código escrito tal cual
siempre va primero.

Se recorre todo lo que el usuario puede ver, sin índice vectorial: son pocos cientos de issues,
y un índice HNSW con ese filtro devolvería resultados incompletos.
"""

import logging
import re
from collections.abc import Sequence
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, Query
from sqlalchemy import Double, bindparam, cast, func, null, or_, select, text, true, tuple_, update
from sqlalchemy.dialects.postgresql import ARRAY, TEXT
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from repara import embeddings
from repara.access import not_found, own, readable, visible_issue
from repara.db import SessionDep, SessionLocal
from repara.jobs import handler
from repara.models import Issue, Machine, Membership
from repara.schemas import BIGINT_MAX, SearchHit, SearchResult, text_type
from repara.security import CurrentUser

log = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/api", tags=["búsqueda"])

LIMIT = 20
RRF_K = 60
MAX_WORDS = 12
MIN_TRIGRAM = 0.6
# Medidos con 35 consultas en español e inglés sobre los ejemplos: lo que no tiene que ver
# ("receta de arroz") queda por debajo de 0.84.
MIN_COSINE = 0.835
MARGIN = 0.03
BATCH = 16


def split_words(q: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"\w+", q.lower())))[:MAX_WORDS]


def find_codes(q: str) -> list[str]:
    """Trozos con pinta de código (HAAS-001, 0300-0200), sin guiones ni espacios."""
    found = re.findall(r"[^\W_]+(?:[-_.][^\W_]+)*", q.lower())
    codes = (re.sub(r"[-_.]", "", part) for part in found if re.search(r"\d", part))
    return [code for code in dict.fromkeys(codes) if len(code) >= 4][:MAX_WORDS]


# Artículos y preposiciones fuera, en los dos idiomas: para el diccionario español "the" es una
# palabra más y aparecería en todos los resultados.
PARSE = text("""
    SELECT coalesce(array_agg(w), '{}'), string_agg(
        plainto_tsquery('pg_catalog.english', w)::text || ' | '
        || plainto_tsquery('pg_catalog.spanish', w)::text, ' | '
    )
    FROM unnest(:words) AS w
    WHERE to_tsvector('pg_catalog.english', w) <> '' AND to_tsvector('pg_catalog.spanish', w) <> ''
""").bindparams(bindparam("words", type_=ARRAY(TEXT)))

# Un puntaje por método; NULL si ese método no la encuentra.
SCORES = (
    text(
        "EXISTS (SELECT 1 FROM unnest(:codes) AS c WHERE strpos(scope.compact, c) > 0)"
    ).bindparams(bindparam("codes", type_=ARRAY(TEXT))),
    text("""
        CASE WHEN scope.words @@ CAST(:tsquery AS tsquery)
        THEN ts_rank_cd(scope.words, CAST(:tsquery AS tsquery)) END
    """).bindparams(bindparam("tsquery", type_=TEXT)),
    text("""(
        SELECT sum(similarity) FROM (
            SELECT word_similarity(w, scope.head) AS similarity FROM unnest(:long_words) AS w
        ) AS t WHERE similarity >= :min_trigram
    )""").bindparams(
        bindparam("long_words", type_=ARRAY(TEXT)), bindparam("min_trigram", MIN_TRIGRAM, Double)
    ),
    text("CASE WHEN scope.cosine >= :min_cosine THEN scope.cosine END").bindparams(
        bindparam("min_cosine", MIN_COSINE, Double)
    ),
)
WEIGHTS = (1.0, 0.5, 2.0)  # palabras, escritura, significado


def fuse(rows: Sequence[tuple[int, int, bool, *tuple[float | None, ...]]]) -> list[tuple[int, int]]:
    """Reciprocal Rank Fusion. Los códigos exactos van delante."""
    # El modelo siempre encuentra algún parecido: solo cuentan los cercanos al mejor.
    best = max((row[5] for row in rows if row[5] is not None), default=0)
    rows = [(*row[:5], row[5] if row[5] and row[5] >= best - MARGIN else None) for row in rows]
    points = {(row[0], row[1]): 0.0 for row in rows}
    for column, weight in enumerate(WEIGHTS, 3):
        found = sorted((r for r in rows if r[column] is not None), key=lambda r: -r[column])
        rank, previous = 0, None
        for position, row in enumerate(found, 1):
            if row[column] != previous:  # los empates comparten puesto
                rank, previous = position, row[column]
            points[row[0], row[1]] += weight / (RRF_K + rank)
    codes = {(row[0], row[1]) for row in rows if row[2]}
    found = [key for key, value in points.items() if value > 0 or key in codes]
    return sorted(found, key=lambda key: (key not in codes, -points[key], key))[:LIMIT]


def _scope(user_id: int, machine_id: int | None, vector: Any | None, codes: bool) -> Any:
    """Cada issue visible, junto a la máquina en la que se ve (la del template o la propia)."""
    if machine_id is not None:
        where = Machine.id == machine_id
    else:  # un template ya personalizado repetiría los issues que hereda la copia
        fork = aliased(Machine)
        teams = select(Membership.org_id).where(Membership.user_id == user_id)
        forked = select(fork.id).where(
            or_(fork.owner_id == user_id, fork.org_id.in_(teams)), fork.forked_from_id == Machine.id
        )
        where = or_(own(user_id), Machine.is_template & ~forked.exists())
    names = func.concat_ws(" ", Machine.name, Machine.model, Machine.manufacturer)
    head = func.lower(Issue.title + " " + func.array_to_string(Issue.keywords, " "))
    # Sin separadores, para que "1a00 1200" encuentre 1A00-1200. Solo si se busca un código.
    compact = func.translate(func.concat_ws(" ", head, func.lower(Issue.description)), "-_. ", "")
    cosine = (
        1 - Issue.embedding.cosine_distance(vector) if vector is not None else cast(null(), Double)
    )
    return (
        select(
            Issue.id.label("issue_id"),
            Machine.id.label("machine_id"),
            (head + " " + func.lower(names)).label("head"),
            (compact if codes else null()).label("compact"),
            Issue.search.op("||")(
                func.setweight(
                    func.to_tsvector(text("'pg_catalog.simple'::regconfig"), names),
                    text("'B'::\"char\""),
                )
            ).label("words"),
            cosine.label("cosine"),
        )
        .join(Issue, visible_issue(Machine.id, Machine.forked_from_id))
        .where(where)
    )


@router.get("/search")
async def search(
    session: SessionDep,
    user: CurrentUser,
    q: Annotated[text_type(200, 1), Query()],
    machine_id: Annotated[int | None, Query(ge=1, le=BIGINT_MAX)] = None,
) -> SearchResult:
    if machine_id is not None:
        visible = select(Machine.id).where(Machine.id == machine_id, readable(user))
        if await session.scalar(visible) is None:
            raise not_found()
    vector = (await embeddings.embed([q], "query"))[0] if embeddings.is_available() else None
    ranked = await _rank(session, user.id, machine_id, q, vector)
    if not ranked:
        return SearchResult(items=[])
    pairs = await session.execute(
        select(Issue, Machine)
        .join_from(Issue, Machine, true())
        .where(tuple_(Issue.id, Machine.id).in_(ranked))
    )
    found = {(issue.id, machine.id): (issue, machine) for issue, machine in pairs}
    return SearchResult(
        items=[
            SearchHit(
                issue_id=issue.id,
                title=issue.title,
                description=issue.description,
                machine_id=machine.id,
                machine_name=machine.name,
                is_template=machine.is_template,
            )
            for issue, machine in (found[key] for key in ranked if key in found)
        ]
    )


async def _rank(
    session: AsyncSession, user_id: int, machine_id: int | None, q: str, vector: Any | None
) -> list[tuple[int, int]]:
    codes = find_codes(q)
    # MATERIALIZED: si no, Postgres repite los cálculos de cada fila en cada puntaje.
    scope = _scope(user_id, machine_id, vector, bool(codes)).cte("scope")
    scope = scope.prefix_with("MATERIALIZED", dialect="postgresql")
    words, tsquery = (await session.execute(PARSE, {"words": split_words(q)})).one()
    rows = await session.execute(
        select(scope.c.issue_id, scope.c.machine_id, *SCORES),
        {
            "codes": codes,
            "tsquery": tsquery,
            "long_words": [w for w in words if len(w) >= 4],
        },
    )
    return fuse([tuple(row) for row in rows])


def passage(issue: Issue) -> str:
    return "\n".join(filter(None, [issue.title, ", ".join(issue.keywords), issue.description]))


async def embed_passages(issues: Sequence[Issue]) -> Any:
    """Promedia el título y el texto completo: acierta más que cualquiera de los dos solo."""
    titles = await embeddings.embed([i.title for i in issues], "passage")
    texts = await embeddings.embed([passage(i) for i in issues], "passage")
    mean = titles + texts
    return mean / np.linalg.norm(mean, axis=1, keepdims=True)


@handler("embed_issues")
async def embed_issues(payload: dict[str, Any]) -> None:
    """Calcula los vectores que falten. Da igual cuántas veces corra."""
    if not embeddings.is_available():
        log.warning("sin modelo de búsqueda: se busca solo por palabras")
        return
    done = 0
    async with SessionLocal() as session:
        last = 0
        while True:
            missing = select(Issue).where(
                Issue.id > last, Issue.embedding.is_(None), Issue.hidden.is_(False)
            )
            issues = list(await session.scalars(missing.order_by(Issue.id).limit(BATCH)))
            await session.commit()  # sin transacción abierta mientras corre el modelo
            if not issues:
                break
            vectors = await embed_passages(issues)
            for issue, vector in zip(issues, vectors, strict=True):
                # Si el texto cambió mientras tanto, ya hay otro job para la versión nueva.
                await session.execute(
                    update(Issue)
                    .where(
                        Issue.id == issue.id,
                        Issue.title == issue.title,
                        Issue.description == issue.description,
                        Issue.keywords == issue.keywords,
                    )
                    .values(embedding=vector)
                    .execution_options(synchronize_session=False)
                )
            await session.commit()
            last = issues[-1].id
            done += len(issues)
    if done:
        log.info("vectores calculados: %s", done)
