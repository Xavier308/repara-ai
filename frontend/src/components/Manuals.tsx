import { useQuery } from '@tanstack/react-query';
import { FileText, Trash2 } from 'lucide-react';
import { useState } from 'react';
import DeleteFile from '@/components/DeleteFile';
import { type Texts, useTexts } from '@/i18n';
import { api, type FileInfo, type Reading } from '@/services/api';

export default function Manuals({ files }: { files: FileInfo[] }) {
  const t = useTexts();
  const [deleting, setDeleting] = useState<number | null>(null);
  return (
    <>
      <ul className="manuals">
        {files.map((file) => (
          <li key={file.id}>
            <div>
              <a href={file.url ?? undefined} target="_blank" rel="noreferrer">
                <FileText aria-hidden />
                <span>{file.filename}</span>
              </a>
              {!file.shared && (
                <button
                  type="button"
                  className="icon"
                  aria-label={`${t.delete}: ${file.filename}`}
                  onClick={() => setDeleting(file.id)}
                >
                  <Trash2 aria-hidden />
                </button>
              )}
            </div>
            {file.reading && <Progress file={file} initial={file.reading} />}
          </li>
        ))}
      </ul>
      {deleting !== null && <DeleteFile id={deleting} onClose={() => setDeleting(null)} />}
    </>
  );
}

const EVERY = 4000;
const MAX_CHECKS = 300; // unos 20 minutos: una pestaña olvidada no mantiene despierta la app

/** Solo pregunta mientras el manual se está leyendo, que es cuando la app ya está despierta. */
function Progress({ file, initial }: { file: FileInfo; initial: Reading }) {
  const t = useTexts();
  const { data } = useQuery({
    queryKey: ['reading', file.id],
    queryFn: () => api.reading(file.id),
    initialData: initial,
    enabled: initial.status === 'processing',
    refetchInterval: ({ state }) =>
      state.data?.status === 'processing' && state.dataUpdateCount < MAX_CHECKS ? EVERY : false,
  });
  // Al recargar la máquina, `initial` puede ser más nuevo que lo último que se preguntó.
  const reading = initial.status === 'processing' ? data : initial;
  return (
    <p className={reading.status === 'failed' ? 'reading failed' : 'reading'} role="status">
      {describe(t, reading, file.shared)}
    </p>
  );
}

function describe(t: Texts, reading: Reading, shared: boolean): string {
  const { status, page_count: total, pages_read: read, error } = reading;
  if (status === 'failed') {
    if (error === 'password') return t.readPassword;
    if (error === 'damaged') return t.readDamaged;
    if (error === 'too_long') return t.readTooLong;
    return shared ? t.readFailedShared : t.readFailed;
  }
  if (status === 'processing') return total ? t.readingPages(read, total) : t.readingManual;
  return total && read < total ? t.pagesPartly(read, total) : t.pagesRead(read);
}
