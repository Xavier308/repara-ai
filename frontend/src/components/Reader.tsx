import { ChevronRight, RotateCcw, Square } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { spokenParts } from '@/answer';
import { useLanguage, useTexts } from '@/i18n';
import { speak } from '@/voice';

/** Lee una respuesta en voz alta. Tras cada paso espera a que el usuario pida el siguiente. */
export default function Reader({ content, onClose }: { content: string; onClose: () => void }) {
  const t = useTexts();
  const { language } = useLanguage();
  const parts = useMemo(() => spokenParts(content), [content]);
  // `turn` cambia también al repetir, para volver a leer la misma parte.
  const [{ index, turn }, setPlace] = useState({ index: 0, turn: 0 });
  const [waiting, setWaiting] = useState(false);
  const part = parts[index];
  const steps = parts.filter((p) => p.step).length;
  const done = parts.slice(0, index + 1).filter((p) => p.step).length;

  useEffect(() => {
    if (!part) return onClose();
    setWaiting(false);
    return speak(part.text, content, language, () => {
      if (index === parts.length - 1 && !part.step) onClose();
      // Lo que va antes del primer paso sigue solo.
      else if (part.step) setWaiting(true);
      else setPlace({ index: index + 1, turn: 0 });
    });
  }, [index, turn]);

  if (!part) return null;
  const last = index === parts.length - 1;
  return (
    <div className="reader">
      <p role="status">
        {part.step ? (
          <>
            <strong>{t.stepOf(done, steps)}</strong> {waiting && !last && t.whenReady}
          </>
        ) : (
          t.readingAloud
        )}
      </p>
      {part.step && (
        <p className="reader-text">{part.text}</p>
      )}
      <div className="actions">
        {steps > 0 && !last && (
          <button
            type="button"
            className="button primary"
            onClick={() => setPlace({ index: index + 1, turn: 0 })}
          >
            {t.nextStep} <ChevronRight aria-hidden />
          </button>
        )}
        <button
          type="button"
          className="button quiet"
          onClick={() => setPlace({ index, turn: turn + 1 })}
        >
          <RotateCcw aria-hidden /> {t.repeat}
        </button>
        <button type="button" className="button quiet" onClick={onClose}>
          <Square aria-hidden /> {last && waiting ? t.close : t.stopReading}
        </button>
      </div>
    </div>
  );
}
