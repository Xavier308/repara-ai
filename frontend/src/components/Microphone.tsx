import { Mic, Send, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTexts } from '@/i18n';
import { ApiError, api } from '@/services/api';
import { type Recording, record, unlockSpeech } from '@/voice';

const BARS = 48; // unos 4 segundos de voz

/** Se toca, se habla y se envía con el botón, o solo al callar. La gráfica muestra que oye. */
export default function Microphone({
  machineId,
  label,
  disabled,
  onStart,
  onText,
}: {
  machineId?: number;
  label: string;
  disabled: boolean;
  onStart?: () => void;
  onText: (text: string) => void;
}) {
  const t = useTexts();
  const [state, setState] = useState<'idle' | 'opening' | 'recording' | 'sending'>('idle');
  const [levels, setLevels] = useState<number[]>([]);
  const [problem, setProblem] = useState('');
  const current = useRef<Recording | null>(null);
  const cancelled = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      current.current?.cancel(); // al salir de la página se apaga el micrófono
    };
  }, []);

  const start = async () => {
    onStart?.();
    unlockSpeech();
    setProblem('');
    setLevels([]);
    setState('opening');
    try {
      const recording = await record((level) =>
        setLevels((old) => [...old, level].slice(-BARS)),
      );
      cancelled.current = false;
      current.current = recording;
      if (!mounted.current) recording.cancel();
      setState('recording');
      const audio = await recording.result;
      if (!mounted.current) return;
      if (cancelled.current) return;
      if (!audio) {
        setProblem(t.notHeard);
        return;
      }
      setState('sending');
      const { text } = await api.transcribe(machineId, audio);
      if (!mounted.current) return;
      if (text) onText(text);
      else setProblem(t.notHeard);
    } catch (error) {
      if (error instanceof ApiError)
        setProblem(error.status === 429 ? t.assistantLimit : t.voiceFailed);
      else setProblem(t.noMicrophone);
    } finally {
      current.current = null;
      setState('idle');
    }
  };

  if (state === 'idle')
    return (
      <>
        <button
          type="button"
          className="microphone"
          aria-label={label}
          disabled={disabled}
          onClick={() => void start()}
        >
          <Mic aria-hidden />
        </button>
        {problem && (
          <p className="error voice-status" role="status">
            {problem}
          </p>
        )}
      </>
    );
  const recording = state === 'recording';
  return (
    <div className="recorder">
      <p role="status">
        {recording ? t.listening : state === 'opening' ? t.openingMicrophone : t.understanding}
      </p>
      <div className={recording ? 'wave' : 'wave still'} aria-hidden>
        {Array.from({ length: BARS }, (_, n) => (
          <i key={n} style={{ height: `${8 + 92 * (levels[levels.length - BARS + n] ?? 0)}%` }} />
        ))}
      </div>
      {recording && (
        <>
          <div className="actions">
            <button
              type="button"
              className="button primary"
              onClick={() => current.current?.stop()}
            >
              <Send aria-hidden /> {t.sendRecording}
            </button>
            <button
              type="button"
              className="button quiet"
              onClick={() => {
                cancelled.current = true;
                current.current?.cancel();
              }}
            >
              <X aria-hidden /> {t.cancel}
            </button>
          </div>
          <p className="hint">{t.sendsItself}</p>
        </>
      )}
    </div>
  );
}
