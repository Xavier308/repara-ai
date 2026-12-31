import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Mic, Plus, Send, Volume2, X } from 'lucide-react';
import { type FormEvent, Fragment, type ReactNode, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { blocks } from '@/answer';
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
import { canRecord, type Recording, record, unlockSpeech } from '@/voice';

/** Contesta preguntas sobre la máquina con su manual y sus fallas, y cita de dónde lo sacó. */
export default function Assistant({ machine }: { machine: Machine }) {
  const t = useTexts();
  const client = useQueryClient();
  const queryKey = ['chat', machine.id];
  const chat = useQuery({ queryKey, queryFn: () => api.chat(machine.id) });
  const [text, setText] = useState('');
  const [step, setStep] = useState<ChatStep | null>(null);
  const end = useRef<HTMLLIElement>(null);
  const [reading, setReading] = useState<number | null>(null); // mensaje que se lee en voz alta
  const byVoice = useRef(false);

  const ask = useMutation({
    mutationFn: (question: string) => api.ask(machine.id, question, setStep),
    onMutate: () => {
      setReading(null);
      setStep(null);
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
  }, [count, ask.isPending]);

  if (!chat.data?.available) return null; // sin clave de OpenRouter no hay asistente
  const { messages, remaining } = chat.data;
  const spoken = messages.find((message) => message.id === reading);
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
              <li className="working">{describe(t, step)}</li>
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
              machine={machine}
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

const BARS = 48; // unos 4 segundos de voz

/** Se toca, se habla y se envía con el botón, o solo al callar. La gráfica muestra que oye. */
function Microphone({
  machine,
  disabled,
  onStart,
  onText,
}: {
  machine: Machine;
  disabled: boolean;
  onStart: () => void;
  onText: (text: string) => void;
}) {
  const t = useTexts();
  const [state, setState] = useState<'idle' | 'opening' | 'recording' | 'sending'>('idle');
  const [levels, setLevels] = useState<number[]>([]);
  const [problem, setProblem] = useState('');
  const current = useRef<Recording | null>(null);
  const cancelled = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      current.current?.cancel(); // al salir de la página se apaga el micrófono
    };
  }, []);

  const start = async () => {
    onStart();
    unlockSpeech();
    setProblem('');
    setLevels([]);
    setState('opening');
    try {
      const recording = await record((level) =>
        setLevels((old) => [...old, level].slice(-BARS)),
      );
      cancelled.current = false;
      current.current = recording;
      if (!mounted.current) recording.cancel();
      setState('recording');
      const audio = await recording.result;
      if (!mounted.current) return;
      if (cancelled.current) return;
      if (!audio) {
        setProblem(t.notHeard);
        return;
      }
      setState('sending');
      const { text } = await api.transcribe(machine.id, audio);
      if (!mounted.current) return;
      if (text) onText(text);
      else setProblem(t.notHeard);
    } catch (error) {
      if (error instanceof ApiError)
        setProblem(error.status === 429 ? t.assistantLimit : t.voiceFailed);
      else setProblem(t.noMicrophone);
    } finally {
      current.current = null;
      setState('idle');
    }
  };

  if (state === 'idle')
    return (
      <>
        <button
          type="button"
          className="microphone"
          aria-label={t.speakQuestion}
          disabled={disabled}
          onClick={() => void start()}
        >
          <Mic aria-hidden />
        </button>
        {problem && (
          <p className="error voice-status" role="status">
            {problem}
          </p>
        )}
      </>
    );
  const recording = state === 'recording';
  return (
    <div className="recorder">
      <p role="status">
        {recording ? t.listening : state === 'opening' ? t.openingMicrophone : t.understanding}
      </p>
      <div className={recording ? 'wave' : 'wave still'} aria-hidden>
        {Array.from({ length: BARS }, (_, n) => (
          <i key={n} style={{ height: `${8 + 92 * (levels[levels.length - BARS + n] ?? 0)}%` }} />
        ))}
      </div>
      {recording && (
        <>
          <div className="actions">
            <button
              type="button"
              className="button primary"
              onClick={() => current.current?.stop()}
            >
              <Send aria-hidden /> {t.sendRecording}
            </button>
            <button
              type="button"
              className="button quiet"
              onClick={() => {
                cancelled.current = true;
                current.current?.cancel();
              }}
            >
              <X aria-hidden /> {t.cancel}
            </button>
          </div>
          <p className="hint">{t.sendsItself}</p>
        </>
      )}
    </div>
  );
}

function failure(t: Texts, error: unknown): string {
  const status = error instanceof ApiError ? error.status : -1;
  if (status === 429) return t.assistantLimit;
  return status >= 500 ? t.assistantFailed : errorText(t, error);
}

function describe(t: Texts, step: ChatStep | null): string {
  if (step?.step === 'search') return t.stepSearch(step.query);
  if (step?.step === 'read') return t.stepRead(step.first, step.last);
  if (step?.step === 'draft') return t.stepDraft;
  return step ? t.stepIssues : t.stepThinking;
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
