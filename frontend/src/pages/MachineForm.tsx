import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useRef, useState } from 'react';
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router';
import Dialog from '@/components/Dialog';
import DraftIssues, { toEdit, toInput } from '@/components/DraftIssues';
import Field from '@/components/Field';
import PhotoPicker, { usePhotoChoice } from '@/components/PhotoPicker';
import Research from '@/components/Research';
import Sources from '@/components/Sources';
import { Failed, Loading } from '@/components/Status';
import { errorText, useTexts } from '@/i18n';
import {
  ApiError,
  api,
  type Machine,
  type MachineDraft,
  type MachineInput,
} from '@/services/api';
import { useSession } from '@/session';

/** El borrador de la IA costó una búsqueda: no se pierde al recargar o salir de la pantalla. */
function useDraft() {
  const { user } = useSession();
  const key = `repara.draft.${user?.id}`;
  const [draft, setDraft] = useState<MachineDraft | null>(() => {
    try {
      return JSON.parse(sessionStorage.getItem(key) ?? 'null');
    } catch {
      return null;
    }
  });
  const change = (next: MachineDraft | null) => {
    setDraft(next);
    try {
      if (next) sessionStorage.setItem(key, JSON.stringify(next));
      else sessionStorage.removeItem(key);
    } catch {
      // Sin almacenamiento, dura mientras no se salga de la pantalla.
    }
  };
  return [draft, change] as const;
}

export function NewMachine() {
  const { user } = useSession();
  // El borrador se guarda por cuenta: hay que saber cuál es antes de leerlo.
  return user ? <Start /> : <Loading />;
}

/** Antes del formulario, las formas más rápidas: que la monte la IA, un ejemplo o una propia. */
function Start() {
  const t = useTexts();
  const [draft, setDraft] = useDraft();
  const navigate = useNavigate();
  const client = useQueryClient();
  const orgId = Number(useSearchParams()[0].get('equipo')) || undefined;
  const [chosen, setChosen] = useState('');
  const mine = useQuery({
    queryKey: ['machines', 'mine', 'all'],
    queryFn: () => api.machines('mine', '', 1, undefined, 100),
    // Las de un lugar de ejemplo ya son de un equipo: no se pueden mover.
    select: (page) => ({ ...page, items: page.items.filter((item) => !item.org_id) }),
    enabled: orgId !== undefined,
  });
  const move = useMutation({
    mutationFn: () => api.moveMachine(Number(chosen), orgId!),
    onSuccess: async (saved) => {
      await client.invalidateQueries();
      navigate(`/maquinas/${saved.id}`, { replace: true });
    },
  });
  const taken = move.error instanceof ApiError && move.error.status === 409;
  if (draft) return <MachineForm draft={draft} onDone={() => setDraft(null)} />;
  return (
    <>
      <div className="page form shortcuts">
        <h1>{t.newMachine}</h1>
        <Research
          onDraft={(found) => {
            setDraft(found);
            window.scrollTo(0, 0);
          }}
        />
        <section className="panel">
          <h2>{t.fromExample}</h2>
          <p>{t.fromExampleText}</p>
          <div className="actions">
            <Link to={`/ejemplos${orgId ? `?equipo=${orgId}` : ''}`} className="button dark">
              {t.seeExamples}
            </Link>
          </div>
        </section>
        {orgId && (mine.data?.items.length ?? 0) > 0 && (
          <form
            className="panel"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              move.mutate();
            }}
          >
            <h2>{t.fromMine}</h2>
            <Field label={t.machine} hint={t.moveHint}>
              {(ids) => (
                <select
                  {...ids}
                  required
                  value={chosen}
                  onChange={(e) => setChosen(e.target.value)}
                >
                  <option value="" />
                  {mine.data?.items.map((machine) => (
                    <option key={machine.id} value={machine.id}>
                      {machine.name} ({machine.model})
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {move.isError && (
              <p className="error" role="alert">
                {taken ? t.teamHasIt : errorText(t, move.error)}
              </p>
            )}
            <div className="actions">
              <button type="submit" className="button dark" disabled={move.isPending}>
                {t.shareIt}
              </button>
            </div>
          </form>
        )}
      </div>
      <MachineForm />
    </>
  );
}

export function EditMachine() {
  const id = Number(useParams().id);
  const query = useQuery({ queryKey: ['machine', id], queryFn: () => api.machine(id) });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  if (!query.data.can_edit) return <Navigate to={`/maquinas/${id}`} replace />;
  return <MachineForm key={id} machine={query.data} />;
}

function MachineForm({
  machine,
  draft,
  onDone,
}: {
  machine?: Machine;
  draft?: MachineDraft;
  onDone?: () => void;
}) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const orgId = Number(useSearchParams()[0].get('equipo')) || undefined;
  const [issues, setIssues] = useState(() => draft?.issues.map(toEdit) ?? []);
  const missingPhoto = useRef(false);
  const photo = usePhotoChoice(draft?.photos ?? []);
  const [discarding, setDiscarding] = useState(false);
  const start = machine ?? draft;
  const [values, setValues] = useState({
    name: start?.name ?? '',
    model: start?.model ?? '',
    manufacturer: start?.manufacturer ?? '',
    series: start?.series ?? '',
    machine_type: start?.machine_type ?? '',
    category: start?.category ?? '',
    department: start?.department ?? '',
    description: start?.description ?? '',
  });

  const save = useMutation({
    mutationFn: async () => {
      const data = Object.fromEntries(
        Object.entries(values).map(([name, value]) => [name, value.trim() || null]),
      ) as unknown as MachineInput;
      if (machine) return api.updateMachine(machine.id, data);
      if (!draft) return api.createMachine(data, orgId);
      const saved = await api.createMachine(
        { ...data, sources: draft.sources, issues: issues.map(toInput) },
        orgId,
      );
      // La máquina ya está guardada: que falle la foto no debe parecer que falló todo.
      if (photo.chosen)
        await api.addPhoto(saved.id, photo.chosen.token).catch(() => {
          missingPhoto.current = true;
        });
      return saved;
    },
    onSuccess: async (saved) => {
      await client.invalidateQueries();
      navigate(`/maquinas/${saved.id}`, {
        replace: Boolean(machine),
        state: { missingPhoto: missingPhoto.current },
      });
      onDone?.();
    },
  });

  const text = (name: Exclude<keyof typeof values, 'description'>, label: string) => {
    const required = name === 'name' || name === 'model';
    return (
      <Field label={label} optional={!required}>
        {(ids) => (
          <input
            {...ids}
            required={required}
            pattern={required ? '.*\\S.*' : undefined}
            maxLength={100}
            value={values[name]}
            onChange={(e) => setValues({ ...values, [name]: e.target.value })}
          />
        )}
      </Field>
    );
  };

  return (
    <form
      className="page form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {machine ? (
        <h1>{t.editMachine}</h1>
      ) : draft ? (
        <div>
          <h1>{t.reviewDraft}</h1>
          <p className="muted">{t.reviewDraftText}</p>
        </div>
      ) : (
        <h2>{t.fromScratch}</h2>
      )}
      {draft && <PhotoPicker choice={photo} />}
      <div className="columns">
        {text('name', t.name)}
        {text('model', t.model)}
        {text('manufacturer', t.manufacturer)}
        {text('series', t.series)}
        {text('machine_type', t.type)}
        {text('category', t.category)}
        {text('department', t.department)}
      </div>
      <Field label={t.description} optional>
        {(ids) => (
          <textarea
            {...ids}
            rows={4}
            maxLength={10_000}
            value={values.description}
            onChange={(e) => setValues({ ...values, description: e.target.value })}
          />
        )}
      </Field>
      {draft && (
        <>
          <Sources sources={draft.sources} />
          <DraftIssues issues={issues} onChange={setIssues} />
        </>
      )}
      {save.isError && (
        <p className="error" role="alert">
          {errorText(t, save.error)}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="button primary" disabled={save.isPending}>
          {save.isPending ? t.saving : machine ? t.save : t.addMachine}
        </button>
        {draft ? (
          <button type="button" className="button quiet delete" onClick={() => setDiscarding(true)}>
            {t.discard}
          </button>
        ) : (
          <Link
            to={machine ? `/maquinas/${machine.id}` : orgId ? `/equipos/${orgId}` : '/maquinas'}
            className="button quiet"
          >
            {t.cancel}
          </Link>
        )}
      </div>
      {discarding && (
        <Dialog
          title={t.discardDraftTitle}
          confirm={t.discard}
          cancel={t.keepEditing}
          onConfirm={() => onDone?.()}
          onCancel={() => setDiscarding(false)}
        >
          {t.discardDraftText}
        </Dialog>
      )}
    </form>
  );
}
