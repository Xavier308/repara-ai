import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { type FormEvent, Fragment, type ReactNode, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router';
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

/** Contesta preguntas sobre la máquina con su manual y sus fallas, y cita de dónde lo sacó. */
export default function Assistant({ machine }: { machine: Machine }) {
  const t = useTexts();
  const client = useQueryClient();
  const queryKey = ['chat', machine.id];
  const chat = useQuery({ queryKey, queryFn: () => api.chat(machine.id) });
  const [text, setText] = useState('');
  const [step, setStep] = useState<ChatStep | null>(null);
  const end = useRef<HTMLLIElement>(null);

  const ask = useMutation({
    mutationFn: (question: string) => api.ask(machine.id, question, setStep),
    onMutate: () => {
      setStep(null);
      setText('');
    },
    onSuccess: ({ remaining, messages }) =>
      client.setQueryData<Chat>(
        queryKey,
        (old) => old && { ...old, remaining, messages: [...old.messages, ...messages] },
      ),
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
  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const question = text.trim();
    if (question && !ask.isPending) ask.mutate(question);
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
                onClick={() => ask.mutate(example)}
              >
                {example}
              </button>
            </li>
          ))}
        </ul>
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

type Block = { kind: 'text' | 'numbers' | 'dashes'; lines: string[]; start: number };

/** Lo justo de Markdown que se le pide al modelo: párrafos y listas. */
function blocks(content: string): Block[] {
  const result: Block[] = [];
  for (const raw of content.split('\n')) {
    const line = raw.trim().replace(/^#+\s*/, '');
    if (!line) continue;
    const number = /^(\d+)[.)]\s+(.*)$/.exec(line);
    const dash = /^[-*•]\s+(.*)$/.exec(line);
    const kind = number ? 'numbers' : dash ? 'dashes' : 'text';
    const body = number?.[2] ?? dash?.[1] ?? line;
    const last = result.at(-1);
    if (last && kind !== 'text' && last.kind === kind) last.lines.push(body);
    else result.push({ kind, lines: [body], start: Number(number?.[1] ?? 1) });
  }
  return result;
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
