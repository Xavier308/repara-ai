from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Path
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

BIGINT_MAX = 2**63 - 1


def no_nul(value: str) -> str:
    if "\x00" in value:  # Postgres no admite este carácter en texto
        raise ValueError("Contiene un carácter no permitido")
    return value


def text_type(max_length: int, min_length: int = 0):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length),
        AfterValidator(no_nul),
    ]


Name = text_type(100, 1)
Title = text_type(200, 1)
Short = text_type(100)
Long = text_type(10_000)
StepText = text_type(5_000, 1)
Keyword = text_type(50, 1)


def web_address(value: str) -> str:
    """Se muestra como enlace: nada de `javascript:` ni direcciones sin servidor."""
    try:
        parts = urlsplit(value)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("No es una dirección web")
    return value


WebAddress = Annotated[text_type(2_000, 1), AfterValidator(web_address)]
Difficulty = Literal["easy", "medium", "hard"]
Id = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
BodyId = Annotated[int, Field(ge=1, le=BIGINT_MAX)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Cuentas ---

PersonName = text_type(80, 1)

NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=128)]


class Register(Input):
    email: EmailStr
    password: NewPassword


class CodeRequest(Input):
    email: EmailStr
    language: Literal["es", "en"] = "en"


class Confirm(CodeRequest):
    password: NewPassword
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class AuthOptions(BaseModel):
    email_codes: bool
    report_email: str | None  # para pedir que se quite una foto


class Login(Input):
    email: Annotated[str, StringConstraints(max_length=320), AfterValidator(no_nul)]
    password: Annotated[str, StringConstraints(max_length=128)]


class UserPatch(Input):
    name: PersonName


class UserOut(Output):
    id: int
    name: str | None
    email: str | None
    is_guest: bool


class Session(BaseModel):
    token: str
    user: UserOut


# --- Archivos ---


class FileCreate(Input):
    machine_id: BodyId | None = None
    issue_id: BodyId | None = None
    step_id: BodyId | None = None
    repair_id: BodyId | None = None
    on_machine_id: BodyId | None = None  # si el issue o el paso es heredado, en qué máquina
    filename: text_type(255, 1)
    mime: Literal["image/jpeg", "image/png", "image/webp", "application/pdf"]
    size: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def one_parent(self) -> "FileCreate":
        parents = (self.machine_id, self.issue_id, self.step_id, self.repair_id)
        if sum(v is not None for v in parents) != 1:
            raise ValueError("Indica exactamente uno: machine_id, issue_id, step_id o repair_id")
        return self


class Upload(BaseModel):
    """El navegador envía `fields` y luego el archivo en un POST multipart a `url`."""

    file_id: int
    url: str
    fields: dict[str, str]


class Reading(Output):
    """Lectura de un manual. Lista con menos páginas leídas que el total: quedó parcial."""

    status: Literal["processing", "ready", "failed"]
    page_count: int | None
    pages_read: int
    error: str | None
    index_status: Literal["none", "processing", "ready", "failed"]
    indexed_pages: int
    notify: bool  # se avisará por email al terminar
    about: str | None  # de qué máquina es, según sus primeras páginas
    mismatch: bool  # parece de otra, y no se usa hasta confirmarlo


class SectionOut(Output):
    title: str
    level: int
    page_start: int
    page_end: int
    summary: str


class Source(BaseModel):
    """Página de internet de donde salió algo."""

    title: text_type(300) = ""
    url: WebAddress


class PhotoSource(BaseModel):
    """Crédito de una foto de internet."""

    page: WebAddress
    credit: text_type(200, 1)
    license: text_type(100) | None = None  # solo las libres
    license_url: WebAddress | None = None


class PhotoOption(BaseModel):
    token: str  # permiso para copiarla
    url: str
    source: PhotoSource


class PhotoChoice(Input):
    token: Annotated[str, StringConstraints(min_length=1, max_length=8_000)]


class FileOut(BaseModel):
    id: int
    filename: str
    mime: str
    size: int
    url: str | None
    shared: bool  # viene del template: el usuario no puede borrarlo
    reading: Reading | None = None  # solo en los manuales
    source: PhotoSource | None = None  # solo en las fotos de internet


# --- Pasos, soluciones, issues y máquinas ---
# En los modelos *Patch los campos obligatorios usan default None solo para detectar
# que no se enviaron: un null explícito se rechaza.


class StepIn(Input):
    text: StepText


class StepOrder(Input):
    step_ids: Annotated[list[BodyId], Field(max_length=500)]


class StepOut(Output):
    id: int
    position: int
    text: str
    files: list[FileOut] = []


class SolutionBase(Input):
    description: Long = ""
    difficulty: Difficulty | None = None
    est_time: Short | None = None


class SolutionCreate(SolutionBase):
    title: Title
    steps: Annotated[list[StepText], Field(max_length=100)] = []


class SolutionPatch(SolutionBase):
    title: Title = None


class SolutionOut(Output):
    id: int
    title: str
    description: str
    difficulty: str | None
    est_time: str | None
    steps: list[StepOut]


class IssueBase(Input):
    description: Long = ""
    keywords: Annotated[list[Keyword], Field(max_length=30)] = []


class StepSave(StepIn):
    id: BodyId | None = None


class SolutionSave(SolutionBase):
    id: BodyId | None = None
    title: Title
    steps: Annotated[list[StepSave], Field(max_length=100)] = []


class IssueSave(IssueBase):
    """El issue completo. Lo que no venga en `solutions` o `steps` se borra."""

    title: Title
    solutions: Annotated[list[SolutionSave], Field(max_length=30)] = []


Sources = Annotated[list[Source], Field(max_length=10)]


class IssueNew(IssueSave):
    """Falla que llega junto con su máquina. Las fuentes solo se ponen al crearla."""

    sources: Sources = []


class IssuePatch(IssueBase):
    title: Title = None


class IssueOut(Output):
    id: int
    machine_id: int
    inherited: bool = False
    overrides_issue_id: int | None
    title: str
    description: str
    keywords: list[str]
    sources: list[Source] = []
    created_at: datetime
    solutions: list[SolutionOut]
    files: list[FileOut] = []


class MachineMove(Input):
    org_id: BodyId


class MachineBase(Input):
    series: Short | None = None
    manufacturer: Short | None = None
    category: Short | None = None
    department: Short | None = None
    machine_type: Short | None = None
    description: Long | None = None


class MachineCreate(MachineBase):
    name: Name
    model: Name
    sources: Sources = []
    issues: Annotated[list[IssueNew], Field(max_length=20)] = []


class MachinePatch(MachineBase):
    name: Name = None
    model: Name = None


class MachineInfo(Output):
    id: int
    name: str
    model: str
    series: str | None
    manufacturer: str | None
    category: str | None
    department: str | None
    machine_type: str | None
    is_template: bool
    forked_from_id: int | None
    org_id: int | None
    created_at: datetime


class UsedIn(BaseModel):
    machine_id: int
    org_id: int | None  # None: en sus máquinas
    org_name: str | None


class MachineItem(MachineInfo):
    used_in: list[UsedIn]
    can_delete: bool
    issue_count: int
    thumbnail_url: str | None


class SearchHit(BaseModel):
    issue_id: int
    title: str
    description: str
    machine_id: int
    machine_name: str
    is_template: bool


class SearchResult(BaseModel):
    items: list[SearchHit]


class Question(Input):
    question: text_type(1000, 1)
    timezone: text_type(64) = "UTC"  # para decir las fechas del historial en su hora


class Citation(BaseModel):
    """Página de un manual (`file_id` y `page`), falla (`issue_id`) o reparación (`repair_id`)."""

    title: str
    file_id: int | None = None
    page: int | None = None
    issue_id: int | None = None
    repair_id: int | None = None


class IssueDraft(BaseModel):
    """Falla propuesta por el asistente, con los mismos límites que el formulario."""

    title: Title
    description: Long = ""
    keywords: Annotated[list[Keyword], Field(max_length=10)] = []
    solution: Title
    steps: Annotated[list[StepText], Field(min_length=1, max_length=30)]


class ResearchedIssue(IssueDraft):
    sources: Annotated[list[Source], Field(min_length=1)]


class MachineDraft(MachineBase):
    """Máquina montada por la IA, sin guardar."""

    name: Name
    model: Name
    sources: list[Source]
    issues: list[ResearchedIssue]
    photos: list[PhotoOption] = []


class ResearchQuestion(Input):
    query: text_type(200, 2)
    language: Literal["es", "en"] = "en"


class ResearchStatus(BaseModel):
    available: bool
    remaining: int


class MessageOut(Output):
    id: int
    role: Literal["user", "assistant"]
    content: str
    citations: list[Citation]
    draft: IssueDraft | None = None
    spoken: str = ""


class Chat(BaseModel):
    available: bool
    remaining: int
    messages: list[MessageOut]


class MachinePage(BaseModel):
    items: list[MachineItem]
    total: int
    page: int
    page_size: int


class MachineOut(MachineInfo):
    used_in: list[UsedIn]
    org_name: str | None
    can_edit: bool
    can_delete: bool
    description: str | None
    sources: list[Source] = []
    issues: list[IssueOut]
    files: list[FileOut] = []


# --- Equipos ---


Role = Literal["admin", "technician", "learner"]


def no_link(value: str) -> str:
    if "://" in value or "www." in value.lower():  # el nombre sale en los emails de invitación
        raise ValueError("No puede llevar enlaces")
    return value


class OrgIn(Input):
    name: Annotated[text_type(60, 1), AfterValidator(no_link)]


class RoleIn(Input):
    role: Role


class InvitationIn(RoleIn):
    email: EmailStr
    language: Literal["es", "en"] = "en"


class MemberPatch(Input):
    """Lo que no venga no cambia. Los permisos extra solo valen para un técnico."""

    role: Role | None = None
    can_delete: bool | None = None
    can_invite: bool | None = None


class OrgOut(BaseModel):
    id: int
    name: str
    is_demo: bool = False
    scenario: str | None = None  # cuál de los ejemplos es, ver demo.py
    role: Role
    members: int


class InvitationReceived(BaseModel):
    id: int
    org_name: str
    role: Role
    invited_by: str | None


class Orgs(BaseModel):
    orgs: list[OrgOut]
    invitations: list[InvitationReceived]


class MemberOut(BaseModel):
    user_id: int
    name: str | None
    email: str | None  # sin email es un invitado de la app
    role: Role
    can_delete: bool
    can_invite: bool
    is_me: bool


class InvitationOut(Output):
    id: int
    email: str
    role: Role


class OrgDetail(BaseModel):
    id: int
    name: str
    role: Role
    members: list[MemberOut]
    can_invite: bool
    invitations: list[InvitationOut]  # solo las ve quien puede invitar


class ActivityOut(Output):
    id: int
    actor: str  # vacío: un invitado de la app
    action: str
    machine_id: int | None
    machine_name: str | None
    subject: str | None
    value: str | None
    created_at: datetime


class ActivityPage(BaseModel):
    items: list[ActivityOut]
    more: bool


# --- Reparaciones ---


class RepairIn(Input):
    kind: Literal["repair", "maintenance"] = "repair"
    issue_id: BodyId | None = None
    summary: text_type(5_000, 1)
    resolved: bool = True
    minutes: Annotated[int, Field(ge=1, le=100_000)] | None = None
    done_at: AwareDatetime | None = None  # sin fecha: ahora, o la que ya tenía


class NoteIn(Input):
    text: text_type(5_000, 1)


class NoteOut(Output):
    id: int
    signed_name: str
    signed_email: str | None
    text: str
    created_at: datetime


class RepairOut(Output):
    id: int
    machine_id: int
    issue_id: int | None
    issue_title: str | None
    signed_name: str
    signed_email: str | None
    kind: Literal["repair", "maintenance"]
    summary: str
    resolved: bool
    minutes: int | None
    done_at: datetime
    edited_at: datetime | None
    created_at: datetime
    notes: list[NoteOut]
    files: list[FileOut] = []
    can_edit: bool = False  # la firmó este usuario y no han pasado 24 horas


class RepairPage(BaseModel):
    items: list[RepairOut]
    total: int
    page: int
    page_size: int


# --- Entrenamiento ---


MAX_TRAINING_ITEMS = 200


class TrainingItemIn(Input):
    id: BodyId | None = None
    section: Short = ""
    text: text_type(500, 1)


class TrainingIn(Input):
    """El checklist completo. Lo que no venga se quita, pero sus firmas se conservan."""

    renew_months: Annotated[int, Field(ge=1, le=120)] | None = None
    items: Annotated[list[TrainingItemIn], Field(max_length=MAX_TRAINING_ITEMS)]


class TrainingItemOut(Output):
    id: int
    section: str
    text: str


class TraineeOut(BaseModel):
    user_id: int
    name: str | None
    email: str | None
    role: Role
    is_me: bool


class SignoffOut(Output):
    id: int
    item_id: int | None
    item_text: str
    trainee_id: int | None
    signed_name: str
    signed_email: str | None
    created_at: datetime
    expires_at: datetime | None = None
    can_undo: bool = False  # la firmó este usuario hace menos de 24 horas


class TrainingOut(BaseModel):
    renew_months: int | None
    items: list[TrainingItemOut]
    can_sign: bool
    people: list[TraineeOut]  # quien no puede firmar solo se ve a sí mismo
    signoffs: list[SignoffOut]  # la última de cada tarea y persona


class SignIn(Input):
    user_id: BodyId
    item_ids: Annotated[list[BodyId], Field(min_length=1, max_length=MAX_TRAINING_ITEMS)]


class DraftItem(BaseModel):
    section: str
    text: str


class TrainingDraft(BaseModel):
    items: list[DraftItem]


# --- Repaso ---


class QuizItem(Output):
    """Sin la respuesta: se manda al contestar."""

    id: int
    question: str
    options: list[str]


class Quiz(BaseModel):
    has_manual: bool
    items: list[QuizItem]
    next_at: datetime | None  # cuándo toca la próxima, si hoy no queda ninguna


class QuizAnswer(Input):
    choice: Annotated[int, Field(ge=0, le=3)]


class QuizResult(BaseModel):
    right: bool
    correct: int
    explanation: str
    quote: str
    file_id: int
    page: int
    due_at: datetime


# --- Panel ---


class OpenRepair(BaseModel):
    id: int
    machine_id: int
    machine_name: str
    title: str
    done_at: datetime


class TrainingDue(BaseModel):
    machine_id: int
    machine_name: str
    user_id: int
    person: str
    is_me: bool
    expired: int
    soon: int  # vencen en 30 días o menos


class Week(BaseModel):
    start: date  # lunes
    repairs: int
    maintenance: int


class Recurring(BaseModel):
    machine_id: int
    machine_name: str
    title: str
    times: int
    last_at: datetime


class Slowest(BaseModel):
    machine_id: int
    machine_name: str
    minutes: int
    entries: int


class Recent(BaseModel):
    id: int
    machine_id: int
    machine_name: str
    title: str
    kind: Literal["repair", "maintenance"]
    resolved: bool
    signed_name: str
    done_at: datetime


class Dashboard(BaseModel):
    machines: int
    entries: int  # registros de los últimos 30 días
    entries_before: int  # y de los 30 anteriores
    minutes: int
    open_total: int
    open: list[OpenRepair]
    training: list[TrainingDue]
    weeks: list[Week]
    recurring: list[Recurring]
    slowest: list[Slowest]
    recent: list[Recent]
