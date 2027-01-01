import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ImagePlus, LoaderCircle } from 'lucide-react';
import PhotoPicker, { usePhotoChoice } from '@/components/PhotoPicker';
import { errorText, useTexts } from '@/i18n';
import { ApiError, api } from '@/services/api';

/** Busca fotos en internet para una máquina ya guardada que no tiene ninguna. */
export default function FindPhoto({ machineId }: { machineId: number }) {
  const t = useTexts();
  const client = useQueryClient();
  const find = useMutation({ mutationFn: () => api.findPhotos(machineId) });
  const choice = usePhotoChoice(find.data ?? []);
  const save = useMutation({
    mutationFn: (token: string) => api.addPhoto(machineId, token),
    onSuccess: () => client.invalidateQueries(),
  });
  const error = find.error ?? save.error;
  if (!find.data)
    return (
      <>
        <button
          type="button"
          className="button dark small first"
          disabled={find.isPending}
          onClick={() => find.mutate()}
        >
          {find.isPending ? <LoaderCircle className="turning" aria-hidden /> : <ImagePlus aria-hidden />}{' '}
          {find.isPending ? t.findingPhotos : t.findPhoto}
        </button>
        {find.isPending && (
          <p className="hint first" role="status">
            {t.lookingAtPhotos}
          </p>
        )}
        {error && (
          <p className="error first" role="alert">
            {errorText(t, error)}
          </p>
        )}
      </>
    );
  return (
    <section className="panel find-photo first">
      <PhotoPicker choice={choice} />
      {save.isError && (
        <p className="error" role="alert">
          {save.error instanceof ApiError && save.error.status === 424
            ? t.photoNotCopied
            : errorText(t, save.error)}
        </p>
      )}
      <div className="actions">
        {choice.chosen && (
          <button
            type="button"
            className="button primary"
            disabled={save.isPending}
            onClick={() => save.mutate(choice.chosen!.token)}
          >
            {save.isPending ? t.saving : t.useThisPhoto}
          </button>
        )}
        <button type="button" className="button quiet" onClick={() => find.reset()}>
          {t.cancel}
        </button>
      </div>
    </section>
  );
}
