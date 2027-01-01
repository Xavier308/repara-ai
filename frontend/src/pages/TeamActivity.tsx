import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { Failed, Loading } from '@/components/Status';
import TeamTabs from '@/components/TeamTabs';
import { type Texts, useLanguage } from '@/i18n';
import { type Activity, api, type Role } from '@/services/api';

/** Qué hizo cada quien en el equipo. Solo lo ve el admin. */
export default function TeamActivity() {
  const { t, language } = useLanguage();
  const id = Number(useParams().orgId);
  const [person, setPerson] = useState('');
  const [changes, setChanges] = useState(false);
  const org = useQuery({ queryKey: ['org', id], queryFn: () => api.org(id) });
  const list = useInfiniteQuery({
    queryKey: ['activity', id, person, changes],
    queryFn: ({ pageParam }) =>
      api.activity(id, { userId: Number(person) || undefined, changes }, pageParam),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (page) => (page.more ? page.items.at(-1)?.id : undefined),
  });
  if (org.isPending) return <Loading />;
  if (org.isError) return <Failed error={org.error} retry={org.refetch} />;

  const items = list.data?.pages.flatMap((page) => page.items) ?? [];
  const day = new Intl.DateTimeFormat(language, { dateStyle: 'full' });
  const time = new Intl.DateTimeFormat(language, { timeStyle: 'short' });
  const days = new Map<string, Activity[]>();
  for (const item of items) {
    const title = day.format(new Date(item.created_at));
    days.set(title, [...(days.get(title) ?? []), item]);
  }

  return (
    <div className="page teams">
      <div className="page-head">
        <div>
          <h1>{org.data.name}</h1>
          <p className="muted">{t.yourRole(t[org.data.role])}</p>
        </div>
      </div>
      <TeamTabs id={id} role={org.data.role} />
      <div className="filters">
        <select aria-label={t.person} value={person} onChange={(e) => setPerson(e.target.value)}>
          <option value="">{t.everyone}</option>
          {org.data.members.map((member) => (
            <option key={member.user_id} value={member.user_id}>
              {member.name ?? member.email ?? t.guest}
            </option>
          ))}
        </select>
        <label>
          <input
            type="checkbox"
            checked={changes}
            onChange={(e) => setChanges(e.target.checked)}
          />
          {t.onlyChanges}
        </label>
      </div>
      {list.isPending && <Loading />}
      {list.isError && <Failed error={list.error} retry={list.refetch} />}
      {list.data && items.length === 0 && <p className="notice">{t.noActivity}</p>}
      {[...days].map(([title, entries]) => (
        <section key={title}>
          <h2 className="day">{title}</h2>
          <ol className="activity">
            {entries.map((item) => (
              <li key={item.id}>
                <time dateTime={item.created_at}>{time.format(new Date(item.created_at))}</time>
                <span>
                  <strong>{item.actor || t.guest}</strong> {describe(t, item)}
                  {item.machine_name && (
                    <>
                      {' '}
                      {item.machine_id ? (
                        <Link to={`/maquinas/${item.machine_id}`}>{item.machine_name}</Link>
                      ) : (
                        <em>{item.machine_name}</em>
                      )}
                    </>
                  )}
                </span>
              </li>
            ))}
          </ol>
        </section>
      ))}
      {list.hasNextPage && (
        <div className="actions">
          <button
            type="button"
            className="button quiet"
            disabled={list.isFetchingNextPage}
            onClick={() => list.fetchNextPage()}
          >
            {t.seeMore}
          </button>
        </div>
      )}
    </div>
  );
}

function describe(t: Texts, { action, subject, value }: Activity): string {
  const did = t.did as Record<string, (subject: string, value: string) => string>;
  const role = value && value in t.roleCan ? t[value as Role].toLowerCase() : value;
  return did[action]?.(subject ?? t.guest, role ?? '') ?? action;
}
