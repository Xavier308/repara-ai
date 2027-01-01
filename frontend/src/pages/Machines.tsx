import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Plus, QrCode, Search, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import DeleteMachine from '@/components/DeleteMachine';
import Nameplate from '@/components/Nameplate';
import { Failed, Loading } from '@/components/Status';
import TeamTabs from '@/components/TeamTabs';
import { useTexts } from '@/i18n';
import { api, type MachineItem, type Tab } from '@/services/api';

export default function Machines({ tab }: { tab: Tab }) {
  const t = useTexts();
  const orgId = Number(useParams().orgId) || undefined;
  const teams = useQuery({ queryKey: ['orgs'], queryFn: api.orgs, enabled: orgId !== undefined });
  const team = teams.data?.orgs.find((org) => org.id === orgId);
  const [params, setParams] = useSearchParams();
  const [deleting, setDeleting] = useState<MachineItem | null>(null);
  const forTeam = tab === 'templates' && Number(params.get('equipo')); // se elige uno para él
  const keep: Record<string, string> = forTeam ? { equipo: String(forTeam) } : {};
  const q = params.get('q') ?? '';
  const page = Math.max(1, Math.trunc(Number(params.get('p'))) || 1);
  const [typed, setTyped] = useState(q);

  useEffect(() => setTyped(q), [q]);
  useEffect(() => {
    if (typed.trim() === q) return;
    const timer = setTimeout(() => {
      setParams({ ...keep, ...(typed.trim() && { q: typed.trim() }) }, { replace: true });
    }, 300);
    return () => clearTimeout(timer);
  }, [typed, q, setParams]);

  const list = useQuery({
    queryKey: ['machines', tab, orgId, q, page],
    queryFn: () => api.machines(tab, q, page, orgId),
    placeholderData: keepPreviousData,
  });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  const goTo = (p: number) => {
    setParams({ ...keep, ...(q && { q }), ...(p > 1 && { p: String(p) }) });
    window.scrollTo(0, 0);
  };
  const mine = tab === 'mine';
  const canAdd = mine || (team !== undefined && team.role !== 'learner');
  const empty =
    tab === 'team'
      ? { title: t.emptyTeam, text: canAdd ? t.emptyTeamText : t.emptyTeamLearner }
      : mine
        ? { title: t.emptyMine, text: t.emptyMineText }
        : { title: t.noExamples, text: '' };

  const actions = (
    <div className="actions">
      {tab !== 'templates' && (list.data?.total ?? 0) > 0 && (
        <Link
          to={`/etiquetas${orgId ? `?equipo=${orgId}` : ''}`}
          className="button quiet"
        >
          <QrCode aria-hidden /> {t.qrLabels}
        </Link>
      )}
      {canAdd && (
        <Link
          to={`/maquinas/nueva${orgId ? `?equipo=${orgId}` : ''}`}
          className="button primary"
        >
          <Plus aria-hidden /> {t.addMachine}
        </Link>
      )}
    </div>
  );

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{tab === 'team' ? (team?.name ?? t.team) : mine ? t.mine : t.examples}</h1>
          {tab === 'templates' && <p className="muted">{t.examplesIntro}</p>}
          {team && <p className="muted">{t.yourRole(t[team.role])}</p>}
        </div>
        {tab === 'mine' && actions}
      </div>

      {orgId && <TeamTabs id={orgId} role={team?.role} />}
      {tab === 'team' && actions}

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
                <Link to={`/maquinas/${machine.id}${forTeam ? `?equipo=${forTeam}` : ''}`}>
                  <Nameplate machine={machine} photo={machine.thumbnail_url}>
                    {machine.used_in.length > 0 && (
                      <ul className="tags">
                        {machine.used_in.map((used) => (
                          <li key={used.machine_id}>{t.inUse(used.org_name ?? t.mine)}</li>
                        ))}
                      </ul>
                    )}
                    <p className="plate-foot">{t.issueCount(machine.issue_count)}</p>
                  </Nameplate>
                </Link>
                {machine.can_delete && (
                  <button
                    type="button"
                    className="icon plate-delete"
                    aria-label={`${t.delete}: ${machine.name}`}
                    title={t.delete}
                    onClick={() => setDeleting(machine)}
                  >
                    <Trash2 aria-hidden />
                  </button>
                )}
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
            <h2>{empty.title}</h2>
            <p>{empty.text}</p>
            {(canAdd || tab === 'templates') && (
              <Link to={canAdd ? `/ejemplos${orgId ? `?equipo=${orgId}` : ''}` : '/maquinas'} className="button dark">
                {canAdd ? t.seeExamples : t.mine}
              </Link>
            )}
          </div>
        ))}

      {deleting && <DeleteMachine machine={deleting} onClose={() => setDeleting(null)} />}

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
