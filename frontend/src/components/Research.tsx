import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Sparkles } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import BuildProgress from '@/components/BuildProgress';
import Field from '@/components/Field';
import Microphone from '@/components/Microphone';
import { errorText, useLanguage } from '@/i18n';
import { ApiError, api, type MachineDraft, type ResearchStep } from '@/services/api';
import { canRecord } from '@/voice';

/** Se dice qué máquina es y la IA la busca en internet. Devuelve un borrador para revisar. */
export default function Research({ onDraft }: { onDraft: (draft: MachineDraft) => void }) {
  const { t, language } = useLanguage();
  const client = useQueryClient();
  const [query, setQuery] = useState('');
  const [steps, setSteps] = useState<ResearchStep[]>([]);
  const status = useQuery({ queryKey: ['research'], queryFn: api.researchStatus });
  const search = useMutation({
    mutationFn: () => api.research(query.trim(), language, (step) => setSteps((old) => [...old, step])),
    onMutate: () => setSteps([]),
    onSuccess: (draft) => draft && onDraft(draft),
    onSettled: () => client.invalidateQueries({ queryKey: ['research'] }),
  });
  if (!status.data?.available) return null;
  const { remaining } = status.data;
  const limited = search.error instanceof ApiError && search.error.status === 429;
  if (search.isPending)
    return (
      <section className="panel research">
        <BuildProgress query={query.trim()} steps={steps} />
      </section>
    );
  return (
    <form
      className="panel research"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        search.mutate();
      }}
    >
      <h2>{t.buildWithAi}</h2>
      <p>{t.buildWithAiText}</p>
      <Field label={t.whichMachine} hint={t.whichMachineHint}>
        {(ids) => (
          <div className="dictate">
            <input
              {...ids}
              required
              pattern=".*\S.*\S.*"
              maxLength={200}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {canRecord() && (
              <Microphone
                label={t.dictate}
                disabled={remaining === 0}
                onText={(text) => setQuery(text.slice(0, 200))}
              />
            )}
          </div>
        )}
      </Field>
      <div className="actions">
        <button type="submit" className="button primary" disabled={remaining === 0}>
          <Sparkles aria-hidden /> {t.build}
        </button>
      </div>
      <div role="status">
        {search.data === null ? (
          <p>{t.machineNotFound}</p>
        ) : (
          <p className="hint">{t.buildsLeft(remaining)}</p>
        )}
      </div>
      {search.isError && (
        <p className="error" role="alert">
          {limited
            ? t.buildsLeft(0)
            : search.error instanceof ApiError && search.error.status >= 500
              ? t.buildFailed
              : errorText(t, search.error)}
        </p>
      )}
    </form>
  );
}
