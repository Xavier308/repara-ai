import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, Camera, Plus, Sparkles, X } from 'lucide-react';
import { type FormEvent, useRef, useState } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router';
import Field from '@/components/Field';
import { Failed, Loading } from '@/components/Status';
import { shrink } from '@/components/Upload';
import { errorText, type Texts, useLanguage, useTexts } from '@/i18n';
import { ApiError, api, type Training } from '@/services/api';

const MAX_ITEMS = 200;
const MAX_FILE = 10 * 1024 * 1024;
const TYPES = ['application/pdf', 'image/jpeg', 'image/png', 'image/webp'];

interface Row {
  key: number;
  id?: number;
  section: string;
  text: string;
}

let nextKey = 0;
const row = (item: Omit<Row, 'key'>): Row => ({ ...item, key: nextKey++ });

export default function TrainingEdit() {
  const id = Number(useParams().id);
  // El menú la mira para saber de quién es la máquina, también al recargar aquí.
  useQuery({ queryKey: ['machine', id], queryFn: () => api.machine(id) });
  const query = useQuery({ queryKey: ['training', id], queryFn: () => api.training(id) });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  if (!query.data.can_sign) return <Navigate to={`/maquinas/${id}/entrenamiento`} replace />;
  return <Editor machineId={id} data={query.data} />;
}

function draftError(t: Texts, error: unknown): string {
  const status = error instanceof ApiError ? error.status : -1;
  if (status === 409) return t.needsManual;
  if (status === 413) return t.checklistTooBig;
  if (status === 422) return t.checklistUnreadable;
  if (status === 429) return t.assistantLimit;
  return status >= 500 ? t.checklistFailed : errorText(t, error);
}

function Editor({ machineId, data }: { machineId: number; data: Training }) {
  const t = useTexts();
  const { language } = useLanguage();
  const navigate = useNavigate();
  const client = useQueryClient();
  const file = useRef<HTMLInputElement>(null);
  const [rows, setRows] = useState(() => data.items.map(row));
  const [months, setMonths] = useState(
    String(data.items.length ? (data.renew_months ?? '') : 12),
  );
  const [filled, setFilled] = useState<number | null>(null); // tareas que trajo la IA

  const fill = useMutation({
    mutationFn: async (source: File | null) => {
      if (!source) return api.suggestTraining(machineId, language);
      if (!TYPES.includes(source.type)) throw new ApiError(422);
      const ready = source.type === 'application/pdf' ? source : await shrink(source);
      if (ready.size > MAX_FILE) throw new ApiError(413);
      return api.importTraining(machineId, ready);
    },
    onMutate: () => setFilled(null),
    onSuccess: ({ items }) => {
      setRows((old) => [...old.filter((r) => r.text.trim()), ...items.map(row)].slice(0, MAX_ITEMS));
      setFilled(items.length);
    },
  });
  const save = useMutation({
    mutationFn: () =>
      api.saveTraining(machineId, {
        renew_months: Number(months) || null,
        items: rows
          .filter((r) => r.text.trim())
          .map(({ key: _, ...item }) => ({ ...item, section: item.section.trim() })),
      }),
    onSuccess: async (saved) => {
      client.setQueryData(['training', machineId], saved);
      navigate(`/maquinas/${machineId}/entrenamiento`, { replace: true });
    },
  });
  const change = (key: number, part: Partial<Row>) =>
    setRows(rows.map((r) => (r.key === key ? { ...r, ...part } : r)));
  const move = (from: number, to: number) => {
    const next = [...rows];
    next.splice(to, 0, ...next.splice(from, 1));
    setRows(next);
  };
  const busy = fill.isPending || save.isPending;

  return (
    <form
      className="page form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <h1>{data.items.length ? t.editChecklist : t.createChecklist}</h1>

      <section className="panel">
        <h2>{t.fillForMe}</h2>
        <p>{t.fillForMeText}</p>
        <input
          ref={file}
          type="file"
          hidden
          aria-label={t.fromPaper}
          accept={TYPES.join(',')}
          onChange={(e) => {
            const chosen = e.target.files?.[0];
            e.target.value = '';
            if (chosen) fill.mutate(chosen);
          }}
        />
        <div className="actions">
          <button
            type="button"
            className="button dark"
            disabled={busy}
            onClick={() => file.current?.click()}
          >
            <Camera aria-hidden /> {t.fromPaper}
          </button>
          <button
            type="button"
            className="button quiet"
            disabled={busy}
            onClick={() => fill.mutate(null)}
          >
            <Sparkles aria-hidden /> {t.fromManual}
          </button>
        </div>
        <div role="status">
          {fill.isPending && <p>{t.readingChecklist}</p>}
          {filled !== null && <p>{filled ? t.reviewTasks(filled) : t.noTasksFound}</p>}
        </div>
        {fill.isError && (
          <p className="error" role="alert">
            {draftError(t, fill.error)}
          </p>
        )}
      </section>

      <Field label={t.renewEvery} hint={t.renewHint}>
        {(ids) => (
          <select {...ids} value={months} onChange={(e) => setMonths(e.target.value)}>
            <option value="">{t.neverRenew}</option>
            {[...new Set([3, 6, 12, 24, Number(months) || 12])]
              .sort((a, b) => a - b)
              .map((n) => (
                <option key={n} value={n}>
                  {t.months(n)}
                </option>
              ))}
          </select>
        )}
      </Field>

      <h2>{t.tasks}</h2>
      <datalist id="sections">
        {[...new Set(rows.map((r) => r.section).filter(Boolean))].map((section) => (
          <option key={section} value={section} />
        ))}
      </datalist>
      <ol className="task-editor">
        {rows.map((item, index) => (
          <li key={item.key}>
            <span className="step-mark" aria-hidden>
              {index + 1}
            </span>
            <div>
              <input
                list="sections"
                aria-label={`${t.group} ${index + 1}`}
                placeholder={t.groupHint}
                maxLength={100}
                value={item.section}
                onChange={(e) => change(item.key, { section: e.target.value })}
              />
              <textarea
                aria-label={t.taskN(index + 1)}
                rows={2}
                maxLength={500}
                value={item.text}
                onChange={(e) => change(item.key, { text: e.target.value })}
              />
            </div>
            <span className="step-tools">
              <button
                type="button"
                className="icon"
                aria-label={`${t.taskUp} ${index + 1}`}
                disabled={index === 0}
                onClick={() => move(index, index - 1)}
              >
                <ArrowUp aria-hidden />
              </button>
              <button
                type="button"
                className="icon"
                aria-label={`${t.taskDown} ${index + 1}`}
                disabled={index === rows.length - 1}
                onClick={() => move(index, index + 1)}
              >
                <ArrowDown aria-hidden />
              </button>
              <button
                type="button"
                className="icon"
                aria-label={`${t.removeTask} ${index + 1}`}
                onClick={() => setRows(rows.filter((r) => r.key !== item.key))}
              >
                <X aria-hidden />
              </button>
            </span>
          </li>
        ))}
      </ol>
      {rows.length < MAX_ITEMS && (
        <button
          type="button"
          className="button quiet"
          onClick={() => setRows([...rows, row({ section: rows.at(-1)?.section ?? '', text: '' })])}
        >
          <Plus aria-hidden /> {t.addTask}
        </button>
      )}
      {save.isError && (
        <p className="error" role="alert">
          {errorText(t, save.error)}
        </p>
      )}
      <div className="actions form-end">
        <button type="submit" className="button primary" disabled={busy}>
          {save.isPending ? t.saving : t.saveChecklist}
        </button>
        <button
          type="button"
          className="button quiet"
          onClick={() => navigate(`/maquinas/${machineId}/entrenamiento`, { replace: true })}
        >
          {t.cancel}
        </button>
      </div>
      {data.signoffs.length > 0 && <p className="hint">{t.signaturesStay}</p>}
    </form>
  );
}
