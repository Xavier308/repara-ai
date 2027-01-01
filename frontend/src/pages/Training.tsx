import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Check, ChevronRight, Printer } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import { Failed, Loading } from '@/components/Status';
import { errorText, useLanguage, useTexts } from '@/i18n';
import {
  api,
  type Machine,
  otherModel,
  type Signoff,
  type Trainee,
  type Training as Data,
  type TrainingItem,
} from '@/services/api';
import { useSession } from '@/session';

const DAY = 24 * 3600 * 1000;
const SOON = 30 * DAY;

type State = 'pending' | 'valid' | 'soon' | 'expired';

function stateOf(signoff?: Signoff): State {
  if (!signoff) return 'pending';
  if (!signoff.expires_at) return 'valid';
  const left = Date.parse(signoff.expires_at) - Date.now();
  return left <= 0 ? 'expired' : left < SOON ? 'soon' : 'valid';
}

/** Firmas vigentes de una persona, por tarea. */
function signedBy(data: Data, userId: number) {
  return new Map(
    data.signoffs.filter((s) => s.trainee_id === userId).map((s) => [s.item_id, s] as const),
  );
}

function useDay() {
  const { language } = useLanguage();
  const format = new Intl.DateTimeFormat(language, { dateStyle: 'medium' });
  return (value: string) => format.format(new Date(value));
}

/** Qué ha aprendido cada persona del equipo en una máquina. */
export default function Training() {
  const t = useTexts();
  const id = Number(useParams().id);
  const [params] = useSearchParams();
  const machine = useQuery({ queryKey: ['machine', id], queryFn: () => api.machine(id) });
  const query = useQuery({ queryKey: ['training', id], queryFn: () => api.training(id) });
  if (machine.isError) return <Failed error={machine.error} retry={machine.refetch} />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  if (machine.isPending || query.isPending) return <Loading />;

  const data = query.data;
  // Quien no firma solo se ve a sí mismo: va directo a lo suyo.
  const wanted = data.can_sign ? Number(params.get('persona')) : data.people[0]?.user_id;
  const person = data.people.find((p) => p.user_id === wanted);
  const base = `/maquinas/${id}`;
  const empty = data.items.length === 0;

  return (
    <div className="page training">
      <Link
        to={person && data.can_sign ? `${base}/entrenamiento` : base}
        className="team-link no-print"
      >
        <ArrowLeft aria-hidden /> {person && data.can_sign ? t.everyoneProgress : machine.data.name}
      </Link>
      <div className="page-head">
        <div>
          <h1>{t.training}</h1>
          <p className="muted">
            {[machine.data.name, otherModel(machine.data), machine.data.org_name]
              .filter(Boolean)
              .join(', ')}
          </p>
        </div>
        {data.can_sign && !person && !empty && (
          <Link to={`${base}/entrenamiento/editar`} className="button quiet">
            {t.editChecklist}
          </Link>
        )}
      </div>
      {empty ? (
        <div className="empty">
          <h2>{t.noChecklist}</h2>
          <p>{data.can_sign ? t.noChecklistText : t.noChecklistLearner}</p>
          {data.can_sign && (
            <Link to={`${base}/entrenamiento/editar`} className="button primary">
              {t.createChecklist}
            </Link>
          )}
        </div>
      ) : person ? (
        <Person key={person.user_id} machine={machine.data} data={data} person={person} />
      ) : (
        <>
          <p className="muted">
            {t.checklistFacts(data.items.length, data.renew_months)} {t.pickPerson}
          </p>
          <ul className="rows progress-rows">
            {data.people.map((p) => (
              <Progress key={p.user_id} data={data} person={p} />
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

const nameOf = (person: Trainee, guest: string) => person.name ?? person.email ?? guest;

function Progress({ data, person }: { data: Data; person: Trainee }) {
  const t = useTexts();
  const signed = signedBy(data, person.user_id);
  const states = data.items.map((item) => stateOf(signed.get(item.id)));
  const count = (state: State) => states.filter((s) => s === state).length;
  const done = count('valid') + count('soon');
  const notes = [
    count('expired') > 0 && t.expiredCount(count('expired')),
    count('soon') > 0 && t.soonCount(count('soon')),
  ].filter(Boolean);
  return (
    <li>
      <Link to={`?persona=${person.user_id}`}>
        <span>
          <strong>
            {nameOf(person, t.guest)}
            {person.is_me && ` (${t.you})`}
          </strong>
          <span className="muted">
            {t[person.role]}, {t.learned(done, states.length)}
          </span>
          {notes.length > 0 && <span className="error">{notes.join(', ')}</span>}
        </span>
        <progress value={done} max={states.length} aria-label={t.learned(done, states.length)} />
        <ChevronRight aria-hidden />
      </Link>
    </li>
  );
}

function Person({ machine, data, person }: { machine: Machine; data: Data; person: Trainee }) {
  const t = useTexts();
  const day = useDay();
  const client = useQueryClient();
  const { user } = useSession();
  const [chosen, setChosen] = useState<ReadonlySet<number>>(new Set());
  const [name, setName] = useState(user?.name ?? '');
  const canSign = data.can_sign && !person.is_me;
  const signed = signedBy(data, person.user_id);
  const done = data.items.filter((item) =>
    ['valid', 'soon'].includes(stateOf(signed.get(item.id))),
  ).length;

  const sign = useMutation({
    mutationFn: async () => {
      if (name.trim() !== user?.name) client.setQueryData(['me'], await api.rename(name));
      return api.signTraining(machine.id, person.user_id, [...chosen]);
    },
    onSuccess: (saved) => {
      setChosen(new Set());
      client.setQueryData(['training', machine.id], saved);
      return client.invalidateQueries({ queryKey: ['training-history', machine.id] });
    },
  });
  const undo = useMutation({
    mutationFn: (id: number) => api.undoSignoff(id),
    onSettled: () => client.invalidateQueries(),
  });
  const toggle = (id: number) => {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    setChosen(next);
  };

  const sections: { title: string; items: TrainingItem[] }[] = [];
  for (const item of data.items) {
    const last = sections.at(-1);
    if (last?.title === item.section) last.items.push(item);
    else sections.push({ title: item.section, items: [item] });
  }

  return (
    <>
      <div className="person-head">
        <h2>{nameOf(person, t.guest)}</h2>
        {person.name && person.email && <p className="muted">{person.email}</p>}
        <p>{t.learned(done, data.items.length)}</p>
        <progress value={done} max={data.items.length} aria-hidden />
        {canSign && <p className="hint no-print">{t.signHint}</p>}
        {data.can_sign && person.is_me && <p className="hint no-print">{t.notYourself}</p>}
      </div>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          sign.mutate();
        }}
      >
        {sections.map((section, index) => (
          <section key={index}>
            {section.title && <h3>{section.title}</h3>}
            <ul className="tasks">
              {section.items.map((item) => {
                const signoff = signed.get(item.id);
                const state = stateOf(signoff);
                const open = canSign && state !== 'valid';
                return (
                  <li key={item.id} className={state}>
                    <label>
                      {open ? (
                        <input
                          type="checkbox"
                          checked={chosen.has(item.id)}
                          onChange={() => toggle(item.id)}
                        />
                      ) : (
                        <span className="task-mark" aria-hidden>
                          {state === 'valid' || state === 'soon' ? <Check /> : null}
                        </span>
                      )}
                      <span>{item.text}</span>
                    </label>
                    <p className="hint">
                      {signoff ? (
                        <>
                          {t.signedOn(signoff.signed_name, day(signoff.created_at))}
                          {signoff.expires_at && (
                            <span className={state === 'valid' ? undefined : 'error'}>
                              {'. '}
                              {state === 'expired'
                                ? t.expiredOn(day(signoff.expires_at))
                                : t.expiresOn(day(signoff.expires_at))}
                            </span>
                          )}
                          {signoff.item_text !== item.text && ` ${t.signedAs(signoff.item_text)}`}
                          {signoff.can_undo && (
                            <button
                              type="button"
                              className="link no-print"
                              disabled={undo.isPending}
                              onClick={() => undo.mutate(signoff.id)}
                            >
                              {t.undo}
                            </button>
                          )}
                        </>
                      ) : (
                        t.notTaught
                      )}
                    </p>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
        {undo.isError && (
          <p className="error" role="alert">
            {errorText(t, undo.error)}
          </p>
        )}
        {chosen.size > 0 && (
          <div className="sign-bar no-print">
            <label>
              {t.signature}
              <input
                required
                pattern=".*\S.*"
                autoComplete="name"
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <button type="submit" className="button primary" disabled={sign.isPending}>
              {sign.isPending ? t.saving : t.signTasks(chosen.size)}
            </button>
            {sign.isError && (
              <p className="error" role="alert">
                {errorText(t, sign.error)}
              </p>
            )}
          </div>
        )}
      </form>
      <div className="actions no-print">
        <button type="button" className="button quiet" onClick={() => window.print()}>
          <Printer aria-hidden /> {t.printRecord}
        </button>
      </div>
      <History machineId={machine.id} userId={person.user_id} />
    </>
  );
}

/** Todas las firmas, también las vencidas y las de tareas que ya no están. */
function History({ machineId, userId }: { machineId: number; userId: number }) {
  const t = useTexts();
  const day = useDay();
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ['training-history', machineId, userId],
    queryFn: () => api.trainingHistory(machineId, userId),
    enabled: open,
  });
  return (
    <details className="history no-print" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{t.allSignatures}</summary>
      {open && query.isPending && <Loading />}
      {query.isError && <Failed error={query.error} retry={query.refetch} />}
      {query.data?.length === 0 && <p className="muted">{t.noSignatures}</p>}
      <ul>
        {query.data?.map((signoff) => (
          <li key={signoff.id}>
            {signoff.item_text}
            <span className="hint">
              {t.signedOn(signoff.signed_name, day(signoff.created_at))}
              {signoff.signed_email && ` (${signoff.signed_email})`}
              {signoff.item_id === null && `. ${t.noLongerListed}`}
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}
