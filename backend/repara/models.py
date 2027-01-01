from datetime import date, datetime
from typing import Annotated, Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TEXT, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

PK = Annotated[int, mapped_column(BigInteger, Identity(), primary_key=True)]
CreatedAt = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now())]


def fk(target: str, ondelete: str = "CASCADE", **kwargs: Any) -> Any:
    return mapped_column(BigInteger, ForeignKey(target, ondelete=ondelete), **kwargs)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "CASE WHEN is_guest THEN email IS NULL AND password_hash IS NULL"
            " ELSE email IS NOT NULL AND password_hash IS NOT NULL END",
            name="credentials",
        ),
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )

    id: Mapped[PK]
    email: Mapped[str | None]
    password_hash: Mapped[str | None]
    is_guest: Mapped[bool] = mapped_column(server_default=text("false"))
    name: Mapped[str | None]  # con el que firma sus reparaciones
    # Va dentro del token: al subirla, los tokens anteriores dejan de servir.
    session_version: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[CreatedAt]


class EmailCode(Base):
    """Último código enviado a un email. Se borra al día siguiente."""

    __tablename__ = "email_codes"

    email: Mapped[str] = mapped_column(primary_key=True)
    code_hash: Mapped[str | None]  # NULL: ya se usó o no se pudo enviar
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    sends: Mapped[int] = mapped_column(server_default=text("1"))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[CreatedAt]


class Organization(Base):
    """Equipo que comparte máquinas."""

    __tablename__ = "organizations"

    id: Mapped[PK]
    name: Mapped[str]
    is_demo: Mapped[bool] = mapped_column(server_default=text("false"))  # ver repara/demo.py
    scenario: Mapped[str | None]  # cuál de los ejemplos es
    created_at: Mapped[CreatedAt]


class Membership(Base):
    """Rol de una persona en un equipo. Lo que puede cada rol está en repara/access.py."""

    __tablename__ = "memberships"
    __table_args__ = (CheckConstraint("role IN ('admin', 'technician', 'learner')", name="role"),)

    org_id: Mapped[int] = fk("organizations.id", primary_key=True, autoincrement=False)
    user_id: Mapped[int] = fk("users.id", primary_key=True, autoincrement=False, index=True)
    role: Mapped[str]
    # Permisos extra que el admin le da a un técnico.
    can_delete: Mapped[bool] = mapped_column(server_default=text("false"))
    can_invite: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[CreatedAt]


class Invitation(Base):
    """Invitación pendiente. La acepta quien entre con ese email; al aceptarla se borra."""

    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'technician', 'learner')", name="role"),
        CheckConstraint("email = lower(email)", name="email"),
        UniqueConstraint("org_id", "email"),
        Index("ix_invitations_email", "email"),
    )

    id: Mapped[PK]
    org_id: Mapped[int] = fk("organizations.id")
    email: Mapped[str]
    role: Mapped[str]
    invited_by: Mapped[int | None] = fk("users.id", "SET NULL", index=True)
    created_at: Mapped[CreatedAt]


class Machine(Base):
    """Máquina de un usuario o de un equipo, o template (sin dueño y de solo lectura)."""

    __tablename__ = "machines"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(owner_id, org_id) = CASE WHEN is_template THEN 0 ELSE 1 END",
            name="template_owner",
        ),
        UniqueConstraint("owner_id", "forked_from_id"),
        UniqueConstraint("org_id", "forked_from_id"),
        Index("ix_machines_org_id_id", "org_id", "id"),
        Index("ix_machines_owner_id_id", "owner_id", "id"),
    )

    id: Mapped[PK]
    owner_id: Mapped[int | None] = fk("users.id")
    org_id: Mapped[int | None] = fk("organizations.id")
    forked_from_id: Mapped[int | None] = fk("machines.id", "SET NULL", index=True)
    is_template: Mapped[bool] = mapped_column(server_default=text("false"))
    seed_key: Mapped[str | None] = mapped_column(unique=True)
    name: Mapped[str]
    model: Mapped[str]
    series: Mapped[str | None]
    manufacturer: Mapped[str | None]
    category: Mapped[str | None]
    department: Mapped[str | None]
    machine_type: Mapped[str | None]
    description: Mapped[str | None]
    training_months: Mapped[int | None]  # cada cuánto se renueva el entrenamiento
    sources: Mapped[list[dict[str, str]]] = mapped_column(  # de internet, ver research.py
        JSONB, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[CreatedAt]

    issues: Mapped[list["Issue"]] = relationship(order_by="Issue.id", lazy="raise")


class Activity(Base):
    """Qué hizo cada quien en un equipo. Ver repara/activity.py.

    Guarda los nombres además de los ids: sigue leyéndose bien aunque se borre la máquina o la
    cuenta.
    """

    __tablename__ = "activity"
    __table_args__ = (Index("ix_activity_org_id_id", "org_id", "id"),)

    id: Mapped[PK]
    org_id: Mapped[int] = fk("organizations.id")
    user_id: Mapped[int | None] = fk("users.id", "SET NULL", index=True)
    actor: Mapped[str]
    action: Mapped[str]
    machine_id: Mapped[int | None] = fk("machines.id", "SET NULL", index=True)
    machine_name: Mapped[str | None]
    subject: Mapped[str | None]  # la falla, el archivo o la persona
    value: Mapped[str | None]  # el rol nuevo, por ejemplo
    created_at: Mapped[CreatedAt]


class Issue(Base):
    """Falla de una máquina.

    En una máquina personalizada, `overrides_issue_id` señala el issue del template al que
    este reemplaza. Con `hidden` solo lo oculta: es como el usuario "borra" uno heredado.
    """

    __tablename__ = "issues"
    __table_args__ = (UniqueConstraint("machine_id", "overrides_issue_id"),)

    id: Mapped[PK]
    machine_id: Mapped[int] = fk("machines.id")
    created_by: Mapped[int | None] = fk("users.id", "SET NULL", index=True)
    overrides_issue_id: Mapped[int | None] = fk("issues.id", "SET NULL", index=True)
    hidden: Mapped[bool] = mapped_column(server_default=text("false"))
    seed_key: Mapped[str | None] = mapped_column(unique=True)
    title: Mapped[str]
    description: Mapped[str] = mapped_column(server_default="")
    keywords: Mapped[list[str]] = mapped_column(ARRAY(TEXT), server_default=text("'{}'"))
    sources: Mapped[list[dict[str, str]]] = mapped_column(  # de internet, ver research.py
        JSONB, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[CreatedAt]
    # Solo para buscar (repara/search.py). Un trigger borra el vector si cambia el texto y
    # encola el job que lo calcula. `deferred`: no se cargan al leer un issue.
    search: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("issue_tsvector(title, description, keywords)", persisted=True),
        deferred=True,
    )
    embedding: Mapped[Any | None] = mapped_column(Vector(384), deferred=True)

    solutions: Mapped[list["Solution"]] = relationship(order_by="Solution.id", lazy="raise")


class Solution(Base):
    __tablename__ = "solutions"

    id: Mapped[PK]
    issue_id: Mapped[int] = fk("issues.id", index=True)
    title: Mapped[str]
    description: Mapped[str] = mapped_column(server_default="")
    difficulty: Mapped[str | None]
    est_time: Mapped[str | None]

    steps: Mapped[list["Step"]] = relationship(order_by="Step.position", lazy="raise")


class Step(Base):
    __tablename__ = "steps"
    __table_args__ = (
        # Diferible: permite intercambiar posiciones dentro de una transacción.
        UniqueConstraint("solution_id", "position", deferrable=True, initially="DEFERRED"),
    )

    id: Mapped[PK]
    solution_id: Mapped[int] = fk("solutions.id")
    position: Mapped[int]
    text: Mapped[str]


class Repair(Base):
    """Reparación o mantenimiento que alguien hizo y firmó. Ver repara/repairs.py.

    La firma y el título de la falla se copian: el registro no cambia aunque la persona se vaya,
    se cambie el nombre o se edite la falla.
    """

    __tablename__ = "repairs"
    __table_args__ = (
        CheckConstraint("kind IN ('repair', 'maintenance')", name="kind"),
        Index("ix_repairs_machine_id_done_at", "machine_id", "done_at", "id"),
    )

    id: Mapped[PK]
    machine_id: Mapped[int] = fk("machines.id")
    issue_id: Mapped[int | None] = fk("issues.id", "SET NULL", index=True)
    issue_title: Mapped[str | None]
    user_id: Mapped[int | None] = fk("users.id", "SET NULL", index=True)
    signed_name: Mapped[str]
    signed_email: Mapped[str | None]
    kind: Mapped[str]
    summary: Mapped[str]
    resolved: Mapped[bool]
    minutes: Mapped[int | None]
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[CreatedAt]

    notes: Mapped[list["RepairNote"]] = relationship(order_by="RepairNote.id", lazy="raise")


class RepairNote(Base):
    """Lo que se añade después. No se edita ni se borra."""

    __tablename__ = "repair_notes"

    id: Mapped[PK]
    repair_id: Mapped[int] = fk("repairs.id", index=True)
    user_id: Mapped[int | None] = fk("users.id", "SET NULL", index=True)
    signed_name: Mapped[str]
    signed_email: Mapped[str | None]
    text: Mapped[str]
    created_at: Mapped[CreatedAt]


class TrainingItem(Base):
    """Tarea del checklist de una máquina de equipo. Ver repara/training.py."""

    __tablename__ = "training_items"
    __table_args__ = (Index("ix_training_items_machine_id", "machine_id", "position"),)

    id: Mapped[PK]
    machine_id: Mapped[int] = fk("machines.id")
    position: Mapped[int]
    section: Mapped[str] = mapped_column(server_default="")
    text: Mapped[str]


class Signoff(Base):
    """Alguien firmó que una persona aprendió una tarea.

    Renovar añade otra fila. Los textos se copian: consta lo que se firmó ese día, aunque después
    cambie el checklist.
    """

    __tablename__ = "signoffs"
    __table_args__ = (
        CheckConstraint("trainee_id <> trainer_id", name="not_self"),
        Index("ix_signoffs_machine_id", "machine_id", "trainee_id", "id"),
    )

    id: Mapped[PK]
    machine_id: Mapped[int] = fk("machines.id")
    item_id: Mapped[int | None] = fk("training_items.id", "SET NULL", index=True)
    item_text: Mapped[str]
    trainee_id: Mapped[int | None] = fk("users.id", "SET NULL", index=True)
    trainee_name: Mapped[str]
    trainer_id: Mapped[int | None] = fk("users.id", "SET NULL", index=True)
    signed_name: Mapped[str]
    signed_email: Mapped[str | None]
    created_at: Mapped[CreatedAt]


class File(Base):
    """Archivo en el bucket, unido a una máquina, un issue, un paso o una reparación.

    Al borrar la fila (también en cascada), un trigger encola el borrado del objeto.
    """

    __tablename__ = "files"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(machine_id, issue_id, step_id, repair_id) = 1", name="one_parent"
        ),
        CheckConstraint("status IN ('pending', 'ready')", name="status"),
    )

    id: Mapped[PK]
    owner_id: Mapped[int | None] = fk("users.id", index=True)
    machine_id: Mapped[int | None] = fk("machines.id", index=True)
    issue_id: Mapped[int | None] = fk("issues.id", index=True)
    step_id: Mapped[int | None] = fk("steps.id", index=True)
    repair_id: Mapped[int | None] = fk("repairs.id", index=True)
    storage_key: Mapped[str] = mapped_column(unique=True)
    filename: Mapped[str]
    mime: Mapped[str]
    size: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(server_default="pending")
    # Crédito de una foto de internet. Ver repara/photos.py.
    source: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[CreatedAt]


class Document(Base):
    """Lectura de un manual. Ver repara/documents.py."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("status IN ('processing', 'ready', 'failed')", name="status"),
        CheckConstraint(
            "index_status IN ('none', 'processing', 'ready', 'failed')", name="index_status"
        ),
    )

    file_id: Mapped[int] = fk("files.id", primary_key=True, autoincrement=False)
    status: Mapped[str] = mapped_column(server_default="processing")
    page_count: Mapped[int | None]  # NULL: todavía no se ha abierto
    pages_read: Mapped[int] = mapped_column(server_default="0")
    error: Mapped[str | None]  # password, damaged, too_long o internal
    sha256: Mapped[str | None] = mapped_column(index=True)  # del PDF completo
    copied: Mapped[bool] = mapped_column(server_default=text("false"))  # de otro PDF idéntico
    # De qué máquina es, y si parece de otra y nadie lo ha confirmado. Ver manual_check.py.
    about: Mapped[str | None]
    mismatch: Mapped[bool] = mapped_column(server_default=text("false"))
    language: Mapped[str | None]  # el de la pantalla al subirlo, para el email
    notify: Mapped[bool] = mapped_column(server_default=text("false"))  # ver repara/notices.py
    # Índice de secciones. Ver repara/sections.py. `none`: sin clave o pasó el límite diario.
    has_outline: Mapped[bool] = mapped_column(server_default=text("false"))
    index_status: Mapped[str] = mapped_column(server_default="none")
    indexed_pages: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[CreatedAt]


class DocumentPage(Base):
    """Texto de una página.

    `source`: text (venía en el PDF), scan (espera el OCR), ocr (ya leída) o skipped
    (escaneada, pero sin leer: pasó el límite o no hay OCR instalado).
    """

    __tablename__ = "document_pages"
    __table_args__ = (
        CheckConstraint("source IN ('text', 'scan', 'ocr', 'skipped')", name="source"),
    )

    file_id: Mapped[int] = fk("documents.file_id", primary_key=True, autoincrement=False)
    page_no: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    text: Mapped[str]
    source: Mapped[str]
    search: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("page_tsvector(text)", persisted=True), deferred=True
    )


class DocumentSection(Base):
    """Sección de un manual. Se ordenan por página de inicio y luego por id."""

    __tablename__ = "document_sections"

    id: Mapped[PK]
    file_id: Mapped[int] = fk("documents.file_id", index=True)
    title: Mapped[str]
    level: Mapped[int]  # 1 es un capítulo
    page_start: Mapped[int]
    page_end: Mapped[int]
    summary: Mapped[str] = mapped_column(server_default="")


class QuizQuestion(Base):
    """Pregunta de repaso sacada de una página de un manual. Ver repara/quiz.py.

    Es del manual y no de la persona: las de los ejemplos se crean una vez y sirven para todos.
    """

    __tablename__ = "quiz_questions"
    __table_args__ = (
        CheckConstraint("correct BETWEEN 0 AND 3", name="correct"),
        Index("ix_quiz_questions_file_id", "file_id", "language", "page"),
    )

    id: Mapped[PK]
    file_id: Mapped[int] = fk("documents.file_id")
    language: Mapped[str]
    page: Mapped[int]
    question: Mapped[str]
    options: Mapped[list[str]] = mapped_column(ARRAY(TEXT))
    correct: Mapped[int]
    explanation: Mapped[str]
    quote: Mapped[str]  # la frase del manual que la sostiene
    created_at: Mapped[CreatedAt]


class QuizMemory(Base):
    """Cómo lleva una persona cada pregunta, y cuándo le toca otra vez."""

    __tablename__ = "quiz_memory"

    user_id: Mapped[int] = fk("users.id", primary_key=True, autoincrement=False)
    question_id: Mapped[int] = fk(
        "quiz_questions.id", primary_key=True, autoincrement=False, index=True
    )
    streak: Mapped[int] = mapped_column(server_default="0")  # aciertos seguidos
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    hidden: Mapped[bool] = mapped_column(server_default=text("false"))  # dijo que está mal


class ChatMessage(Base):
    """Conversación de un usuario con el asistente sobre una máquina. Ver repara/assistant.py."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        Index("ix_chat_messages_user_id", "user_id", "machine_id", "id"),
    )

    id: Mapped[PK]
    user_id: Mapped[int] = fk("users.id")
    machine_id: Mapped[int] = fk("machines.id", index=True)
    role: Mapped[str]
    content: Mapped[str]  # [[1]] señala la primera de `citations`
    citations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    # Falla que propone guardar. No se guarda sola: el usuario la revisa en el formulario.
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Resumen para leer en voz alta. Vacío en las preguntas.
    spoken: Mapped[str] = mapped_column(server_default="")
    created_at: Mapped[CreatedAt]


class ChatUsage(Base):
    """Preguntas por día. Aparte de los mensajes: borrar la conversación no las devuelve."""

    __tablename__ = "chat_usage"

    user_id: Mapped[int] = fk("users.id", primary_key=True, autoincrement=False)
    day: Mapped[date] = mapped_column(primary_key=True, index=True)
    questions: Mapped[int]
    recordings: Mapped[int] = mapped_column(server_default="0")  # ver repara/voice.py
    speeches: Mapped[int] = mapped_column(server_default="0")
    researches: Mapped[int] = mapped_column(server_default="0")  # ver repara/research.py


class Evaluation(Base):
    """Una pasada de preguntas de prueba al asistente. Ver repara/evaluation."""

    __tablename__ = "evaluations"

    id: Mapped[PK]
    name: Mapped[str] = mapped_column(unique=True)
    model: Mapped[str]
    judge: Mapped[str]
    created_at: Mapped[CreatedAt]


class EvaluationAnswer(Base):
    __tablename__ = "evaluation_answers"

    evaluation_id: Mapped[int] = fk("evaluations.id", primary_key=True, autoincrement=False)
    key: Mapped[str] = mapped_column(primary_key=True)
    answer: Mapped[str]
    cited: Mapped[list[int]] = mapped_column(ARRAY(Integer))  # páginas del manual esperado
    verdict: Mapped[str]
    reason: Mapped[str]
    seconds: Mapped[float]
    cost: Mapped[float]  # en dólares, sin contar al juez
    judge_cost: Mapped[float]


class Job(Base):
    """Cola de trabajos en Postgres. Ver repara/jobs.py."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'running', 'done', 'failed')", name="status"),
        Index(
            "ix_jobs_active", "run_after", postgresql_where=text("status IN ('pending', 'running')")
        ),
    )

    id: Mapped[PK]
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default="0")
    max_attempts: Mapped[int] = mapped_column(server_default="3")
    priority: Mapped[int] = mapped_column(server_default="0")  # el menor va primero
    error: Mapped[str | None]
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[CreatedAt]
