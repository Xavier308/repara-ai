import { useMutation, useQueryClient } from '@tanstack/react-query';
import { FileText, Trash2, Upload } from 'lucide-react';
import { useRef, useState } from 'react';
import Dialog from '@/components/Dialog';
import { errorText, type Texts, useTexts } from '@/i18n';
import { ApiError, api, type FileInfo } from '@/services/api';

const IMAGES = ['image/jpeg', 'image/png', 'image/webp'];
const MB = 1024 * 1024;

function uploadError(t: Texts, error: unknown): string {
  if (!(error instanceof ApiError)) return t.uploadFailed;
  if (error.status === 503) return t.noStorage;
  if (error.status === 413) return t.quota;
  if (error.status === 422) return t.badFileType;
  if (error.status === 409) return errorText(t, error);
  return t.uploadFailed;
}

interface Props {
  files: FileInfo[];
  parent?: { machine_id: number } | { issue_id: number };
}

/** Lista de archivos. Sin `parent` es de solo lectura. */
export default function Files({ files, parent }: Props) {
  const t = useTexts();
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [rejected, setRejected] = useState('');
  const [deleting, setDeleting] = useState<number | null>(null);
  const refresh = () => client.invalidateQueries();

  const upload = useMutation({
    mutationFn: (file: File) => api.upload(parent!, file),
    onSettled: refresh,
  });
  const remove = useMutation({
    mutationFn: api.deleteFile,
    onSuccess: async () => {
      setDeleting(null);
      await refresh();
    },
  });

  const pdfs = parent && 'machine_id' in parent;
  const choose = (file: File | undefined) => {
    if (!file) return;
    const isPdf = file.type === 'application/pdf';
    setRejected('');
    upload.reset();
    if (!(IMAGES.includes(file.type) || (pdfs && isPdf))) setRejected(t.badFileType);
    else if (file.size > (isPdf ? 20 : 5) * MB) setRejected(t.fileTooBig);
    else upload.mutate(file);
  };

  const error = rejected || (upload.isError && uploadError(t, upload.error));
  return (
    <div className="files">
      {files.length > 0 && (
        <ul>
          {files.map((file) => (
            <li key={file.id}>
              <a href={file.url ?? undefined} target="_blank" rel="noreferrer">
                {file.mime === 'application/pdf' ? (
                  <FileText aria-hidden />
                ) : (
                  <img src={file.url ?? undefined} alt="" loading="lazy" />
                )}
                <span>{file.filename}</span>
              </a>
              {parent && !file.shared && (
                <button
                  type="button"
                  className="icon"
                  aria-label={`${t.delete}: ${file.filename}`}
                  onClick={() => setDeleting(file.id)}
                >
                  <Trash2 aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {parent && (
        <>
          <input
            ref={input}
            type="file"
            hidden
            accept={[...IMAGES, ...(pdfs ? ['application/pdf'] : [])].join(',')}
            onChange={(e) => {
              choose(e.target.files?.[0]);
              e.target.value = ''; // permite elegir otra vez el mismo archivo
            }}
          />
          <button
            type="button"
            className="button quiet small"
            disabled={upload.isPending}
            onClick={() => input.current?.click()}
          >
            <Upload aria-hidden />
            {upload.isPending ? t.uploading : pdfs ? t.addFile : t.addPhoto}
          </button>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </>
      )}
      {deleting !== null && (
        <Dialog
          title={t.deleteFileTitle}
          confirm={t.delete}
          busy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(deleting)}
          onCancel={() => {
            setDeleting(null);
            remove.reset();
          }}
        />
      )}
    </div>
  );
}
