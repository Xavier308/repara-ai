import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Upload as UploadIcon } from 'lucide-react';
import { useRef, useState } from 'react';
import { errorText, type Texts, useLanguage, useTexts } from '@/i18n';
import { ApiError, api } from '@/services/api';

export type Parent =
  | { machine_id: number }
  | { issue_id: number; on_machine_id: number }
  | { repair_id: number };

const MB = 1024 * 1024;
const KINDS = {
  photo: { types: ['image/jpeg', 'image/png', 'image/webp'], max: 5 * MB },
  manual: { types: ['application/pdf'], max: 20 * MB },
};

function uploadError(t: Texts, error: unknown): string {
  if (!(error instanceof ApiError)) return t.uploadFailed;
  if (error.status === 503) return t.noStorage;
  if (error.status === 413) return t.quota;
  if (error.status === 422) return t.badFileType;
  if (error.status === 409) return errorText(t, error);
  return t.uploadFailed;
}

const MAX_SIDE = 2000;

/** Las fotos de teléfono pesan demasiado: se reducen antes de subirlas. */
export async function shrink(file: File): Promise<File> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    if (scale === 1 && file.size <= MB) return file;
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    const context = canvas.getContext('2d')!;
    context.fillStyle = '#fff'; // JPEG no tiene transparencia
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>((done) =>
      canvas.toBlob(done, 'image/jpeg', 0.85),
    );
    if (!blob || blob.size >= file.size) return file;
    const name = file.name.replace(/\.[^.]*$/, '') + '.jpg';
    return new File([blob], name, { type: 'image/jpeg' });
  } catch {
    return file; // si el navegador no puede leerla, decide la API
  }
}

/** Botón que sube uno o varios archivos, uno tras otro. */
export default function Upload({ parent, kind }: { parent: Parent; kind: keyof typeof KINDS }) {
  const t = useTexts();
  const { language } = useLanguage();
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [problems, setProblems] = useState<string[]>([]);
  const { types, max } = KINDS[kind];

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const failed: string[] = [];
      for (const [done, file] of files.entries()) {
        setProgress({ done, total: files.length });
        // Un archivo con problemas no impide que se suban los demás.
        if (!types.includes(file.type)) {
          failed.push(`${file.name}: ${t.badFileType}`);
          continue;
        }
        const ready = kind === 'photo' ? await shrink(file) : file;
        if (ready.size > max) failed.push(`${file.name}: ${t.fileTooBig}`);
        else {
          try {
            await api.upload(parent, ready, language);
          } catch (error) {
            failed.push(`${file.name}: ${uploadError(t, error)}`);
          }
        }
      }
      setProblems(failed);
      await client.invalidateQueries();
    },
  });

  const label = kind === 'photo' ? t.addPhotos : t.addManual;
  return (
    <>
      <input
        ref={input}
        type="file"
        hidden
        multiple
        aria-label={label}
        accept={types.join(',')}
        onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          e.target.value = ''; // permite elegir otra vez el mismo archivo
          setProblems([]);
          if (files.length > 0) upload.mutate(files);
        }}
      />
      <button
        type="button"
        className="button quiet small"
        disabled={upload.isPending}
        onClick={() => input.current?.click()}
      >
        <UploadIcon aria-hidden />
        {upload.isPending ? t.uploading(progress.done + 1, progress.total) : label}
      </button>
      {problems.length > 0 && (
        <ul className="error" role="alert">
          {problems.map((problem, index) => (
            <li key={index}>{problem}</li>
          ))}
        </ul>
      )}
    </>
  );
}
