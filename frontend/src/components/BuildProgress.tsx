import { Check, Cog, LoaderCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTexts } from '@/i18n';
import type { ResearchStep } from '@/services/api';

type State = 'waiting' | 'doing' | 'done';

/** Lo que va haciendo la IA. Cada línea responde a algo que el servidor ya hizo o está haciendo. */
export default function BuildProgress({ query, steps }: { query: string; steps: ResearchStep[] }) {
  const t = useTexts();
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);

  const searched = new Map(
    steps.flatMap((s) => (s.step === 'searched' ? [[s.topic, s.pages] as const] : [])),
  );
  const writing = steps.find((s) => s.step === 'writing');
  const photos = steps.find((s) => s.step === 'photos');
  const rows: { text: string; result?: string; state: State }[] = [
    { text: t.stepRequest, result: `“${query}”`, state: steps.length ? 'done' : 'doing' },
    ...t.stepTopics.map((text, topic) => {
      const pages = searched.get(topic);
      return {
        text,
        result: pages === undefined ? undefined : t.pagesFound(pages),
        state: (pages === undefined ? 'doing' : 'done') as State,
      };
    }),
    {
      text: t.stepPhotos,
      result: photos && t.photosFound(photos.count),
      state: photos ? 'done' : writing ? 'doing' : 'waiting',
    },
    {
      text: writing ? t.stepWriting(writing.pages) : t.stepWritingSoon,
      state: writing ? 'doing' : 'waiting',
    },
  ];
  const done = rows.filter((row) => row.state === 'done').length;

  return (
    <div className="building">
      <div className="building-plate" aria-hidden>
        <div className="plate">
          <p className="plate-maker">
            <span className="bone" />
          </p>
          <div className="plate-photo">
            <span className="gears">
              <Cog />
              <Cog />
            </span>
          </div>
          <p className="plate-name">{query}</p>
          <div className="building-rows">
            {rows.slice(1).map((row) => (
              <span key={row.text} className={row.state === 'done' ? 'bone full' : 'bone'} />
            ))}
          </div>
        </div>
      </div>
      <div className="building-steps">
        <div className="building-head">
          <h2>{t.buildingTitle}</h2>
          <span className="muted" aria-hidden>
            {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
          </span>
        </div>
        <progress value={done} max={rows.length} aria-label={t.buildingTitle} />
        <ol aria-live="polite">
          {rows.map((row) => (
            <li key={row.text} className={row.state}>
              <span className="building-mark" aria-hidden>
                {row.state === 'done' ? <Check /> : row.state === 'doing' ? <LoaderCircle /> : null}
              </span>
              <span>
                {row.text}
                {row.result && <span className="muted"> {row.result}</span>}
              </span>
            </li>
          ))}
        </ol>
        {writing && writing.sites.length > 0 && (
          <ul className="tags" aria-label={t.readingFrom}>
            {writing.sites.map((site) => (
              <li key={site}>{site}</li>
            ))}
          </ul>
        )}
        <p className="hint">{writing ? t.longestPart : t.keepOpen}</p>
      </div>
    </div>
  );
}
