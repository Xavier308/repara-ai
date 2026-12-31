import { useQuery } from '@tanstack/react-query';
import { RotateCcw, Square } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTexts } from '@/i18n';
import { ApiError, api, type ChatMessage } from '@/services/api';
import { play, unlockSpeech } from '@/voice';

/** Lee el resumen de una respuesta. El detalle se queda en el texto. */
export default function Reader({
  machineId,
  message,
  onClose,
}: {
  machineId: number;
  message: ChatMessage;
  onClose: () => void;
}) {
  const t = useTexts();
  const [turn, setTurn] = useState(0); // cambia al repetir
  const [state, setState] = useState<'playing' | 'done' | 'failed'>('playing');
  // Se guarda: repetir no vuelve a gastar.
  const audio = useQuery({
    queryKey: ['speech', message.id],
    queryFn: () => api.speech(machineId, message.id),
    staleTime: Infinity,
    retry: false,
  });

  useEffect(() => {
    if (!audio.data) return;
    setState('playing');
    return play(audio.data, (ok) => setState(ok ? 'done' : 'failed'));
  }, [audio.data, turn]);

  const limit = audio.error instanceof ApiError && audio.error.status === 429;
  const status = () => {
    if (audio.isFetching) return t.preparingVoice;
    if (audio.isError) return limit ? t.speechLimit : t.speechFailed;
    if (state === 'failed') return t.speechBlocked;
    return state === 'playing' ? t.readingAloud : t.detailAbove;
  };
  return (
    <div className="reader">
      <p role="status">{status()}</p>
      {message.spoken && <p className="reader-text">{message.spoken}</p>}
      <div className="actions">
        {!limit && !audio.isFetching && (
          <button
            type="button"
            className="button"
            onClick={() => {
              if (audio.data) return setTurn(turn + 1);
              unlockSpeech();
              void audio.refetch();
            }}
          >
            <RotateCcw aria-hidden /> {audio.isError ? t.retry : t.repeat}
          </button>
        )}
        <button type="button" className="button quiet" onClick={onClose}>
          <Square aria-hidden /> {audio.data && state === 'playing' ? t.stopReading : t.close}
        </button>
      </div>
    </div>
  );
}
