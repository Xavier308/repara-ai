export type Difficulty = 'easy' | 'medium' | 'hard';

export interface User {
  id: number;
  name: string | null;
  email: string | null;
  is_guest: boolean;
}

/** Lectura de un manual. Con menos páginas leídas que el total, quedó parcial. */
export interface Reading {
  status: 'processing' | 'ready' | 'failed';
  page_count: number | null;
  pages_read: number;
  error: string | null;
  index_status: 'none' | 'processing' | 'ready' | 'failed';
  indexed_pages: number;
  /** Se le avisará por email al terminar. */
  notify: boolean;
  /** De qué máquina es, según sus primeras páginas. */
  about: string | null;
  /** Parece de otra máquina: no se usa hasta que alguien lo confirme. */
  mismatch: boolean;
}

export interface Section {
  title: string;
  level: number;
  page_start: number;
  page_end: number;
  summary: string;
}

/** Crédito de una foto de internet. */
export interface PhotoSource {
  page: string;
  credit: string;
  license: string | null;
  license_url: string | null;
}

export interface PhotoOption {
  token: string;
  url: string;
  source: PhotoSource;
}

export interface FileInfo {
  id: number;
  filename: string;
  mime: string;
  size: number;
  url: string | null;
  shared: boolean;
  reading: Reading | null;
  source: PhotoSource | null;
}

export interface Step {
  id: number;
  position: number;
  text: string;
  files: FileInfo[];
}

export interface Solution {
  id: number;
  title: string;
  description: string;
  difficulty: Difficulty | null;
  est_time: string | null;
  steps: Step[];
}

/** Página de internet de donde salió algo que montó la IA. */
export interface Source {
  title: string;
  url: string;
}

export interface Issue {
  id: number;
  machine_id: number;
  inherited: boolean;
  overrides_issue_id: number | null;
  title: string;
  description: string;
  keywords: string[];
  sources: Source[];
  solutions: Solution[];
  files: FileInfo[];
}

export interface MachineInfo {
  id: number;
  name: string;
  model: string;
  series: string | null;
  manufacturer: string | null;
  category: string | null;
  department: string | null;
  machine_type: string | null;
  is_template: boolean;
  forked_from_id: number | null;
  /** Equipo al que pertenece; null si es personal o un ejemplo. */
  org_id: number | null;
}

/** Dónde se usa un ejemplo. Sin equipo: en las máquinas del usuario. */
export interface UsedIn {
  machine_id: number;
  org_id: number | null;
  org_name: string | null;
}

export interface MachineItem extends MachineInfo {
  used_in: UsedIn[];
  can_delete: boolean;
  issue_count: number;
  thumbnail_url: string | null;
}

export interface Machine extends MachineInfo {
  org_name: string | null;
  used_in: UsedIn[];
  can_edit: boolean;
  can_delete: boolean;
  description: string | null;
  sources: Source[];
  issues: Issue[];
  files: FileInfo[];
}

export interface MachinePage {
  items: MachineItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface SearchHit {
  issue_id: number;
  title: string;
  description: string;
  machine_id: number;
  machine_name: string;
  is_template: boolean;
}

export interface Citation {
  title: string;
  file_id?: number;
  page?: number;
  issue_id?: number;
  repair_id?: number;
}

/** Falla que propone el asistente. Se abre en el formulario; no se guarda sola. */
export interface IssueDraft {
  title: string;
  description: string;
  keywords: string[];
  solution: string;
  steps: string[];
}

export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  /** [[1]] señala la primera de `citations`. */
  content: string;
  citations: Citation[];
  draft: IssueDraft | null;
  spoken: string; // resumen para leer en voz alta
}

export interface Chat {
  available: boolean;
  remaining: number;
  messages: ChatMessage[];
}

export type ChatStep =
  | { step: 'search'; query: string }
  | { step: 'read'; first: number; last: number }
  | { step: 'issues' }
  | { step: 'log' }
  | { step: 'draft' };

type ChatEvent =
  | ({ type: 'step' } & ChatStep)
  | { type: 'answer'; remaining: number; messages: ChatMessage[] }
  | { type: 'error' };

export type Role = 'admin' | 'technician' | 'learner';

/** Equipos de ejemplo: ver backend/repara/demo.py. */
export type Scenario = 'lab' | 'print-farm' | 'biopharma';

export interface Org {
  id: number;
  name: string;
  /** Con datos inventados, para ver el panel lleno. */
  is_demo: boolean;
  scenario: Scenario | null;
  role: Role;
  members: number;
}

export interface Orgs {
  orgs: Org[];
  invitations: { id: number; org_name: string; role: Role; invited_by: string | null }[];
}

export interface Member {
  user_id: number;
  name: string | null;
  email: string | null;
  role: Role;
  can_delete: boolean;
  can_invite: boolean;
  is_me: boolean;
}

export interface Note {
  id: number;
  signed_name: string;
  signed_email: string | null;
  text: string;
  created_at: string;
}

export interface Repair {
  id: number;
  machine_id: number;
  issue_id: number | null;
  issue_title: string | null;
  signed_name: string;
  signed_email: string | null;
  kind: 'repair' | 'maintenance';
  summary: string;
  resolved: boolean;
  minutes: number | null;
  done_at: string;
  edited_at: string | null;
  created_at: string;
  notes: Note[];
  files: FileInfo[];
  can_edit: boolean;
}

export interface RepairInput {
  kind: Repair['kind'];
  issue_id: number | null;
  summary: string;
  resolved: boolean;
  minutes: number | null;
  done_at: string | null;
}

export interface TrainingItem {
  id: number;
  section: string;
  text: string;
}

export interface Signoff {
  id: number;
  item_id: number | null;
  item_text: string;
  trainee_id: number | null;
  signed_name: string;
  signed_email: string | null;
  created_at: string;
  expires_at: string | null;
  can_undo: boolean;
}

export interface Trainee {
  user_id: number;
  name: string | null;
  email: string | null;
  role: Role;
  is_me: boolean;
}

export interface Training {
  renew_months: number | null;
  items: TrainingItem[];
  can_sign: boolean;
  people: Trainee[];
  /** La última firma de cada tarea y persona. */
  signoffs: Signoff[];
}

export interface TrainingInput {
  renew_months: number | null;
  items: { id?: number; section: string; text: string }[];
}

export interface QuizItem {
  id: number;
  question: string;
  options: string[];
}

export interface Quiz {
  has_manual: boolean;
  items: QuizItem[];
  /** Cuándo toca la próxima, si hoy no queda ninguna. */
  next_at: string | null;
}

export interface QuizResult {
  right: boolean;
  correct: number;
  explanation: string;
  quote: string;
  file_id: number;
  page: number;
  due_at: string;
}

export interface Dashboard {
  machines: number;
  /** Registros de los últimos 30 días, y de los 30 anteriores. */
  entries: number;
  entries_before: number;
  minutes: number;
  open_total: number;
  open: { id: number; machine_id: number; machine_name: string; title: string; done_at: string }[];
  training: {
    machine_id: number;
    machine_name: string;
    user_id: number;
    person: string;
    is_me: boolean;
    expired: number;
    soon: number;
  }[];
  weeks: { start: string; repairs: number; maintenance: number }[];
  recurring: {
    machine_id: number;
    machine_name: string;
    title: string;
    times: number;
    last_at: string;
  }[];
  slowest: { machine_id: number; machine_name: string; minutes: number; entries: number }[];
  recent: {
    id: number;
    machine_id: number;
    machine_name: string;
    title: string;
    kind: Repair['kind'];
    resolved: boolean;
    signed_name: string;
    done_at: string;
  }[];
}

type TrainingDraft = { items: { section: string; text: string }[] };

export interface Activity {
  id: number;
  actor: string;
  action: string;
  machine_id: number | null;
  machine_name: string | null;
  subject: string | null;
  value: string | null;
  created_at: string;
}

export interface OrgDetail {
  id: number;
  name: string;
  role: Role;
  can_invite: boolean;
  members: Member[];
  invitations: { id: number; email: string; role: Role }[];
}

export type Tab = 'mine' | 'templates' | 'team' | 'teams' | 'all';
export type MachineInput = Pick<
  Machine,
  | 'name'
  | 'model'
  | 'series'
  | 'manufacturer'
  | 'category'
  | 'department'
  | 'machine_type'
  | 'description'
>;

export interface IssueInput {
  title: string;
  description: string;
  keywords: string[];
  solutions: {
    id?: number;
    title: string;
    description: string;
    difficulty: Difficulty | null;
    est_time: string | null;
    steps: { id?: number; text: string }[];
  }[];
}

/** Falla propuesta por la IA. Siempre dice de qué páginas salió. */
export interface ResearchedIssue {
  title: string;
  description: string;
  keywords: string[];
  solution: string;
  steps: string[];
  sources: Source[];
}

export interface MachineDraft extends MachineInput {
  sources: Source[];
  issues: ResearchedIssue[];
  photos: PhotoOption[];
}

export type ResearchStep =
  | { step: 'searching' }
  | { step: 'searched'; topic: number; pages: number }
  | { step: 'writing'; pages: number; sites: string[] }
  | { step: 'photos'; count: number };
type ResearchEvent =
  | ({ type: 'step' } & ResearchStep)
  | { type: 'beat' }
  | { type: 'draft'; draft: MachineDraft }
  | { type: 'missing' }
  | { type: 'error' };

/** status 0: no hubo respuesta del servidor. */
export class ApiError extends Error {
  constructor(readonly status: number) {
    super(`HTTP ${status}`);
  }
}

const TOKEN_KEY = 'repara.token';
let token: string | null = null;
try {
  token = localStorage.getItem(TOKEN_KEY);
} catch {
  // Navegación privada estricta: la sesión dura lo que dure la pestaña.
}

export const hasToken = () => token !== null;

export function setToken(value: string | null) {
  token = value;
  try {
    if (value) localStorage.setItem(TOKEN_KEY, value);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // Igual que arriba.
  }
}

let onSessionExpired = () => {};
export const setSessionExpiredHandler = (fn: () => void) => {
  onSessionExpired = fn;
};

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Envía la petición y comprueba el status; quien llama lee el cuerpo. */
async function send(
  method: string,
  path: string,
  body?: unknown,
): Promise<Response> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  const raw = body instanceof Blob;
  if (body !== undefined) headers['Content-Type'] = raw ? body.type : 'application/json';
  const init = { method, headers, body: raw ? body : JSON.stringify(body) };

  let res: Response;
  for (let attempt = 0; ; attempt++) {
    try {
      res = await fetch(`/api${path}`, init);
    } catch {
      throw new ApiError(0);
    }
    // Si la app estaba dormida, el proxy responde 502 sin que la petición haya llegado.
    if (res.status !== 502 || attempt === 5) break;
    await wait(2000);
  }
  if (res.status === 401 && token) {
    setToken(null);
    onSessionExpired();
  }
  if (!res.ok) throw new ApiError(res.status);
  return res;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await send(method, path, body);
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Respuesta en JSON por líneas, a medida que llega. */
async function* events<T>(res: Response): AsyncGenerator<T> {
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  for (;;) {
    const { done, value } = await reader.read().catch(() => {
      throw new ApiError(0);
    });
    if (done) return;
    const lines = (pending + value).split('\n');
    pending = lines.pop()!;
    for (const line of lines) yield JSON.parse(line);
  }
}

/** La API va contando lo que hace, una línea de JSON por paso, y termina con la respuesta. */
async function ask(machineId: number, question: string, onStep: (step: ChatStep) => void) {
  const res = await send('POST', `/machines/${machineId}/chat`, {
    question,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  });
  for await (const event of events<ChatEvent>(res)) {
    if (event.type === 'answer') return event;
    if (event.type === 'error') throw new ApiError(500);
    onStep(event);
  }
  throw new ApiError(500); // se cortó sin respuesta
}

/** Busca la máquina en internet y devuelve un borrador, o `null` si no la encontró. */
async function research(
  query: string,
  language: 'es' | 'en',
  onStep: (step: ResearchStep) => void,
): Promise<MachineDraft | null> {
  const res = await send('POST', '/research', { query, language });
  for await (const event of events<ResearchEvent>(res)) {
    if (event.type === 'draft') return event.draft;
    if (event.type === 'missing') return null;
    if (event.type === 'error') throw new ApiError(500);
    if (event.type === 'step') onStep(event);
  }
  throw new ApiError(500);
}

type Session = { token: string; user: User };
type Parent =
  | { machine_id: number }
  | { issue_id: number; on_machine_id: number }
  | { repair_id: number };

export const api = {
  register: (email: string, password: string) =>
    request<Session>('POST', '/auth/register', { email, password }),
  login: (email: string, password: string) =>
    request<Session>('POST', '/auth/login', { email, password }),
  authOptions: () => request<{ email_codes: boolean; report_email: string | null }>('GET', '/auth/options'),
  sendCode: (email: string, language: 'es' | 'en') =>
    request<void>('POST', '/auth/code', { email, language }),
  confirm: (email: string, password: string, code: string, language: 'es' | 'en') =>
    request<Session>('POST', '/auth/confirm', { email, password, code, language }),
  guest: () => request<Session>('POST', '/auth/guest'),
  me: () => request<User>('GET', '/auth/me'),
  rename: (name: string) => request<User>('PATCH', '/auth/me', { name }),

  /** `scope`: vacío para todo, 'mias' o el id de un equipo. */
  dashboard: (scope: string) =>
    request<Dashboard>(
      'GET',
      `/dashboard?${new URLSearchParams({
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        ...(scope === 'mias' ? { mine: 'true' } : scope && { org_id: scope }),
      })}`,
    ),
  createDemo: (scenario: Scenario, language: 'es' | 'en') =>
    request<Org>('POST', `/orgs/demo?language=${language}&scenario=${scenario}`),

  orgs: () => request<Orgs>('GET', '/orgs'),
  org: (id: number) => request<OrgDetail>('GET', `/orgs/${id}`),
  createOrg: (name: string) => request<Org>('POST', '/orgs', { name }),
  renameOrg: (id: number, name: string) => request<void>('PATCH', `/orgs/${id}`, { name }),
  deleteOrg: (id: number) => request<void>('DELETE', `/orgs/${id}`),
  invite: (id: number, email: string, role: Role, language: 'es' | 'en') =>
    request<void>('POST', `/orgs/${id}/invitations`, { email, role, language }),
  cancelInvitation: (id: number, invitationId: number) =>
    request<void>('DELETE', `/orgs/${id}/invitations/${invitationId}`),
  changeMember: (
    id: number,
    userId: number,
    change: Partial<Pick<Member, 'role' | 'can_delete' | 'can_invite'>>,
  ) => request<void>('PATCH', `/orgs/${id}/members/${userId}`, change),
  activity: (id: number, filter: { userId?: number; changes: boolean }, before?: number) =>
    request<{ items: Activity[]; more: boolean }>(
      'GET',
      `/orgs/${id}/activity?${new URLSearchParams({
        changes: String(filter.changes),
        ...(filter.userId && { user_id: String(filter.userId) }),
        ...(before && { before: String(before) }),
      })}`,
    ),
  removeMember: (id: number, userId: number) =>
    request<void>('DELETE', `/orgs/${id}/members/${userId}`),
  answerInvitation: (id: number, accept: boolean) =>
    accept
      ? request<void>('POST', `/invitations/${id}/accept`)
      : request<void>('DELETE', `/invitations/${id}`),

  machines: (tab: Tab, q: string, page: number, orgId?: number, size = 12) =>
    request<MachinePage>(
      'GET',
      `/machines?${new URLSearchParams({ tab, q, page: String(page), page_size: String(size), ...(orgId && { org_id: String(orgId) }) })}`,
    ),
  machine: (id: number) => request<Machine>('GET', `/machines/${id}`),
  researchStatus: () => request<{ available: boolean; remaining: number }>('GET', '/research'),
  research,
  createMachine: (
    data: MachineInput & { sources?: Source[]; issues?: (IssueInput & { sources: Source[] })[] },
    orgId?: number,
  ) =>
    request<MachineInfo>('POST', `/machines${orgId ? `?org_id=${orgId}` : ''}`, data),
  moveMachine: (id: number, orgId: number) =>
    request<MachineInfo>('POST', `/machines/${id}/move`, { org_id: orgId }),
  updateMachine: (id: number, data: MachineInput) =>
    request<MachineInfo>('PATCH', `/machines/${id}`, data),
  confirmManual: (fileId: number) => request<Reading>('POST', `/files/${fileId}/reading/confirm`),
  findPhotos: (id: number) => request<PhotoOption[]>('POST', `/machines/${id}/photos/find`),
  addPhoto: (id: number, token: string) =>
    request<FileInfo>('POST', `/machines/${id}/photos`, { token }),
  deleteMachine: (id: number) => request<void>('DELETE', `/machines/${id}`),
  forkMachine: (id: number, orgId?: number) =>
    request<MachineInfo>('POST', `/machines/${id}/fork${orgId ? `?org_id=${orgId}` : ''}`),

  search: (q: string, machineId?: number) =>
    request<{ items: SearchHit[] }>(
      'GET',
      `/search?${new URLSearchParams({ q, ...(machineId && { machine_id: String(machineId) }) })}`,
    ),

  chat: (machineId: number) => request<Chat>('GET', `/machines/${machineId}/chat`),
  clearChat: (machineId: number) => request<void>('DELETE', `/machines/${machineId}/chat`),
  ask,
  /** Sin máquina: para dictar cuál montar. */
  transcribe: (machineId: number | undefined, audio: Blob) =>
    request<{ text: string }>(
      'POST',
      machineId ? `/machines/${machineId}/transcribe` : '/transcribe',
      audio,
    ),
  speech: async (machineId: number, messageId: number) =>
    (await send('POST', `/machines/${machineId}/chat/${messageId}/speech`)).blob(),

  repairs: (machineId: number, page: number) =>
    request<{ items: Repair[]; total: number; page: number; page_size: number }>(
      'GET',
      `/machines/${machineId}/repairs?page=${page}&page_size=5`,
    ),
  repair: (id: number) => request<Repair>('GET', `/repairs/${id}`),
  addRepair: (machineId: number, data: RepairInput) =>
    request<Repair>('POST', `/machines/${machineId}/repairs`, data),
  editRepair: (id: number, data: RepairInput) => request<Repair>('PUT', `/repairs/${id}`, data),
  deleteRepair: (id: number) => request<void>('DELETE', `/repairs/${id}`),
  addNote: (id: number, text: string) =>
    request<Repair>('POST', `/repairs/${id}/notes`, { text }),

  training: (machineId: number) => request<Training>('GET', `/machines/${machineId}/training`),
  saveTraining: (machineId: number, data: TrainingInput) =>
    request<Training>('PUT', `/machines/${machineId}/training`, data),
  importTraining: (machineId: number, file: Blob) =>
    request<TrainingDraft>('POST', `/machines/${machineId}/training/import`, file),
  suggestTraining: (machineId: number, language: 'es' | 'en') =>
    request<TrainingDraft>('POST', `/machines/${machineId}/training/suggest?language=${language}`),
  signTraining: (machineId: number, userId: number, itemIds: number[]) =>
    request<Training>('POST', `/machines/${machineId}/training/signoffs`, {
      user_id: userId,
      item_ids: itemIds,
    }),
  undoSignoff: (id: number) => request<void>('DELETE', `/signoffs/${id}`),
  trainingHistory: (machineId: number, userId: number) =>
    request<Signoff[]>('GET', `/machines/${machineId}/training/history/${userId}`),

  quiz: (machineId: number, language: 'es' | 'en') =>
    request<Quiz>('GET', `/machines/${machineId}/quiz?language=${language}`),
  writeQuiz: (machineId: number, language: 'es' | 'en') =>
    request<Quiz>('POST', `/machines/${machineId}/quiz?language=${language}`),
  answerQuiz: (machineId: number, id: number, choice: number) =>
    request<QuizResult>('POST', `/machines/${machineId}/quiz/${id}/answer`, { choice }),
  hideQuiz: (machineId: number, id: number) =>
    request<void>('DELETE', `/machines/${machineId}/quiz/${id}`),

  createIssue: (machineId: number, data: IssueInput) =>
    request<Issue>('POST', `/machines/${machineId}/issues`, data),
  // La misma falla heredada puede verse en dos máquinas: hay que decir en cuál se edita.
  saveIssue: (id: number, machineId: number, data: IssueInput) =>
    request<Issue>('PUT', `/issues/${id}?machine_id=${machineId}`, data),
  deleteIssue: (id: number, machineId: number) =>
    request<void>('DELETE', `/issues/${id}?machine_id=${machineId}`),

  async upload(parent: Parent, file: File, language: 'es' | 'en') {
    const target = await request<{ file_id: number; url: string; fields: Record<string, string> }>(
      'POST',
      '/files/presign',
      { ...parent, filename: file.name.slice(-255), mime: file.type, size: file.size },
    );
    const form = new FormData();
    for (const [name, value] of Object.entries(target.fields)) form.append(name, value);
    form.append('file', file);
    const res = await fetch(target.url, { method: 'POST', body: form }).catch(() => null);
    if (!res?.ok) throw new ApiError(res?.status ?? 0);
    return request<FileInfo>('POST', `/files/${target.file_id}/complete?language=${language}`);
  },
  reading: (fileId: number) => request<Reading>('GET', `/files/${fileId}/reading`),
  sections: (fileId: number) => request<Section[]>('GET', `/files/${fileId}/sections`),
  deleteFile: (id: number) => request<void>('DELETE', `/files/${id}`),
};

/** El modelo, salvo que el nombre ya lo diga ("Vitros 250", "250"). */
export const otherModel = ({ name, model }: MachineInfo) =>
  model && !name.toLowerCase().split(/\s+/).includes(model.toLowerCase()) ? model : null;
