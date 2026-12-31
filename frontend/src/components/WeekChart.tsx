import { type CSSProperties, useState } from 'react';
import { useLanguage } from '@/i18n';
import type { Dashboard } from '@/services/api';

type Week = Dashboard['weeks'][number];

/** Tope del eje: 4, 8, 12, 20… para que las cuatro marcas sean enteras. */
const roof = (max: number) => Math.max(4, Math.ceil(max / 4) * 4);

/** Registros por semana: reparaciones abajo y mantenimientos encima. */
export default function WeekChart({ weeks }: { weeks: Week[] }) {
  const { t, language } = useLanguage();
  const [active, setActive] = useState<number | null>(null);
  const format = new Intl.DateTimeFormat(language, {
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC', // la fecha ya viene en la hora del usuario
  });
  const day = (week: Week) => format.format(new Date(week.start));
  const top = roof(Math.max(...weeks.map((w) => w.repairs + w.maintenance)));
  const summary = (w: Week) =>
    `${t.weekOf(day(w))}: ${t.repairCount(w.repairs)}, ${t.maintenanceCount(w.maintenance)}`;
  const shown = active === null ? null : weeks[active];

  return (
    <figure className="week-chart">
      <ul className="legend">
        <li>
          <i className="s-repair" /> {t.repairsShort}
        </li>
        <li>
          <i className="s-maintenance" /> {t.maintenance}
        </li>
      </ul>
      <div className="plot" onMouseLeave={() => setActive(null)}>
        {[4, 3, 2, 1, 0].map((n) => (
          <span key={n} className="grid-line" style={{ bottom: `${n * 25}%` }} aria-hidden>
            {(top / 4) * n}
          </span>
        ))}
        <ol>
          {weeks.map((week, index) => (
            <li key={week.start}>
              <button
                type="button"
                aria-label={summary(week)}
                className={active === index ? 'active' : undefined}
                onMouseEnter={() => setActive(index)}
                onFocus={() => setActive(index)}
                onBlur={() => setActive(null)}
                onClick={() => setActive(index)}
              >
                {week.maintenance > 0 && (
                  <i
                    className="s-maintenance"
                    style={{ height: `${(week.maintenance / top) * 100}%` }}
                  />
                )}
                {week.repairs > 0 && (
                  <i className="s-repair" style={{ height: `${(week.repairs / top) * 100}%` }} />
                )}
              </button>
            </li>
          ))}
        </ol>
        {shown && active !== null && (
          <div
            className={active < 3 ? 'tip left' : active > weeks.length - 4 ? 'tip right' : 'tip'}
            style={{ '--at': (active + 0.5) / weeks.length } as CSSProperties}
            aria-hidden
          >
            <strong>{t.weekOf(day(shown))}</strong>
            <span>
              <i className="s-repair" /> {t.repairCount(shown.repairs)}
            </span>
            <span>
              <i className="s-maintenance" /> {t.maintenanceCount(shown.maintenance)}
            </span>
          </div>
        )}
      </div>
      <div className="ticks" aria-hidden>
        {weeks.map((week, index) => (
          <span key={week.start}>{index % 4 === 0 ? day(week) : ''}</span>
        ))}
      </div>
      <details>
        <summary>{t.asTable}</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">{t.week}</th>
              <th scope="col">{t.repairsShort}</th>
              <th scope="col">{t.maintenance}</th>
            </tr>
          </thead>
          <tbody>
            {weeks.map((week) => (
              <tr key={week.start}>
                <th scope="row">{day(week)}</th>
                <td>{week.repairs}</td>
                <td>{week.maintenance}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
