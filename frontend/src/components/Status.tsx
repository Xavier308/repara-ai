import { useEffect, useState } from 'react';
import { errorText, useTexts } from '@/i18n';

export function Loading() {
  const t = useTexts();
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p className="notice" role="status">
      {slow ? t.waking : t.loading}
    </p>
  );
}

export function Failed({ error, retry }: { error: unknown; retry: () => void }) {
  const t = useTexts();
  return (
    <div className="notice" role="alert">
      <p>{errorText(t, error)}</p>
      <button type="button" className="button quiet" onClick={retry}>
        {t.retry}
      </button>
    </div>
  );
}
