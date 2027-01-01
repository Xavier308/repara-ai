import { useTexts } from '@/i18n';
import type { Source } from '@/services/api';

const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
};

/** De qué páginas de internet salió algo que montó la IA. */
export default function Sources({ sources }: { sources: Source[] }) {
  const t = useTexts();
  if (sources.length === 0) return null;
  return (
    <p className="sources hint">
      {t.fromInternet}{' '}
      {sources.map(({ title, url }) => (
        <a key={url} href={url} target="_blank" rel="noopener noreferrer" title={title || undefined}>
          {host(url)}
        </a>
      ))}
    </p>
  );
}
