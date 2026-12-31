import hashlib

import numpy as np
import pytest
from sqlalchemy import func, select, text

from repara import embeddings, search
from repara.config import Settings, get_settings
from repara.models import Issue, Job
from repara.worker import run_once
from tests.test_templates import fork

DATA = [
    (
        "Printer",
        [
            (
                "First layer does not stick",
                "The print lifts off the plate.",
                ["adhesion", "HMS-0300"],
            ),
            (
                "Clogged nozzle",
                "No filament comes out of the hotend.",
                ["clog", "1A00-1200-0002-0011"],
            ),
        ],
    ),
    (
        "Espresso",
        [
            ("No steam", "The wand does not release steam.", ["wand"]),
            ("Baja presión de agua", "La bomba no llega a la presión.", ["bomba"]),
        ],
    ),
]


@pytest.fixture
async def templates(session):
    """Dos templates. Devuelve {título: id del issue} y {nombre: id de la máquina}."""
    from repara.models import Machine

    machines = {}
    for name, issues in DATA:
        machine = Machine(name=name, model="X1", is_template=True)
        session.add(machine)
        await session.flush()
        machines[name] = machine.id
        session.add_all(
            Issue(machine_id=machine.id, title=t, description=d, keywords=k) for t, d, k in issues
        )
    await session.commit()
    return machines


async def find(client, q, **params):
    r = await client.get("/api/search", params={"q": q, **params})
    assert r.status_code == 200, r.text
    return [hit["title"] for hit in r.json()["items"]]


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("nozzles", "Clogged nozzle"),  # raíz de la palabra
        ("nozle", "Clogged nozzle"),  # error al escribir
        ("the layer is not sticking", "First layer does not stick"),
        ("presion baja", "Baja presión de agua"),  # sin acentos
        ("0002-0011", "Clogged nozzle"),  # código incompleto
        ("1a00 1200", "Clogged nozzle"),
        ("espresso wand", "No steam"),  # máquina y palabra
    ],
)
async def test_finds_by_words(ana, templates, q, expected):
    assert (await find(ana, q))[0] == expected


async def test_ignores_articles_and_unrelated_words(ana, templates):
    assert await find(ana, "the") == []
    assert await find(ana, "de la") == []
    assert await find(ana, "zzzz") == []
    assert await find(ana, "!!! ' & | : *") == []


async def test_limits(ana, client, templates):
    assert (await client.get("/api/search", params={"q": "x"})).status_code == 401
    assert (await ana.get("/api/search", params={"q": " "})).status_code == 422
    assert (await ana.get("/api/search", params={"q": "x" * 201})).status_code == 422


async def test_other_users_are_invisible(ana, new_user, templates):
    bob = await new_user()
    machine = (await bob.post("/api/machines", json={"name": "Torno", "model": "T"})).json()["id"]
    await bob.post(f"/api/machines/{machine}/issues", json={"title": "Vibración del husillo"})
    assert await find(bob, "husillo") == ["Vibración del husillo"]
    assert await find(ana, "husillo") == []
    r = await ana.get("/api/search", params={"q": "husillo", "machine_id": machine})
    assert r.status_code == 404


async def test_fork_replaces_the_template(ana, templates):
    mine = await fork(ana, templates["Printer"])
    hits = (await ana.get("/api/search", params={"q": "nozzle"})).json()["items"]
    assert [(h["machine_id"], h["is_template"]) for h in hits] == [(mine, False)]

    # La copia editada ocupa el lugar de la original, y la borrada no sale.
    r = await ana.patch(f"/api/issues/{hits[0]['issue_id']}", json={"title": "Boquilla tapada"})
    assert await find(ana, "nozzle") == []
    assert await find(ana, "boquilla") == ["Boquilla tapada"]
    await ana.delete(f"/api/issues/{r.json()['id']}")
    assert await find(ana, "boquilla") == []


async def test_only_one_machine(ana, templates):
    assert await find(ana, "steam", machine_id=templates["Printer"]) == []
    assert await find(ana, "steam", machine_id=templates["Espresso"]) == ["No steam"]


async def test_query_budget(ana, templates, count_queries):
    with count_queries() as seen:
        await find(ana, "nozzle", machine_id=templates["Printer"])
    assert len(seen) <= 5


# --- Significado ---

CONCEPTS = [("stick", "pega", "adhesion"), ("steam", "vapor"), ("nozzle", "boquilla"), ("agua",)]


@pytest.fixture
def fake_model(monkeypatch):
    """Un vector por concepto: suficiente para probar todo menos la calidad del modelo."""
    calls = []

    async def embed(texts, kind):
        calls.append((kind, list(texts)))
        out = np.zeros((len(texts), 384), dtype=np.float32)
        for row, value in zip(out, texts, strict=True):
            for n, words in enumerate(CONCEPTS):
                row[n] = any(w in value.lower() for w in words)
            row[300] = 0 if row.any() else 1
            row /= np.linalg.norm(row)
        return out

    monkeypatch.setattr(embeddings, "is_available", lambda: True)
    monkeypatch.setattr(embeddings, "embed", embed)
    return calls


async def run_jobs():
    while await run_once():
        pass


async def test_finds_by_meaning_in_another_language(ana, templates, fake_model):
    assert await find(ana, "no se pega") == []  # aún sin vectores
    await run_jobs()
    assert await find(ana, "no se pega") == ["First layer does not stick"]
    assert await find(ana, "sale poco vapor") == ["No steam"]


async def test_edit_recomputes_only_that_vector(ana, session, templates, fake_model):
    await fork(ana, templates["Printer"])
    await run_jobs()
    hit = (await ana.get("/api/search", params={"q": "nozzle"})).json()["items"][0]
    fake_model.clear()
    await ana.patch(f"/api/issues/{hit['issue_id']}", json={"title": "Sale vapor"})
    await run_jobs()
    embedded = [t for kind, texts in fake_model for t in texts if kind == "passage"]
    assert len(embedded) == 2  # su título y su texto completo
    assert all(t.startswith("Sale vapor") for t in embedded)
    missing = select(func.count()).select_from(Issue).where(Issue.embedding.is_(None))
    assert await session.scalar(missing) == 0


async def test_unchanged_text_keeps_the_vector(session, templates, fake_model):
    await run_jobs()
    await session.execute(text("UPDATE issues SET title = title"))
    await session.commit()
    missing = select(func.count()).select_from(Issue).where(Issue.embedding.is_(None))
    assert await session.scalar(missing) == 0


async def test_edit_during_the_job_is_not_overwritten(session, templates, fake_model, monkeypatch):
    original = embeddings.embed

    async def slow(texts, kind):
        async with search.SessionLocal() as other:
            await other.execute(text("UPDATE issues SET title = 'Otra' WHERE title = 'No steam'"))
            await other.commit()
        return await original(texts, kind)

    monkeypatch.setattr(embeddings, "embed", slow)
    await search.embed_issues({})
    embedding = select(Issue.embedding).where(Issue.title == "Otra")
    assert await session.scalar(embedding) is None
    pending = select(func.count()).select_from(Job).where(Job.kind == "embed_issues")
    assert await session.scalar(pending) >= 1


async def test_without_model_the_job_does_not_fail(session, templates):
    await run_jobs()
    assert set(await session.scalars(select(Job.status))) == {"done"}


def test_fuse_puts_exact_codes_first():
    rows = [
        (1, 1, False, 0.9, 1.0, 0.95),
        (2, 1, True, None, None, None),
        (3, 1, False, *[None] * 3),
    ]
    assert search.fuse(rows) == [(2, 1), (1, 1)]


MODEL = Settings.model_fields["model_dir"].default


@pytest.mark.skipif(not (MODEL / "model.onnx").is_file(), reason="python -m repara.embeddings")
async def test_real_model(ana, templates, monkeypatch):
    """Con el modelo de verdad: español contra textos en inglés, y nada si no viene al caso."""
    monkeypatch.setattr(get_settings(), "model_dir", MODEL)
    await run_jobs()
    assert (await find(ana, "la primera capa no se pega"))[0] == "First layer does not stick"
    assert (await find(ana, "no sale vapor"))[0] == "No steam"
    assert await find(ana, "receta de arroz con pollo") == []
    embeddings.unload()
    assert embeddings._loaded is None


def test_download_rejects_other_files(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.bin").write_bytes(b"hola")
    sha256 = hashlib.sha256(b"hola").hexdigest()
    monkeypatch.setattr(embeddings, "SOURCE", source.as_uri())
    monkeypatch.setattr(embeddings, "FILES", {"a": ("a.bin", sha256)})
    embeddings.download(tmp_path / "ok")
    assert (tmp_path / "ok" / "a").read_bytes() == b"hola"
    monkeypatch.setattr(embeddings, "FILES", {"a": ("a.bin", "0" * 64)})
    with pytest.raises(ValueError):
        embeddings.download(tmp_path / "bad")
    assert not (tmp_path / "bad" / "a").exists()
