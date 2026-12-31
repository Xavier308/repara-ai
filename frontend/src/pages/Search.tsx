import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronRight, Search as SearchIcon } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { Failed, Loading } from '@/components/Status';
import { useTexts } from '@/i18n';
import { api } from '@/services/api';

/** Busca una falla en las máquinas del usuario y en los ejemplos. */
export default function Search() {
  const t = useTexts();
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const [typed, setTyped] = useState(q);

  useEffect(() => setTyped(q), [q]);
  useEffect(() => {
    const next = typed.trim();
    if (next === q) return;
    const timer = setTimeout(() => setParams(next ? { q: next } : {}, { replace: true }), 400);
    return () => clearTimeout(timer);
  }, [typed, q, setParams]);

  const results = useQuery({
    queryKey: ['search', q],
    queryFn: () => api.search(q),
    enabled: q !== '',
    placeholderData: keepPreviousData,
  });
  const hits = q ? results.data?.items : undefined;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t.findIssue}</h1>
          <p className="muted">{t.findIssueIntro}</p>
        </div>
      </div>
      <div className="search">
        <SearchIcon aria-hidden />
        <input
          type="search"
          aria-label={t.findIssue}
          placeholder={t.findIssuePlaceholder}
          maxLength={200}
          autoFocus
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
      </div>

      {!q && (
        <div className="tries">
          <p>{t.tryThese}</p>
          <ul>
            {t.searchExamples.map((example) => (
              <li key={example}>
                <button type="button" className="button quiet small" onClick={() => setTyped(example)}>
                  {example}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {q && results.isPending && <Loading />}
      {q && results.isError && <Failed error={results.error} retry={results.refetch} />}
      {hits && (
        <p className="muted" role="status">
          {hits.length > 0 ? t.resultCount(hits.length) : t.noIssueFound(q)}
        </p>
      )}
      {hits && hits.length > 0 && (
        <ol className="hits" aria-busy={results.isPlaceholderData}>
          {hits.map((hit) => (
            <li key={`${hit.machine_id}-${hit.issue_id}`}>
              <Link to={`/maquinas/${hit.machine_id}?falla=${hit.issue_id}`}>
                <span className="hit-machine">
                  {hit.machine_name}
                  {hit.is_template && <span className="hit-tag">{t.example}</span>}
                </span>
                <strong>{hit.title}</strong>
                {hit.description && <span className="hit-text">{hit.description}</span>}
                <ChevronRight aria-hidden />
              </Link>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
