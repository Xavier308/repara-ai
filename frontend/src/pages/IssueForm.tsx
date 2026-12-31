import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, Plus, X } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { Navigate, useLocation, useNavigate, useParams } from 'react-router';
import Dialog from '@/components/Dialog';
import Field from '@/components/Field';
import { Failed, Loading } from '@/components/Status';
import { errorText, useTexts } from '@/i18n';
import { api, type Difficulty, type Issue, type IssueDraft, type IssueInput } from '@/services/api';

// `key` identifica cada fila en pantalla; `id` solo existe si ya está guardada.
interface StepDraft {
  key: number;
  id?: number;
  text: string;
}
interface SolutionDraft {
  key: number;
  id?: number;
  title: string;
  description: string;
  difficulty: Difficulty | null;
  est_time: string;
  steps: StepDraft[];
}

let nextKey = 0;
const newStep = (): StepDraft => ({ key: nextKey++, text: '' });
const newSolution = (): SolutionDraft => ({
  key: nextKey++,
  title: '',
  description: '',
  difficulty: null,
  est_time: '',
  steps: [newStep()],
});

const draftOf = (issue?: Issue) => ({
  title: issue?.title ?? '',
  description: issue?.description ?? '',
  keywords: issue?.keywords.join(', ') ?? '',
  solutions:
    issue?.solutions.map(
      (s): SolutionDraft => ({
        key: nextKey++,
        id: s.id,
        title: s.title,
        description: s.description,
        difficulty: s.difficulty,
        est_time: s.est_time ?? '',
        steps: s.steps.map((p) => ({ key: nextKey++, id: p.id, text: p.text })),
      }),
    ) ?? [newSolution()],
});
type Draft = ReturnType<typeof draftOf>;

const fromAssistant = (proposed: IssueDraft): Draft => ({
  title: proposed.title,
  description: proposed.description,
  keywords: proposed.keywords.join(', '),
  solutions: [
    {
      ...newSolution(),
      title: proposed.solution,
      steps: proposed.steps.map((text) => ({ key: nextKey++, text })),
    },
  ],
});

function toInput(draft: Draft): IssueInput {
  const words = draft.keywords.split(',').map((word) => word.trim());
  return {
    title: draft.title,
    description: draft.description,
    keywords: [...new Set(words.filter(Boolean))],
    solutions: draft.solutions
      // Una solución nueva sin tocar no se guarda; tampoco los pasos vacíos.
      .filter((s) => s.id || s.title.trim() || s.steps.some((p) => p.text.trim()))
      .map(({ key: _, ...s }) => ({
        ...s,
        est_time: s.est_time.trim() || null,
        steps: s.steps.filter((p) => p.text.trim()).map(({ key: _, ...p }) => p),
      })),
  };
}

export default function IssueForm() {
  const params = useParams();
  const machineId = Number(params.id);
  const issueId = params.issueId === undefined ? undefined : Number(params.issueId);
  const query = useQuery({
    queryKey: ['machine', machineId],
    queryFn: () => api.machine(machineId),
  });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  const issue = query.data.issues.find((i) => i.id === issueId);
  if (!query.data.can_edit || (issueId !== undefined && !issue)) {
    return <Navigate to={`/maquinas/${machineId}`} replace />;
  }
  return <Form key={issueId ?? 'new'} machineId={machineId} issue={issue} />;
}

function Form({ machineId, issue }: { machineId: number; issue?: Issue }) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const location = useLocation();
  const proposed: IssueDraft | undefined = issue ? undefined : location.state?.draft;
  const [draft, setDraft] = useState(() => (proposed ? fromAssistant(proposed) : draftOf(issue)));
  const [initial] = useState(() => JSON.stringify(toInput(draft)));
  const [discarding, setDiscarding] = useState(false);
  const dirty = JSON.stringify(toInput(draft)) !== initial;

  const save = useMutation({
    mutationFn: () => {
      const data = toInput(draft);
      return issue ? api.saveIssue(issue.id, machineId, data) : api.createIssue(machineId, data);
    },
    onSuccess: () => {
      // El formulario se cierra antes de refrescar: el issue editado puede cambiar de id.
      navigate(`/maquinas/${machineId}`, { replace: true });
      return client.invalidateQueries();
    },
  });

  useEffect(() => {
    if (!dirty || save.isSuccess) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty, save.isSuccess]);

  const leave = () => navigate(`/maquinas/${machineId}`, { replace: true });
  const setSolution = (key: number, change: Partial<SolutionDraft>) =>
    setDraft((d) => ({
      ...d,
      solutions: d.solutions.map((s) => (s.key === key ? { ...s, ...change } : s)),
    }));

  return (
    <form
      className="page form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <h1>{issue ? t.editIssue : t.newIssue}</h1>
      {issue?.inherited && <p className="muted">{t.inheritedNote}</p>}
      {proposed && <p className="muted">{t.draftNote}</p>}
      <Field label={t.issueTitle} hint={t.issueTitleHint}>
        {(ids) => (
          <input
            {...ids}
            required
            pattern=".*\S.*"
            maxLength={200}
            value={draft.title}
            onChange={(e) => setDraft({ ...draft, title: e.target.value })}
          />
        )}
      </Field>
      <Field label={t.description} optional>
        {(ids) => (
          <textarea
            {...ids}
            rows={3}
            maxLength={10_000}
            value={draft.description}
            onChange={(e) => setDraft({ ...draft, description: e.target.value })}
          />
        )}
      </Field>
      <Field label={t.keywords} hint={t.keywordsHint} optional>
        {(ids) => (
          <input
            {...ids}
            maxLength={1000}
            value={draft.keywords}
            onChange={(e) => setDraft({ ...draft, keywords: e.target.value })}
          />
        )}
      </Field>

      <h2>{t.solutions}</h2>
      {draft.solutions.map((solution, index) => (
        <SolutionEditor
          key={solution.key}
          number={index + 1}
          solution={solution}
          onChange={(change) => setSolution(solution.key, change)}
          onRemove={() =>
            setDraft((d) => ({
              ...d,
              solutions: d.solutions.filter((s) => s.key !== solution.key),
            }))
          }
        />
      ))}
      {draft.solutions.length < 30 && (
        <button
          type="button"
          className="button quiet"
          onClick={() => setDraft((d) => ({ ...d, solutions: [...d.solutions, newSolution()] }))}
        >
          <Plus aria-hidden /> {t.addSolution}
        </button>
      )}

      {save.isError && (
        <p className="error" role="alert">
          {errorText(t, save.error)}
        </p>
      )}
      <div className="actions form-end">
        <button type="submit" className="button primary" disabled={save.isPending}>
          {save.isPending ? t.saving : issue ? t.save : t.addIssue}
        </button>
        <button
          type="button"
          className="button quiet"
          onClick={() => (dirty ? setDiscarding(true) : leave())}
        >
          {t.cancel}
        </button>
      </div>
      {discarding && (
        <Dialog
          title={t.discardTitle}
          confirm={t.discard}
          cancel={t.keepEditing}
          onConfirm={leave}
          onCancel={() => setDiscarding(false)}
        >
          {t.discardText}
        </Dialog>
      )}
    </form>
  );
}

function SolutionEditor({
  number,
  solution,
  onChange,
  onRemove,
}: {
  number: number;
  solution: SolutionDraft;
  onChange: (change: Partial<SolutionDraft>) => void;
  onRemove: () => void;
}) {
  const t = useTexts();
  const { steps } = solution;
  const started = Boolean(solution.id || steps.some((p) => p.text.trim()));
  const move = (from: number, to: number) => {
    const next = [...steps];
    next.splice(to, 0, ...next.splice(from, 1));
    onChange({ steps: next });
  };
  return (
    <fieldset className="panel">
      <legend>{t.solutionN(number)}</legend>
      <button type="button" className="icon corner" aria-label={t.removeSolution} onClick={onRemove}>
        <X aria-hidden />
      </button>
      <Field label={t.solutionTitle}>
        {(ids) => (
          <input
            {...ids}
            required={started}
            pattern={started ? '.*\\S.*' : undefined}
            maxLength={200}
            value={solution.title}
            onChange={(e) => onChange({ title: e.target.value })}
          />
        )}
      </Field>
      <div className="columns">
        <Field label={t.difficulty} optional>
          {(ids) => (
            <select
              {...ids}
              value={solution.difficulty ?? ''}
              onChange={(e) => onChange({ difficulty: (e.target.value || null) as Difficulty })}
            >
              <option value="" />
              <option value="easy">{t.easy}</option>
              <option value="medium">{t.medium}</option>
              <option value="hard">{t.hard}</option>
            </select>
          )}
        </Field>
        <Field label={t.estTime} optional>
          {(ids) => (
            <input
              {...ids}
              placeholder={t.estTimeHint}
              maxLength={100}
              value={solution.est_time}
              onChange={(e) => onChange({ est_time: e.target.value })}
            />
          )}
        </Field>
      </div>
      <p className="label">{t.steps}</p>
      <ol className="step-editor">
        {steps.map((step, index) => (
          <li key={step.key}>
            <span className="step-mark" aria-hidden>
              {index + 1}
            </span>
            <textarea
              aria-label={t.stepN(index + 1)}
              rows={2}
              maxLength={5000}
              value={step.text}
              onChange={(e) =>
                onChange({
                  steps: steps.map((p) =>
                    p.key === step.key ? { ...p, text: e.target.value } : p,
                  ),
                })
              }
            />
            <span className="step-tools">
              <button
                type="button"
                className="icon"
                aria-label={`${t.moveUp} ${index + 1}`}
                disabled={index === 0}
                onClick={() => move(index, index - 1)}
              >
                <ArrowUp aria-hidden />
              </button>
              <button
                type="button"
                className="icon"
                aria-label={`${t.moveDown} ${index + 1}`}
                disabled={index === steps.length - 1}
                onClick={() => move(index, index + 1)}
              >
                <ArrowDown aria-hidden />
              </button>
              <button
                type="button"
                className="icon"
                aria-label={`${t.removeStep} ${index + 1}`}
                onClick={() => onChange({ steps: steps.filter((p) => p.key !== step.key) })}
              >
                <X aria-hidden />
              </button>
            </span>
          </li>
        ))}
      </ol>
      {steps.length < 100 && (
        <button
          type="button"
          className="button quiet small"
          onClick={() => onChange({ steps: [...steps, newStep()] })}
        >
          <Plus aria-hidden /> {t.addStep}
        </button>
      )}
    </fieldset>
  );
}
