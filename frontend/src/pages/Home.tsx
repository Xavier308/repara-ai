import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronRight, CircleAlert, CircleCheck, Clock, GraduationCap } from 'lucide-react';
import { Link, useSearchParams } from 'react-router';
import { Failed, Loading } from '@/components/Status';
import WeekChart from '@/components/WeekChart';
import { errorText, type Texts, useLanguage } from '@/i18n';
import { api, type Dashboard } from '@/services/api';
import { useSession } from '@/session';

/** Panel: lo pendiente primero, y después cómo van las máquinas. */
export default function Home() {
  const { t } = useLanguage();
  const { user } = useSession();
  const [params, setParams] = useSearchParams();
  const scope = params.get('de') ?? ''; // '', 'mias' o el id de un equipo
  const teams = useQuery({ queryKey: ['orgs'], queryFn: api.orgs });
  const query = useQuery({
    queryKey: ['dashboard', scope],
    queryFn: () => api.dashboard(scope),
    placeholderData: keepPreviousData,
  });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;

  const data = query.data;
  const orgs = teams.data?.orgs ?? [];
  const hasDemo = orgs.some((org) => org.is_demo);
  const showsDemo = hasDemo && scope !== 'mias' && !orgs.some((o) => !o.is_demo && String(o.id) === scope);
  const nothing = data.machines === 0 && scope === '';
  return (
    <div className="page home">
      <div className="page-head">
        <h1>{user?.name ? t.helloName(user.name) : t.home}</h1>
        {orgs.length > 0 && (
          <select
            aria-label={t.showing}
            value={scope}
            onChange={(e) => setParams(e.target.value ? { de: e.target.value } : {})}
          >
            <option value="">{t.everything}</option>
            <option value="mias">{t.mine}</option>
            {orgs.map((org) => (
              <option key={org.id} value={org.id}>
                {org.name}
              </option>
            ))}
          </select>
        )}
      </div>
      {user?.is_guest && !nothing && (
        <p className="hint">
          {t.guestNotice} <Link to="/cuenta">{t.keepAccount}</Link>
        </p>
      )}
      {nothing ? (
        <Start />
      ) : (
        <>
          {showsDemo && <p className="demo-note">{t.demoNote}</p>}
          <Attention data={data} />
          <Figures data={data} />
          <section>
            <h2>{t.perWeek}</h2>
            {data.weeks.some((w) => w.repairs + w.maintenance > 0) ? (
              <WeekChart weeks={data.weeks} />
            ) : (
              <p className="muted">{t.nothingLogged}</p>
            )}
          </section>
          <div className="home-columns">
            <section>
              <h2>{t.recurring}</h2>
              <p className="hint">{t.last12Weeks}</p>
              {data.recurring.length === 0 && <p className="muted">{t.noRecurring}</p>}
              <Ranking
                rows={data.recurring.map((r) => ({
                  key: `${r.machine_id}-${r.title}`,
                  to: `/maquinas/${r.machine_id}`,
                  title: r.title,
                  detail: r.machine_name,
                  value: r.times,
                  label: t.times(r.times),
                }))}
              />
            </section>
            <section>
              <h2>{t.slowest}</h2>
              <p className="hint">{t.last12Weeks}</p>
              {data.slowest.length === 0 && <p className="muted">{t.noMinutes}</p>}
              <Ranking
                rows={data.slowest.map((s) => ({
                  key: String(s.machine_id),
                  to: `/maquinas/${s.machine_id}`,
                  title: s.machine_name,
                  detail: t.entryCount(s.entries),
                  value: s.minutes,
                  label: t.minutes(s.minutes),
                }))}
              />
            </section>
          </div>
          <Latest data={data} />
        </>
      )}
      {!nothing && !hasDemo && data.entries === 0 && data.recent.length === 0 && (
        <section className="panel">
          <h2>{t.demoTitle}</h2>
          <p>{t.demoText}</p>
          <DemoButton />
        </section>
      )}
    </div>
  );
}

function DemoButton({ primary = false }: { primary?: boolean }) {
  const { t, language } = useLanguage();
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: () => api.createDemo(language),
    onSuccess: () => client.invalidateQueries(),
  });
  return (
    <>
      <div className="actions">
        <button
          type="button"
          className={primary ? 'button primary' : 'button dark'}
          disabled={create.isPending}
          onClick={() => create.mutate()}
        >
          {create.isPending ? t.creatingDemo : t.seeDemo}
        </button>
      </div>
      {create.isError && (
        <p className="error" role="alert">
          {errorText(t, create.error)}
        </p>
      )}
    </>
  );
}

/** Quien acaba de llegar no tiene nada que resumir. */
function Start() {
  const { t } = useLanguage();
  return (
    <div className="home-start">
      <section className="panel">
        <h2>{t.demoTitle}</h2>
        <p>{t.demoText}</p>
        <DemoButton primary />
      </section>
      <section className="panel">
        <h2>{t.startExample}</h2>
        <p>{t.startExampleText}</p>
        <div className="actions">
          <Link to="/ejemplos" className="button dark">
            {t.seeExamples}
          </Link>
        </div>
      </section>
      <section className="panel">
        <h2>{t.startOwn}</h2>
        <p>{t.startOwnText}</p>
        <div className="actions">
          <Link to="/maquinas/nueva" className="button quiet">
            {t.addMachine}
          </Link>
        </div>
      </section>
    </div>
  );
}

function daysAgo(t: Texts, date: string): string {
  const days = Math.floor((Date.now() - Date.parse(date)) / 86_400_000);
  return t.openSince(days);
}

function Attention({ data }: { data: Dashboard }) {
  const { t } = useLanguage();
  const hidden = data.open_total - data.open.length;
  if (data.open.length + data.training.length === 0)
    return (
      <p className="all-clear">
        <CircleCheck aria-hidden /> {t.allClear}
      </p>
    );
  return (
    <section>
      <h2>{t.attention}</h2>
      <ul className="rows attention">
        {data.open.map((repair) => (
          <li key={repair.id}>
            <Link to={`/maquinas/${repair.machine_id}?reparacion=${repair.id}`}>
              <CircleAlert className="bad" aria-hidden />
              <span>
                <strong>{repair.title}</strong>
                <span className="muted">
                  {repair.machine_name}, {daysAgo(t, repair.done_at)}
                </span>
              </span>
              <ChevronRight aria-hidden />
            </Link>
          </li>
        ))}
        {data.training.map((due) => (
          <li key={`${due.machine_id}-${due.user_id}`}>
            <Link to={`/maquinas/${due.machine_id}/entrenamiento?persona=${due.user_id}`}>
              {due.expired ? (
                <GraduationCap className="bad" aria-hidden />
              ) : (
                <Clock aria-hidden />
              )}
              <span>
                <strong>
                  {due.is_me ? t.yourTraining : t.trainingOf(due.person || t.guest)}
                </strong>
                <span className="muted">
                  {due.machine_name},{' '}
                  {[
                    due.expired > 0 && t.expiredCount(due.expired),
                    due.soon > 0 && t.soonCount(due.soon),
                  ]
                    .filter(Boolean)
                    .join(', ')}
                </span>
              </span>
              <ChevronRight aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
      {hidden > 0 && <p className="hint">{t.moreOpen(hidden)}</p>}
    </section>
  );
}

function Figures({ data }: { data: Dashboard }) {
  const { t } = useLanguage();
  const change = data.entries - data.entries_before;
  return (
    <dl className="figures">
      <div>
        <dt>{t.machines}</dt>
        <dd>{data.machines}</dd>
      </div>
      <div>
        <dt>{t.openRepairs}</dt>
        <dd>{data.open_total}</dd>
      </div>
      <div>
        <dt>{t.logged30}</dt>
        <dd>{data.entries}</dd>
        <dd className="hint">
          {change === 0 ? t.sameAsBefore : t.versusBefore(Math.abs(change), change > 0)}
        </dd>
      </div>
      <div>
        <dt>{t.time30}</dt>
        <dd>{t.minutes(data.minutes)}</dd>
      </div>
    </dl>
  );
}

interface Rank {
  key: string;
  to: string;
  title: string;
  detail: string;
  value: number;
  label: string;
}

function Ranking({ rows }: { rows: Rank[] }) {
  const most = Math.max(...rows.map((row) => row.value));
  return (
    <ol className="ranking">
      {rows.map((row) => (
        <li key={row.key}>
          <Link to={row.to}>{row.title}</Link>
          <span className="value">{row.label}</span>
          <i style={{ width: `${(row.value / most) * 100}%` }} aria-hidden />
          <span className="hint">{row.detail}</span>
        </li>
      ))}
    </ol>
  );
}

function Latest({ data }: { data: Dashboard }) {
  const { t, language } = useLanguage();
  if (data.recent.length === 0) return null;
  const format = new Intl.DateTimeFormat(language, { dateStyle: 'medium' });
  return (
    <section>
      <h2>{t.latest}</h2>
      <ul className="rows">
        {data.recent.map((repair) => (
          <li key={repair.id}>
            <Link to={`/maquinas/${repair.machine_id}?reparacion=${repair.id}`}>
              {repair.resolved ? (
                <CircleCheck className="good" aria-label={t.resolved} />
              ) : (
                <CircleAlert className="bad" aria-label={t.notResolved} />
              )}
              <span>
                <strong>{repair.title}</strong>
                <span className="muted">
                  {repair.machine_name}, {repair.signed_name},{' '}
                  {format.format(new Date(repair.done_at))}
                </span>
              </span>
              <ChevronRight aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
