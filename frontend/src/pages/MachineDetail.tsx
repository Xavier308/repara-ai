import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, ChevronDown, ClipboardPen, GraduationCap, Lightbulb, Pencil, Plus, QrCode, Trash2, Users } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router';
import Assistant from '@/components/Assistant';
import Dialog from '@/components/Dialog';
import DeleteMachine from '@/components/DeleteMachine';
import { ShareMachine, UseExample } from '@/components/Destinations';
import FindPhoto from '@/components/FindPhoto';
import Manuals from '@/components/Manuals';
import Nameplate from '@/components/Nameplate';
import PhotoCredit from '@/components/PhotoCredit';
import Photos, { Viewer } from '@/components/Photos';
import Repairs from '@/components/Repairs';
import Sources from '@/components/Sources';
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
  const missingPhoto = Boolean(useLocation().state?.missingPhoto);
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
      {/* Fuera de las columnas, para que las dos empiecen a la misma altura. */}
      {machine.org_id && (
        <p className="detail-team">
          <Link to={home} className="team-link">
            <Users aria-hidden /> {machine.org_name}
          </Link>
        </p>
      )}
      <aside>
        <Nameplate
          machine={machine}
          photo={photos[0]?.url ?? null}
          onPhoto={() => setViewing(true)}
          heading="h1"
          full
        />
        {photos[0] && <PhotoCredit photo={photos[0]} />}
        {photos.length === 0 && missingPhoto && (
          <p className="hint first" role="status">
            {t.photoNotCopied}
          </p>
        )}
        {photos.length === 0 && editable && <FindPhoto machineId={machine.id} />}
        {/* Una sola foto ya se ve en la placa. */}
        {photos.length > 1 && <Photos photos={photos} />}
        {viewing && <Viewer photos={photos} start={0} onClose={() => setViewing(false)} />}
        {machine.is_template && <UseExample machine={machine} />}
        {!machine.is_template && !editable && <p className="hint first">{t.learnerNote}</p>}
        <div className="actions first">
          {machine.org_id && (
            <Link to={`/maquinas/${machine.id}/entrenamiento`} className="button quiet small">
              <GraduationCap aria-hidden /> {t.training}
            </Link>
          )}
          {manuals.some(
            ({ reading }) => reading?.index_status === 'ready' && !reading.mismatch,
          ) && (
            <Link to={`/maquinas/${machine.id}/repaso`} className="button quiet small">
              <Lightbulb aria-hidden /> {t.review}
            </Link>
          )}
          <Link to={`/etiquetas?maquina=${machine.id}`} className="button quiet small">
            <QrCode aria-hidden /> {t.qrLabel}
          </Link>
          {editable && (
            <Link to={`/maquinas/${machine.id}/editar`} className="button quiet small">
              <Pencil aria-hidden /> {t.edit}
            </Link>
          )}
          {machine.can_delete && (
            <button
              type="button"
              className="button quiet small delete"
              onClick={() => setDeleting(true)}
            >
              <Trash2 aria-hidden /> {t.delete}
            </button>
          )}
        </div>
        {editable && !machine.org_id && <ShareMachine machine={machine} />}
        {machine.description && <p className="detail-text">{machine.description}</p>}
        <Sources sources={machine.sources} />
        {editable && (
          <>
            <Upload parent={{ machine_id: machine.id }} kind="photo" />
            <p className="hint">{t.photoLimits}</p>
          </>
        )}
        {(editable || manuals.length > 0) && <h2 className="aside-title">{t.manual}</h2>}
        {manuals.length > 0 && <Manuals files={manuals} machineName={machine.name} editable={editable} />}
        {editable && (
          <>
            <Upload parent={{ machine_id: machine.id }} kind="manual" />
            <p className="hint">{t.manualLimits}</p>
          </>
        )}
      </aside>

      <section>
        <Assistant machine={machine} />
        {!machine.is_template && <Repairs machine={machine} />}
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
        <DeleteMachine
          machine={machine}
          onDone={() => navigate(home, { replace: true })}
          onClose={() => setDeleting(false)}
        />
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
          <Sources sources={issue.sources} />
          <Photos photos={issue.files} />
          {editable && (
            <div className="upload">
              <Upload parent={{ issue_id: issue.id, on_machine_id: machine.id }} kind="photo" />
            </div>
          )}
          {editable && (
            <div className="actions">
              <Link
                to={`/maquinas/${machine.id}/reparaciones/nueva?falla=${issue.id}`}
                className="button dark small"
              >
                <ClipboardPen aria-hidden /> {t.logRepair}
              </Link>
              <Link
                to={`/maquinas/${machine.id}/fallas/${issue.id}/editar`}
                className="button quiet small"
              >
                <Pencil aria-hidden /> {t.edit}
              </Link>
              <button
                type="button"
                className="button quiet small delete"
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
