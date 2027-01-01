import { ChevronLeft, ChevronRight, Trash2, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import DeleteFile from '@/components/DeleteFile';
import PhotoCredit from '@/components/PhotoCredit';
import { useTexts } from '@/i18n';
import type { FileInfo } from '@/services/api';

/** Miniaturas que se abren en grande. */
export default function Photos({ photos }: { photos: FileInfo[] }) {
  const t = useTexts();
  const [open, setOpen] = useState<number | null>(null);
  if (photos.length === 0) return null;
  return (
    <>
      <ul className="photos">
        {photos.map((photo, index) => (
          <li key={photo.id}>
            <button
              type="button"
              aria-label={t.openPhoto(index + 1, photos.length)}
              onClick={() => setOpen(index)}
            >
              <img src={photo.url ?? undefined} alt="" loading="lazy" />
            </button>
          </li>
        ))}
      </ul>
      {open !== null && <Viewer photos={photos} start={open} onClose={() => setOpen(null)} />}
    </>
  );
}

export function Viewer({
  photos,
  start,
  onClose,
}: {
  photos: FileInfo[];
  start: number;
  onClose: () => void;
}) {
  const t = useTexts();
  const ref = useRef<HTMLDialogElement>(null);
  const [current, setCurrent] = useState(start);
  const [deleting, setDeleting] = useState(false);
  const total = photos.length;
  const index = Math.min(current, total - 1); // al borrar la última se pasa a la anterior
  const photo = photos[index];
  const move = (by: number) => setCurrent((index + by + total) % total);

  useEffect(() => {
    ref.current?.showModal();
  }, []);
  useEffect(() => {
    if (total === 0) onClose();
  }, [total, onClose]);
  if (!photo) return null;

  return (
    <dialog
      ref={ref}
      className="viewer"
      aria-label={t.photos}
      onClose={onClose}
      onKeyDown={(e) => {
        if (deleting || total < 2) return;
        if (e.key === 'ArrowLeft') move(-1);
        if (e.key === 'ArrowRight') move(1);
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="viewer-bar">
        <span aria-live="polite">{t.photoOf(index + 1, total)}</span>
        {!photo.shared && (
          <button type="button" className="bar-button" onClick={() => setDeleting(true)}>
            <Trash2 aria-hidden /> {t.delete}
          </button>
        )}
        <button type="button" className="bar-button" onClick={onClose}>
          <X aria-hidden /> {t.close}
        </button>
      </div>
      <img src={photo.url ?? undefined} alt={photo.shared ? '' : photo.filename} />
      <PhotoCredit photo={photo} />
      {total > 1 && (
        <div className="viewer-nav">
          <button type="button" aria-label={t.previousPhoto} onClick={() => move(-1)}>
            <ChevronLeft aria-hidden />
          </button>
          <button type="button" aria-label={t.nextPhoto} onClick={() => move(1)}>
            <ChevronRight aria-hidden />
          </button>
        </div>
      )}
      {deleting && <DeleteFile id={photo.id} onClose={() => setDeleting(false)} />}
    </dialog>
  );
}
