"""Búsqueda por palabras dentro de los manuales de una máquina.

La usa el asistente. Cada palabra pesa según lo rara que sea en esos manuales, así que "102"
cuenta más que "machine". No hace falta índice: se recorren solo los manuales de una máquina
(unos 20 ms con 1,300 páginas).
"""

import math
import re
from typing import Any, NamedTuple

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, BIGINT, TEXT
from sqlalchemy.ext.asyncio import AsyncSession

from repara.search import split_words

MAX_PAGES = 6
MAX_SECTIONS = 6
SNIPPET = 400


class PageHit(NamedTuple):
    file_id: int
    page: int
    snippet: str


class SectionHit(NamedTuple):
    file_id: int
    title: str
    page_start: int
    page_end: int
    summary: str


# Cada palabra, en los dos idiomas. Las que no significan nada quedan vacías y no cuentan.
WORDS = """
    WITH words AS MATERIALIZED (
        SELECT array_agg(q ORDER BY n) AS queries FROM (
            SELECT n, plainto_tsquery('pg_catalog.english', w)
                || plainto_tsquery('pg_catalog.spanish', w) AS q
            FROM unnest(:words) WITH ORDINALITY AS t (w, n)
            WHERE to_tsvector('pg_catalog.english', w) <> ''
                AND to_tsvector('pg_catalog.spanish', w) <> ''
        ) AS parsed
    )
"""
PAGES = text(
    WORDS
    + """
    SELECT file_id, page_no,
        ARRAY(SELECT p.search @@ q FROM unnest(words.queries) AS q) AS matches,
        EXISTS (
            SELECT 1 FROM unnest(:codes) AS c
            WHERE strpos(translate(lower(p.text), '-_. ', ''), c) > 0
        ) AS code
    FROM document_pages AS p, words WHERE p.file_id = ANY(:files)
    """
)
SECTIONS = text(
    WORDS
    + """
    SELECT file_id, id,
        ARRAY(SELECT page_tsvector(s.title || ' ' || s.summary) @@ q
              FROM unnest(words.queries) AS q) AS matches,
        EXISTS (
            SELECT 1 FROM unnest(:codes) AS c
            WHERE strpos(translate(lower(s.title || ' ' || s.summary), '-_. ', ''), c) > 0
        ) AS code
    FROM document_sections AS s, words WHERE s.file_id = ANY(:files)
    """
)
TYPES = (
    bindparam("words", type_=ARRAY(TEXT)),
    bindparam("codes", type_=ARRAY(TEXT)),
    bindparam("files", type_=ARRAY(BIGINT)),
)
PAGES, SECTIONS = PAGES.bindparams(*TYPES), SECTIONS.bindparams(*TYPES)


def find_codes(query: str) -> list[str]:
    """E-10, 0300-0200 o SV102, sin separadores. Un número suelto ya cuenta como palabra."""
    parts = re.findall(r"[^\W_]+(?:[-_.][^\W_]+)*", query.lower())
    mixed = (p for p in parts if re.search(r"\d", p) and re.search(r"[^\W\d_]|[-_.]", p))
    return [c for c in (re.sub(r"[-_.]", "", p) for p in mixed) if len(c) >= 3][:5]


def best(rows: list[Any], limit: int) -> list[tuple[int, int]]:
    """Las claves con más palabras de la consulta, primero las que traen el código exacto."""
    if not rows:
        return []
    width = len(rows[0].matches)
    counts = [sum(row.matches[i] for row in rows) for i in range(width)]
    weights = [math.log(1 + len(rows) / n) if n else 0.0 for n in counts]
    scored = [
        (row.code, sum(w for w, hit in zip(weights, row.matches, strict=True) if hit), row)
        for row in rows
    ]
    found = sorted((s for s in scored if s[0] or s[1] > 0), key=lambda s: (-s[0], -s[1], s[2][:2]))
    return [(row[0], row[1]) for _, _, row in found[:limit]]


def cut(content: str, words: list[str]) -> str:
    """El trozo de la página donde caen más palabras de la consulta."""
    lowered = content.lower()
    stems = [w[: max(4, len(w) - 2)] for w in words if len(w) > 2]
    spots = [m.start() for stem in stems for m in re.finditer(re.escape(stem), lowered)]
    window = SNIPPET * 3 // 4
    start = max(spots, key=lambda s: sum(s <= o < s + window for o in spots), default=0)
    start = max(0, start - SNIPPET // 4)
    return re.sub(r"\.{4,}", "…", " ".join(content[start : start + SNIPPET].split()))


async def search_manuals(
    session: AsyncSession, files: list[int], query: str
) -> tuple[list[SectionHit], list[PageHit]]:
    words = split_words(query)
    values = {"words": words, "codes": find_codes(query), "files": files}
    top_sections = best((await session.execute(SECTIONS, values)).all(), MAX_SECTIONS)
    top_pages = best((await session.execute(PAGES, values)).all(), MAX_PAGES)

    rows = await session.execute(
        text(
            "SELECT file_id, id, title, page_start, page_end, summary"
            " FROM document_sections WHERE id = ANY(:ids)"
        ).bindparams(bindparam("ids", [id for _, id in top_sections], ARRAY(BIGINT)))
    )
    sections = {row.id: SectionHit(row[0], *row[2:]) for row in rows}
    pages = []
    for file_id, page in top_pages:
        content = await session.scalar(
            text("SELECT text FROM document_pages WHERE file_id = :f AND page_no = :p"),
            {"f": file_id, "p": page},
        )
        pages.append(PageHit(file_id, page, cut(content or "", words)))
    return [sections[id] for _, id in top_sections if id in sections], pages
