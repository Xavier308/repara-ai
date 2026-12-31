import { useQuery } from '@tanstack/react-query';
import { FileText, Trash2 } from 'lucide-react';
import { useState } from 'react';
import DeleteFile from '@/components/DeleteFile';
import { Failed, Loading } from '@/components/Status';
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

const busy = (r: Reading) => r.status === 'processing' || r.index_status === 'processing';

const LONG_PAGES = 300;
const EVERY = 4000;
const MAX_CHECKS = 300; // unos 20 minutos: una pestaña olvidada no mantiene despierta la app

/** Solo pregunta mientras el manual se está leyendo, que es cuando la app ya está despierta. */
function Progress({ file, initial }: { file: FileInfo; initial: Reading }) {
  const t = useTexts();
  const { data } = useQuery({
    queryKey: ['reading', file.id],
    queryFn: () => api.reading(file.id),
    initialData: initial,
    enabled: busy(initial),
    refetchInterval: ({ state }) =>
      state.data && busy(state.data) && state.dataUpdateCount < MAX_CHECKS ? EVERY : false,
  });
  // Al recargar la máquina, `initial` puede ser más nuevo que lo último que se preguntó.
  const reading = busy(initial) ? data : initial;
  return (
    <>
      <p className={reading.status === 'failed' ? 'reading failed' : 'reading'} role="status">
        {describe(t, reading, file.shared)}
      </p>
      {busy(reading) && (reading.notify || (reading.page_count ?? 0) >= LONG_PAGES) && (
        <p className="reading">{reading.notify ? t.willEmail : t.keepsGoing}</p>
      )}
      {reading.index_status === 'ready' && <Contents file={file} />}
    </>
  );
}

/** Índice del manual. Se pide al abrirlo: el de un manual grande tiene cientos de secciones. */
function Contents({ file }: { file: FileInfo }) {
  const t = useTexts();
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ['sections', file.id],
    queryFn: () => api.sections(file.id),
    enabled: open,
    staleTime: Infinity,
  });
  return (
    <details className="contents" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        {t.contents}
        {query.data && query.data.length > 0 && (
          <span className="pages">{t.sectionCount(query.data.length)}</span>
        )}
      </summary>
      {open && query.isPending && <Loading />}
      {query.isError && <Failed error={query.error} retry={query.refetch} />}
      {query.data?.length === 0 && <p className="muted">{t.noSections}</p>}
      {query.data && query.data.length > 0 && (
        <ol>
          {query.data.map((section, index) => (
            <li key={index} className={`level-${section.level}`}>
              <a href={`${file.url}#page=${section.page_start}`} target="_blank" rel="noreferrer">
                {section.title}
              </a>
              <span className="pages">{t.pageRange(section.page_start, section.page_end)}</span>
              {section.summary && <p>{section.summary}</p>}
            </li>
          ))}
        </ol>
      )}
    </details>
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
  if (reading.index_status === 'processing' && total)
    return t.indexing(reading.indexed_pages, total);
  const pages = total && read < total ? t.pagesPartly(read, total) : t.pagesRead(read);
  return reading.index_status === 'failed' ? `${pages}. ${t.indexFailed}` : pages;
}
