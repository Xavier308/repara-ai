import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Check, X } from 'lucide-react';
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
import { Failed, Loading } from '@/components/Status';
import { errorText, type Texts, useLanguage } from '@/i18n';
import { ApiError, api, type Machine, type Quiz, type QuizItem } from '@/services/api';

/** Repaso con preguntas del manual. Es privado: nadie más ve cómo va. */
export default function QuizPage() {
  const { t, language } = useLanguage();
  const id = Number(useParams().id);
  const client = useQueryClient();
  const queryKey = ['quiz', id, language];
  const machine = useQuery({ queryKey: ['machine', id], queryFn: () => api.machine(id) });
  const quiz = useQuery({
    queryKey,
    queryFn: () => api.quiz(id, language),
    staleTime: Infinity, // la ronda no cambia a mitad
    gcTime: 0,
  });
  const [round, setRound] = useState(0);
  const write = useMutation({
    mutationFn: () => api.writeQuiz(id, language),
    onSuccess: (saved) => {
      client.setQueryData<Quiz>(queryKey, saved);
      setRound((n) => n + 1);
    },
  });
  const again = async () => {
    await quiz.refetch();
    setRound((n) => n + 1);
  };
  if (machine.isError) return <Failed error={machine.error} retry={machine.refetch} />;
  if (quiz.isError) return <Failed error={quiz.error} retry={quiz.refetch} />;
  if (machine.isPending || quiz.isPending) return <Loading />;

  const more = (
    <>
      <button
        type="button"
        className="button primary"
        disabled={write.isPending}
        onClick={() => write.mutate()}
      >
        {write.isPending ? t.writingQuiz : t.writeQuiz}
      </button>
      <p className="hint">{t.writeQuizHint}</p>
      {write.isError && (
        <p className="error" role="alert">
          {quizError(t, write.error)}
        </p>
      )}
    </>
  );
  const { items, has_manual, next_at } = quiz.data;
  return (
    <div className="page quiz">
      <Link to={`/maquinas/${id}`} className="team-link">
        <ArrowLeft aria-hidden /> {machine.data.name}
      </Link>
      <h1>{t.review}</h1>
      {items.length > 0 ? (
        <Round
          key={`${language}-${round}`}
          machine={machine.data}
          items={items}
          onAgain={again}
          more={more}
        />
      ) : !has_manual ? (
        <p className="notice">{t.needsManual}</p>
      ) : (
        <div className="empty">
          <h2>{next_at ? t.quizUpToDate : t.quizEmpty}</h2>
          <p>
            {next_at
              ? t.quizNext(new Date(next_at).toLocaleDateString(language, { dateStyle: 'long' }))
              : t.quizEmptyText}
          </p>
          {more}
        </div>
      )}
    </div>
  );
}

function quizError(t: Texts, error: unknown): string {
  const status = error instanceof ApiError ? error.status : -1;
  if (status === 409) return t.needsManual;
  if (status === 429) return t.assistantLimit;
  return status >= 500 ? t.quizFailed : errorText(t, error);
}

function Round({
  machine,
  items,
  onAgain,
  more,
}: {
  machine: Machine;
  items: QuizItem[];
  onAgain: () => Promise<void>;
  more: ReactNode;
}) {
  const { t } = useLanguage();
  // Las que se fallan se ponen otra vez al final de la ronda.
  const [queue, setQueue] = useState(items);
  const [place, setPlace] = useState(0);
  const [chosen, setChosen] = useState<number | null>(null);
  const [missed, setMissed] = useState<ReadonlySet<number>>(new Set());
  const heading = useRef<HTMLHeadingElement>(null);
  const item = queue[place];

  const answer = useMutation({
    mutationFn: (choice: number) => api.answerQuiz(machine.id, item.id, choice),
    onSuccess: (result) => {
      if (result.right) return;
      setMissed((old) => new Set(old).add(item.id));
      setQueue((old) => [...old, item]);
    },
    onError: () => setChosen(null),
  });
  const go = () => {
    answer.reset();
    setChosen(null);
    setPlace(place + 1);
  };
  const hide = useMutation({
    mutationFn: () => api.hideQuiz(machine.id, item.id),
    onSuccess: () => {
      // Tampoco vuelve en esta ronda.
      setQueue((old) => old.filter((q, index) => index <= place || q.id !== item.id));
      setMissed((old) => new Set([...old].filter((id) => id !== item.id)));
      go();
    },
  });
  useEffect(() => {
    if (place > 0) heading.current?.focus();
  }, [place]);

  if (!item) {
    const total = new Set(queue.map((q) => q.id)).size;
    return (
      <div className="quiz-end">
        <h2 ref={heading} tabIndex={-1}>
          {t.quizDone}
        </h2>
        <p>{t.quizScore(total - missed.size, total)}</p>
        <p className="muted">{t.quizSpacing}</p>
        <div className="actions">
          <button type="button" className="button dark" onClick={() => void onAgain()}>
            {t.quizContinue}
          </button>
        </div>
        {more}
      </div>
    );
  }
  const result = answer.data;
  const url = machine.files.find((file) => file.id === result?.file_id)?.url;
  return (
    <section>
      <p className="muted">{t.questionOf(place + 1, queue.length)}</p>
      <progress value={place} max={queue.length} aria-hidden />
      <h2 ref={heading} tabIndex={-1}>
        {item.question}
      </h2>
      <ul className="options">
        {item.options.map((option, index) => {
          const state = !result
            ? index === chosen
              ? 'chosen'
              : ''
            : index === result.correct
              ? 'right'
              : index === chosen
                ? 'wrong'
                : 'other';
          return (
            <li key={index}>
              <button
                type="button"
                className={`option ${state}`}
                disabled={chosen !== null}
                onClick={() => {
                  setChosen(index);
                  answer.mutate(index);
                }}
              >
                <span>{option}</span>
                {state === 'right' && <Check aria-label={t.rightAnswer} />}
                {state === 'wrong' && <X aria-label={t.yourAnswer} />}
              </button>
            </li>
          );
        })}
      </ul>
      {answer.isError && (
        <p className="error" role="alert">
          {errorText(t, answer.error)}
        </p>
      )}
      {result && (
        <div className="quiz-result" role="status">
          <p>
            <strong>{result.right ? t.quizRight : t.quizWrong}</strong> {result.explanation}
          </p>
          <blockquote>“{result.quote}”</blockquote>
          <p>
            {url ? (
              <a href={`${url}#page=${result.page}`} className="cite" target="_blank" rel="noreferrer">
                {t.citePage(result.page)}
              </a>
            ) : (
              <span className="cite">{t.citePage(result.page)}</span>
            )}
          </p>
          <div className="actions">
            <button type="button" className="button primary" autoFocus onClick={go}>
              {t.next}
            </button>
            <button
              type="button"
              className="link"
              disabled={hide.isPending}
              onClick={() => hide.mutate()}
            >
              {t.badQuestion}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
