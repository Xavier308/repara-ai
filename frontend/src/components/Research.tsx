import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Sparkles } from 'lucide-react';
import { type FormEvent, useState } from 'react';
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
  const [step, setStep] = useState<ResearchStep>('searching');
  const status = useQuery({ queryKey: ['research'], queryFn: api.researchStatus });
  const search = useMutation({
    mutationFn: () => api.research(query.trim(), language, setStep),
    onMutate: () => setStep('searching'),
    onSuccess: (draft) => draft && onDraft(draft),
    onSettled: () => client.invalidateQueries({ queryKey: ['research'] }),
  });
  if (!status.data?.available) return null;
  const { remaining } = status.data;
  const limited = search.error instanceof ApiError && search.error.status === 429;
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
              disabled={search.isPending}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {canRecord() && (
              <Microphone
                label={t.dictate}
                disabled={search.isPending || remaining === 0}
                onText={(text) => setQuery(text.slice(0, 200))}
              />
            )}
          </div>
        )}
      </Field>
      <div className="actions">
        <button
          type="submit"
          className="button primary"
          disabled={search.isPending || remaining === 0}
        >
          <Sparkles aria-hidden /> {search.isPending ? t.building : t.build}
        </button>
      </div>
      <div role="status">
        {search.isPending ? (
          <p>{step === 'searching' ? t.searchingWeb : t.writingDraft}</p>
        ) : search.data === null ? (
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
