import { FileText, Trash2 } from 'lucide-react';
import { useState } from 'react';
import DeleteFile from '@/components/DeleteFile';
import { useTexts } from '@/i18n';
import type { FileInfo } from '@/services/api';

export default function Manuals({ files }: { files: FileInfo[] }) {
  const t = useTexts();
  const [deleting, setDeleting] = useState<number | null>(null);
  return (
    <>
      <ul className="manuals">
        {files.map((file) => (
          <li key={file.id}>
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
          </li>
        ))}
      </ul>
      {deleting !== null && <DeleteFile id={deleting} onClose={() => setDeleting(null)} />}
    </>
  );
}
