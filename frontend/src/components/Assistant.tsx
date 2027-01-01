import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, ClipboardList, LoaderCircle, Plus, Volume2 } from 'lucide-react';
import { type FormEvent, Fragment, type ReactNode, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { blocks } from '@/answer';
import Microphone from '@/components/Microphone';
import Reader from '@/components/Reader';
import { errorText, type Texts, useTexts } from '@/i18n';
import {
  ApiError,
  api,
  type Chat,
  type ChatMessage,
  type ChatStep,
  type Citation,
  type IssueDraft,
  type Machine,
} from '@/services/api';
import { canRecord, unlockSpeech } from '@/voice';

/** Contesta preguntas sobre la máquina con su manual y sus fallas, y cita de dónde lo sacó. */
export default function Assistant({ machine }: { machine: Machine }) {
  const t = useTexts();
  const client = useQueryClient();
  const queryKey = ['chat', machine.id];
  const chat = useQuery({ queryKey, queryFn: () => api.chat(machine.id) });
  const [text, setText] = useState('');
  const [steps, setSteps] = useState<ChatStep[]>([]);
  const end = useRef<HTMLLIElement>(null);
  const [reading, setReading] = useState<number | null>(null); // mensaje que se lee en voz alta
  const byVoice = useRef(false);

  const ask = useMutation({
    mutationFn: (question: string) => 
      api.ask(machine.id, question, (step) => setSteps((old) => [...old, step])),
    onMutate: () => {
      setReading(null);
      setSteps([]);
      setText('');
    },
    onSuccess: ({ remaining, messages }) => {
      client.setQueryData<Chat>(
        queryKey,
        (old) => old && { ...old, remaining, messages: [...old.messages, ...messages] },
      );
      // A quien preguntó hablando se le contesta hablando.
      if (byVoice.current) setReading(messages.at(-1)?.id ?? null);
    },
    onError: (_error, question) => setText(question), // para no tener que escribirla otra vez
  });
  const clear = useMutation({
    mutationFn: () => api.clearChat(machine.id),
    onSuccess: () =>
      client.setQueryData<Chat>(queryKey, (old) => old && { ...old, messages: [] }),
  });

  const count = chat.data?.messages.length ?? 0;
  useEffect(() => {
    // Mueve solo la lista, no la página.
    const list = end.current?.parentElement;
    const last = end.current?.previousElementSibling;
    if (!list || !(last instanceof HTMLElement)) return;
    list.scrollTop = last.offsetTop - list.offsetTop;
  }, [count, ask.isPending, steps.length]);

  if (!chat.data?.available) return null; // sin clave de OpenRouter no hay asistente
  const { messages, remaining } = chat.data;
  const spoken = messages.find((message) => message.id === reading);
  // Solo en la última respuesta con algo que seguir: repetida en todas, nadie la lee.
  const sopNote = messages.findLast((m) => m.role === 'assistant' && m.citations.length > 0)?.id;
  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const question = text.trim();
    if (!question || ask.isPending) return;
    byVoice.current = false;
    ask.mutate(question);
  };

  return (
    <div className="assistant">
      <header>
        <h2>{t.assistant}</h2>
        {messages.length > 0 && !ask.isPending && (
          <button
            type="button"
            className="link"
            disabled={clear.isPending}
            onClick={() => clear.mutate()}
          >
            {t.clearChat}
          </button>
        )}
        {messages.length === 0 && <p className="muted">{t.assistantIntro}</p>}
      </header>

      {(messages.length > 0 || ask.isPending) && (
        <ol className="thread" aria-live="polite">
          {messages.map((message) =>
            message.role === 'user' ? (
              <li key={message.id} className="asked">
                {message.content}
              </li>
            ) : (
              <li key={message.id} className="answered">
                <Answer message={message} machine={machine} />
                {message.id === sopNote && (
                  <p className="sop-note">
                    <ClipboardList aria-hidden />
                    <span>
                      <strong>{t.sopTitle}</strong> {t.sopText}
                    </span>
                  </p>
                )}
                {reading !== message.id && (
                  <button
                    type="button"
                    className="button quiet small listen"
                    onClick={() => {
                      unlockSpeech();
                      setReading(message.id);
                    }}
                  >
                    <Volume2 aria-hidden /> {t.listen}
                  </button>
                )}
              </li>
            ),
          )}
          {ask.isPending && (
            <>
              <li className="asked">{ask.variables}</li>
              <Working steps={steps} />
            </>
          )}
          <li ref={end} hidden />
        </ol>
      )}

      {messages.length === 0 && !ask.isPending && remaining > 0 && (
        <ul className="examples">
          {t.assistantExamples.map((example) => (
            <li key={example}>
              <button
                type="button"
                className="button quiet small"
                onClick={() => {
                  byVoice.current = false;
                  ask.mutate(example);
                }}
              >
                {example}
              </button>
            </li>
          ))}
        </ul>
      )}

      {spoken && (
        <Reader
          key={spoken.id}
          machineId={machine.id}
          message={spoken}
          onClose={() => setReading(null)}
        />
      )}

      {remaining > 0 || ask.isPending ? (
        <form onSubmit={submit}>
          <textarea
            rows={1}
            aria-label={t.yourQuestion}
            placeholder={t.questionPlaceholder}
            maxLength={1000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                submit();
              }
            }}
          />
          <button type="submit" className="button dark" disabled={ask.isPending || !text.trim()}>
            {t.ask}
          </button>
          {canRecord() && (
            <Microphone
              machineId={machine.id}
              label={t.speakQuestion}
              disabled={ask.isPending}
              onStart={() => setReading(null)}
              onText={(question) => {
                byVoice.current = true;
                ask.mutate(question);
              }}
            />
          )}
        </form>
      ) : (
        <p className="muted">{t.assistantLimit}</p>
      )}
      {ask.isError && (
        <p className="error" role="alert">
          {failure(t, ask.error)}
        </p>
      )}
      {remaining > 0 && (
        <p className="hint">
          {t.assistantCaution} {t.questionsLeft(remaining)}.
        </p>
      )}
    </div>
  );
}

function failure(t: Texts, error: unknown): string {
  const status = error instanceof ApiError ? error.status : -1;
  if (status === 429) return t.assistantLimit;
  return status >= 500 ? t.assistantFailed : errorText(t, error);
}

function describe(t: Texts, step: ChatStep): string {
  if (step.step === 'search') return t.stepSearch(step.query);
  if (step.step === 'read') return t.stepRead(step.first, step.last);
  if (step.step === 'draft') return t.stepDraft;
  return step.step === 'log' ? t.stepLog : t.stepIssues;
}

/** Lo que ya hizo, y abajo lo que hace ahora. El servidor avisa de cada paso al terminarlo. */
function Working({ steps }: { steps: ChatStep[] }) {
  const t = useTexts();
  const done = [...new Set(steps.map((step) => describe(t, step)))];
  return (
    <li className="working">
      <ul>
        {done.map((text) => (
          <li key={text}>
            <Check aria-hidden /> {text}
          </li>
        ))}
        <li className="now">
          <LoaderCircle aria-hidden /> {done.length ? t.stepAnswering : t.stepThinking}
        </li>
      </ul>
    </li>
  );
}

function Answer({ message, machine }: { message: ChatMessage; machine: Machine }) {
  const t = useTexts();
  const inline = (text: string): ReactNode[] =>
    text.split(/(\*\*[^*]+\*\*|\[\[\d+\]\])/).map((part, index) => {
      const mark = /^\[\[(\d+)\]\]$/.exec(part);
      const citation = mark && message.citations[Number(mark[1]) - 1];
      if (citation) return <Cite key={index} citation={citation} machine={machine} />;
      if (part.startsWith('**') && part.length > 4)
        return <strong key={index}>{inline(part.slice(2, -2))}</strong>;
      return <Fragment key={index}>{part}</Fragment>;
    });
  return (
    <>
      {blocks(message.content).map((block, index) => {
        if (block.kind === 'text') return <p key={index}>{inline(block.lines[0])}</p>;
        const items = block.lines.map((line, n) => <li key={n}>{inline(line)}</li>);
        return block.kind === 'numbers' ? (
          <ol key={index} start={block.start}>
            {items}
          </ol>
        ) : (
          <ul key={index}>{items}</ul>
        );
      })}
      {message.citations.length === 0 && <p className="hint">{t.uncited}</p>}
      {message.draft && <SaveDraft draft={message.draft} machine={machine} />}
    </>
  );
}

/** Abre el formulario ya relleno. Un ejemplo es de solo lectura: primero se personaliza. */
function SaveDraft({ draft, machine }: { draft: IssueDraft; machine: Machine }) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const open = useMutation({
    mutationFn: async () =>
      machine.is_template ? (await api.forkMachine(machine.id)).id : machine.id,
    onSuccess: (id) => {
      if (machine.is_template) client.invalidateQueries({ queryKey: ['machines'] });
      navigate(`/maquinas/${id}/fallas/nueva`, { state: { draft } });
    },
  });
  if (!machine.can_edit && !machine.is_template) return null; // un aprendiz no puede guardarla
  if (machine.issues.some((issue) => issue.title === draft.title)) return null; // ya la guardó
  return (
    <div className="save-draft">
      <button
        type="button"
        className="button quiet small"
        disabled={open.isPending}
        onClick={() => open.mutate()}
      >
        <Plus aria-hidden /> {t.saveDraft}
      </button>
      <p className="hint">{machine.is_template ? t.saveDraftExample : t.saveDraftHint}</p>
      {open.isError && (
        <p className="error" role="alert">
          {errorText(t, open.error)}
        </p>
      )}
    </div>
  );
}

function Cite({ citation, machine }: { citation: Citation; machine: Machine }) {
  const t = useTexts();
  if (citation.repair_id)
    return (
      <Link
        className="cite"
        title={citation.title}
        to={`?reparacion=${citation.repair_id}`}
        replace
      >
        {t.citeRepair}
      </Link>
    );
  if (citation.issue_id) {
    // Si el usuario ya editó la falla del ejemplo, su copia tiene otro id.
    const issue = machine.issues.find(
      ({ id, overrides_issue_id: original }) =>
        id === citation.issue_id || original === citation.issue_id,
    );
    if (!issue)
      return (
        <span className="cite" title={citation.title}>
          {t.citeIssue}
        </span>
      );
    return (
      <Link className="cite" title={issue.title} to={`?falla=${issue.id}`} replace>
        {t.citeIssue}
      </Link>
    );
  }
  const url = machine.files.find((file) => file.id === citation.file_id)?.url;
  const label = t.citePage(citation.page ?? 1);
  if (!url)
    return (
      <span className="cite" title={citation.title}>
        {label}
      </span>
    );
  return (
    <a
      className="cite"
      href={`${url}#page=${citation.page}`}
      title={citation.title}
      target="_blank"
      rel="noreferrer"
    >
      {label}
    </a>
  );
}
