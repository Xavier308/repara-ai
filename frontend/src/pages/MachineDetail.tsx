import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, ChevronDown, Pencil, Plus, Trash2, Users } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import Assistant from '@/components/Assistant';
import Dialog from '@/components/Dialog';
import { AddToTeam } from '@/components/AddToTeam';
import Manuals from '@/components/Manuals';
import Nameplate from '@/components/Nameplate';
import Photos, { Viewer } from '@/components/Photos';
import { Failed, Loading } from '@/components/Status';
import Upload from '@/components/Upload';
import { errorText, useTexts } from '@/i18n';
import { api, type Issue, type Machine, type Solution } from '@/services/api';

/** Minúsculas y sin acentos, para que "presion" encuentre "presión". */
const plain = (text: string) =>
  text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase();

export default function MachineDetail() {
  const id = Number(useParams().id);
  const query = useQuery({ queryKey: ['machine', id], queryFn: () => api.machine(id) });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  return <Detail key={id} machine={query.data} />;
}

function Detail({ machine }: { machine: Machine }) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [filter, setFilter] = useState('');
  const [params] = useSearchParams();
  const wanted = Number(params.get('falla')); // la que se eligió en la búsqueda
  const [deleting, setDeleting] = useState(false);
  const editable = machine.can_edit;
  // La API pone primero los archivos propios: la placa muestra una foto del usuario si la hay.
  const photos = machine.files.filter((file) => file.mime.startsWith('image/'));
  const manuals = machine.files.filter((file) => file.mime === 'application/pdf');
  const [viewing, setViewing] = useState(false);
  const home = machine.org_id ? `/equipos/${machine.org_id}` : '/maquinas';

  const fork = useMutation({
    mutationFn: () => api.forkMachine(machine.id),
    onSuccess: async (copy) => {
      await client.invalidateQueries({ queryKey: ['machines'] });
      navigate(`/maquinas/${copy.id}`);
    },
  });
  const remove = useMutation({
    mutationFn: () => api.deleteMachine(machine.id),
    onSuccess: () => {
      navigate(home, { replace: true });
      client.removeQueries({ queryKey: ['machine', machine.id] });
      client.invalidateQueries({ queryKey: ['machines'] });
    },
  });

  const words = plain(filter).split(/\s+/).filter(Boolean);
  const literal = machine.issues.filter((issue) => {
    const text = plain([issue.title, issue.description, ...issue.keywords].join(' '));
    return words.every((word) => text.includes(word));
  });

  // Si las palabras no aparecen tal cual, se busca por significado en esta misma máquina.
  const phrase = literal.length === 0 ? filter.trim() : '';
  const [asked, setAsked] = useState('');
  useEffect(() => {
    const timer = setTimeout(() => setAsked(phrase), 400);
    return () => clearTimeout(timer);
  }, [phrase]);
  const smart = useQuery({
    queryKey: ['search', asked, machine.id],
    queryFn: () => api.search(asked, machine.id),
    enabled: asked !== '',
  });
  const searching = phrase !== '' && (phrase !== asked || smart.isPending);
  const found = searching || !phrase ? [] : (smart.data?.items ?? []);
  const shown = phrase
    ? found.flatMap((hit) => machine.issues.find((issue) => issue.id === hit.issue_id) ?? [])
    : literal;

  return (
    <div className="page detail">
      <aside>
        {machine.org_id && (
          <p className="first">
            <Link to={home} className="team-link">
              <Users aria-hidden /> {machine.org_name}
            </Link>
          </p>
        )}
        <Nameplate
          machine={machine}
          photo={photos[0]?.url ?? null}
          onPhoto={() => setViewing(true)}
          heading="h1"
          full
        />
        {/* Una sola foto ya se ve en la placa. */}
        {photos.length > 1 && <Photos photos={photos} />}
        {viewing && <Viewer photos={photos} start={0} onClose={() => setViewing(false)} />}
        {editable && (
          <>
            <Upload parent={{ machine_id: machine.id }} kind="photo" />
            <p className="hint">{t.photoLimits}</p>
          </>
        )}
        {machine.description && <p className="detail-text">{machine.description}</p>}
        {editable ? (
          <>
            <div className="actions">
              <Link to={`/maquinas/${machine.id}/editar`} className="button quiet small">
                <Pencil aria-hidden /> {t.edit}
              </Link>
              {machine.can_delete && (
                <button
                  type="button"
                  className="button quiet small"
                  onClick={() => setDeleting(true)}
                >
                  <Trash2 aria-hidden /> {t.delete}
                </button>
              )}
            </div>
            {!machine.org_id && <AddToTeam machine={machine} />}
          </>
        ) : !machine.is_template ? (
          <p className="hint first">{t.learnerNote}</p>
        ) : (
          <>
            <button
              type="button"
              className="button primary"
              disabled={fork.isPending}
              onClick={() => fork.mutate()}
            >
              {fork.isPending ? t.customizing : t.customize}
            </button>
            <p className="hint">{t.customizeHint}</p>
            {fork.isError && (
              <p className="error" role="alert">
                {errorText(t, fork.error)}
              </p>
            )}
            <AddToTeam machine={machine} />
          </>
        )}
        {(editable || manuals.length > 0) && <h2 className="aside-title">{t.manual}</h2>}
        {manuals.length > 0 && <Manuals files={manuals} />}
        {editable && (
          <>
            <Upload parent={{ machine_id: machine.id }} kind="manual" />
            <p className="hint">{t.manualLimits}</p>
          </>
        )}
      </aside>

      <section>
        <Assistant machine={machine} />
        <div className="page-head">
          <h2>{t.issues}</h2>
          {editable && machine.issues.length > 0 && (
            <Link to={`/maquinas/${machine.id}/fallas/nueva`} className="button quiet">
              <Plus aria-hidden /> {t.addIssue}
            </Link>
          )}
        </div>
        {machine.issues.length > 3 && (
          <input
            type="search"
            className="filter"
            aria-label={t.filterIssues}
            placeholder={t.filterIssues}
            maxLength={200}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        )}
        {machine.issues.length === 0 ? (
          <div className="empty">
            <h3>{t.noIssues}</h3>
            {editable && (
              <>
                <p>{t.noIssuesText}</p>
                <Link to={`/maquinas/${machine.id}/fallas/nueva`} className="button primary">
                  <Plus aria-hidden /> {t.addIssue}
                </Link>
              </>
            )}
          </div>
        ) : (
          <ul className="issues">
            {shown.map((issue) => (
              // Al copiarse, un issue heredado cambia de id: la fila sigue siendo la misma.
              <IssueRow
                key={issue.overrides_issue_id ?? issue.id}
                issue={issue}
                machine={machine}
                wanted={issue.id === wanted}
              />
            ))}
          </ul>
        )}
        {searching && <Loading />}
        {phrase && !searching && shown.length === 0 && (
          <p className="notice" role="status">
            {t.noIssueMatch}{' '}
            <Link to={`/buscar?${new URLSearchParams({ q: filter.trim() })}`}>
              {t.searchEverywhere}
            </Link>
          </p>
        )}
      </section>

      {deleting && (
        <Dialog
          title={t.deleteMachineTitle(machine.name)}
          confirm={t.delete}
          busy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate()}
          onCancel={() => setDeleting(false)}
        >
          {t.deleteMachineText}
        </Dialog>
      )}
    </div>
  );
}

function IssueRow({
  issue,
  machine,
  wanted,
}: {
  issue: Issue;
  machine: Machine;
  wanted: boolean;
}) {
  const t = useTexts();
  const client = useQueryClient();
  const [open, setOpen] = useState(wanted);
  const [lastWanted, setLastWanted] = useState(wanted);
  if (wanted !== lastWanted) {
    // Se llegó a ella desde una cita del asistente, con la página ya abierta.
    setLastWanted(wanted);
    if (wanted) setOpen(true);
  }
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (wanted) row.current?.scrollIntoView({ block: 'start' });
  }, [wanted]);
  const [deleting, setDeleting] = useState(false);
  const editable = machine.can_edit;
  const remove = useMutation({
    mutationFn: () => api.deleteIssue(issue.id, machine.id),
    onSuccess: () => client.invalidateQueries(),
  });
  const panel = `issue-${issue.id}`;

  return (
    <li ref={row} className={open ? 'issue open' : 'issue'}>
      <h3>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panel}
          onClick={() => setOpen(!open)}
        >
          <span>{issue.title}</span>
          <ChevronDown aria-hidden />
        </button>
      </h3>
      {open && (
        <div id={panel} className="issue-body">
          {issue.description && <p className="issue-text">{issue.description}</p>}
          {issue.keywords.length > 0 && (
            <ul className="tags" aria-label={t.keywords}>
              {issue.keywords.map((word) => (
                <li key={word}>{word}</li>
              ))}
            </ul>
          )}
          {issue.solutions.length === 0 && <p className="muted">{t.noSolutions}</p>}
          {/* Por posición: los ids también cambian al copiarse, y se perderían los pasos marcados. */}
          {issue.solutions.map((solution, index) => (
            <SolutionView key={index} solution={solution} />
          ))}
          <Photos photos={issue.files} />
          {editable && (
            <div className="upload">
              <Upload parent={{ issue_id: issue.id, on_machine_id: machine.id }} kind="photo" />
            </div>
          )}
          {editable && (
            <div className="actions">
              <Link
                to={`/maquinas/${machine.id}/fallas/${issue.id}/editar`}
                className="button quiet small"
              >
                <Pencil aria-hidden /> {t.edit}
              </Link>
              <button
                type="button"
                className="button quiet small"
                onClick={() => setDeleting(true)}
              >
                <Trash2 aria-hidden /> {t.delete}
              </button>
            </div>
          )}
        </div>
      )}
      {deleting && (
        <Dialog
          title={t.deleteIssueTitle}
          confirm={t.delete}
          busy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate()}
          onCancel={() => setDeleting(false)}
        >
          {t.deleteIssueText}
        </Dialog>
      )}
    </li>
  );
}

function SolutionView({ solution }: { solution: Solution }) {
  const t = useTexts();
  const [done, setDone] = useState<ReadonlySet<number>>(new Set());
  const toggle = (index: number) => {
    const next = new Set(done);
    if (!next.delete(index)) next.add(index);
    setDone(next);
  };
  const total = solution.steps.length;
  const facts = [
    solution.difficulty && `${t.difficulty}: ${t[solution.difficulty]}`,
    solution.est_time && `${t.time}: ${solution.est_time}`,
  ].filter(Boolean);

  return (
    <article className="solution">
      <h4>{solution.title}</h4>
      {facts.length > 0 && <p className="muted">{facts.join(', ')}</p>}
      {solution.description && <p>{solution.description}</p>}
      {total > 0 && (
        <ol className="steps">
          {solution.steps.map((step, index) => (
            <li key={step.id} className={done.has(index) ? 'done' : undefined}>
              <label>
                <input
                  type="checkbox"
                  checked={done.has(index)}
                  onChange={() => toggle(index)}
                />
                <span className="step-mark" aria-hidden>
                  {done.has(index) ? <Check /> : index + 1}
                </span>
                <span>{step.text}</span>
              </label>
              <Photos photos={step.files} />
            </li>
          ))}
        </ol>
      )}
      {done.size > 0 && (
        <p className="progress" role="status">
          {done.size === total ? t.allDone : t.stepsDone(done.size, total)}
          <button type="button" className="link" onClick={() => setDone(new Set())}>
            {t.startOver}
          </button>
        </p>
      )}
    </article>
  );
}
