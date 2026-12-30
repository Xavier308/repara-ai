import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Plus, Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import Nameplate from '@/components/Nameplate';
import { Failed, Loading } from '@/components/Status';
import { useTexts } from '@/i18n';
import { api, type Tab } from '@/services/api';

export default function Machines({ tab }: { tab: Tab }) {
  const t = useTexts();
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const page = Math.max(1, Math.trunc(Number(params.get('p'))) || 1);
  const [typed, setTyped] = useState(q);

  useEffect(() => setTyped(q), [q]);
  useEffect(() => {
    if (typed.trim() === q) return;
    const timer = setTimeout(() => {
      setParams(typed.trim() ? { q: typed.trim() } : {}, { replace: true });
    }, 300);
    return () => clearTimeout(timer);
  }, [typed, q, setParams]);

  const list = useQuery({
    queryKey: ['machines', tab, q, page],
    queryFn: () => api.machines(tab, q, page),
    placeholderData: keepPreviousData,
  });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  const goTo = (p: number) => {
    setParams({ ...(q && { q }), ...(p > 1 && { p: String(p) }) });
    window.scrollTo(0, 0);
  };
  const mine = tab === 'mine';

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{mine ? t.mine : t.examples}</h1>
          {!mine && <p className="muted">{t.examplesIntro}</p>}
        </div>
        {mine && (
          <Link to="/maquinas/nueva" className="button primary">
            <Plus aria-hidden /> {t.addMachine}
          </Link>
        )}
      </div>

      {(q || typed || (list.data?.total ?? 0) > 0) && (
        <div className="search">
          <Search aria-hidden />
          <input
            type="search"
            aria-label={t.search}
            placeholder={t.search}
            maxLength={100}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
        </div>
      )}

      {list.isPending && <Loading />}
      {list.isError && <Failed error={list.error} retry={list.refetch} />}
      {list.data &&
        (list.data.items.length > 0 ? (
          <ul className="plates">
            {list.data.items.map((machine) => (
              <li key={machine.id}>
                <Link to={`/maquinas/${machine.id}`}>
                  <Nameplate machine={machine} photo={machine.thumbnail_url}>
                    <p className="plate-foot">{t.issueCount(machine.issue_count)}</p>
                  </Nameplate>
                </Link>
              </li>
            ))}
          </ul>
        ) : q ? (
          <div className="empty">
            <p>{t.noResults(q)}</p>
            <button type="button" className="button quiet" onClick={() => setTyped('')}>
              {t.clearSearch}
            </button>
          </div>
        ) : page > 1 ? (
          <div className="empty">
            <button type="button" className="button quiet" onClick={() => goTo(1)}>
              {t.back}
            </button>
          </div>
        ) : (
          <div className="empty">
            <h2>{mine ? t.emptyMine : t.emptyExamples}</h2>
            <p>{mine ? t.emptyMineText : t.emptyExamplesText}</p>
            <Link to={mine ? '/ejemplos' : '/maquinas'} className="button dark">
              {mine ? t.seeExamples : t.mine}
            </Link>
          </div>
        ))}

      {pages > 1 && (
        <nav className="pager" aria-label={t.pageOf(page, pages)}>
          <button
            type="button"
            className="button quiet"
            disabled={page <= 1}
            onClick={() => goTo(page - 1)}
          >
            {t.previous}
          </button>
          <span>{t.pageOf(page, pages)}</span>
          <button
            type="button"
            className="button quiet"
            disabled={page >= pages}
            onClick={() => goTo(page + 1)}
          >
            {t.next}
          </button>
        </nav>
      )}
    </div>
  );
}
