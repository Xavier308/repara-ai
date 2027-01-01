import { X } from 'lucide-react';
import Field from '@/components/Field';
import Sources from '@/components/Sources';
import { useTexts } from '@/i18n';
import type { IssueInput, ResearchedIssue, Source } from '@/services/api';

/** Falla del borrador mientras se revisa. Los pasos se editan juntos, uno por línea. */
export interface IssueEdit extends Omit<ResearchedIssue, 'steps'> {
  key: number;
  steps: string;
}

export const toEdit = (issue: ResearchedIssue, key: number): IssueEdit => ({
  ...issue,
  key,
  steps: issue.steps.map((step) => step.replace(/\s+/g, ' ')).join('\n'),
});

export const toInput = (issue: IssueEdit): IssueInput & { sources: Source[] } => ({
  title: issue.title,
  description: issue.description,
  keywords: issue.keywords,
  sources: issue.sources,
  solutions: [
    {
      title: issue.solution,
      description: '',
      difficulty: null,
      est_time: null,
      steps: issue.steps
        .split('\n')
        .filter((line) => line.trim())
        .slice(0, 100)
        .map((text) => ({ text })),
    },
  ],
});

/** Fallas que propuso la IA: se corrigen o se quitan antes de guardar la máquina. */
export default function DraftIssues({
  issues,
  onChange,
}: {
  issues: IssueEdit[];
  onChange: (issues: IssueEdit[]) => void;
}) {
  const t = useTexts();
  const edit = (key: number, change: Partial<IssueEdit>) =>
    onChange(issues.map((issue) => (issue.key === key ? { ...issue, ...change } : issue)));
  return (
    <>
      <h2>{t.issues}</h2>
      {issues.length === 0 && <p className="muted">{t.noDraftIssues}</p>}
      {issues.map((issue, index) => (
        <fieldset key={issue.key} className="panel">
          <legend>{t.issueN(index + 1)}</legend>
          <button
            type="button"
            className="icon corner"
            aria-label={`${t.removeIssue} ${index + 1}`}
            title={t.removeIssue}
            onClick={() => onChange(issues.filter(({ key }) => key !== issue.key))}
          >
            <X aria-hidden />
          </button>
          <Field label={t.issueTitle}>
            {(ids) => (
              <input
                {...ids}
                required
                pattern=".*\S.*"
                maxLength={200}
                value={issue.title}
                onChange={(e) => edit(issue.key, { title: e.target.value })}
              />
            )}
          </Field>
          <Field label={t.description} optional>
            {(ids) => (
              <textarea
                {...ids}
                rows={2}
                maxLength={10_000}
                value={issue.description}
                onChange={(e) => edit(issue.key, { description: e.target.value })}
              />
            )}
          </Field>
          <Field label={t.solutionTitle}>
            {(ids) => (
              <input
                {...ids}
                required
                pattern=".*\S.*"
                maxLength={200}
                value={issue.solution}
                onChange={(e) => edit(issue.key, { solution: e.target.value })}
              />
            )}
          </Field>
          <Field label={t.steps} hint={t.stepPerLine}>
            {(ids) => (
              <textarea
                {...ids}
                rows={4}
                maxLength={5000}
                value={issue.steps}
                onChange={(e) => edit(issue.key, { steps: e.target.value })}
              />
            )}
          </Field>
          <Sources sources={issue.sources} />
        </fieldset>
      ))}
    </>
  );
}
