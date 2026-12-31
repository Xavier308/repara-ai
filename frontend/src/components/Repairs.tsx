import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CircleAlert, CircleCheck, ClipboardPen, Pencil, Trash2 } from 'lucide-react';
import { type FormEvent, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import Dialog from '@/components/Dialog';
import Photos from '@/components/Photos';
import { Failed, Loading } from '@/components/Status';
import Upload from '@/components/Upload';
import { errorText, useLanguage, useTexts } from '@/i18n';
import { api, type Machine, type Repair } from '@/services/api';
import { useSession } from '@/session';

function useMoment() {
  const { language } = useLanguage();
  const format = new Intl.DateTimeFormat(language, { dateStyle: 'medium', timeStyle: 'short' });
  return (value: string) => format.format(new Date(value));
}

/** Historial de reparaciones, la más reciente primero. */
export default function Repairs({ machine }: { machine: Machine }) {
  const t = useTexts();
  const [page, setPage] = useState(1);
  const wanted = Number(useSearchParams()[0].get('reparacion')); // de una cita o recién guardada
  const list = useQuery({
    queryKey: ['repairs', machine.id, page],
    queryFn: () => api.repairs(machine.id, page),
  });
  const items = list.data?.items ?? [];
  // La que se busca puede estar en otra página.
  const missing = wanted > 0 && list.isSuccess && !items.some((repair) => repair.id === wanted);
  const single = useQuery({
    queryKey: ['repair', wanted],
    queryFn: () => api.repair(wanted),
    enabled: missing,
    retry: false,
  });
  const extra = missing && single.data?.machine_id === machine.id ? [single.data] : [];
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;

  return (
    <section className="repairs">
      <div className="page-head">
        <h2>{t.repairs}</h2>
        {machine.can_edit && (
          <Link to={`/maquinas/${machine.id}/reparaciones/nueva`} className="button primary">
            <ClipboardPen aria-hidden /> {t.logRepair}
          </Link>
        )}
      </div>
      {list.isPending && <Loading />}
      {list.isError && <Failed error={list.error} retry={list.refetch} />}
      {list.data?.total === 0 && <p className="muted">{t.noRepairs}</p>}
      <ol>
        {[...extra, ...items].map((repair) => (
          <Entry
            key={repair.id}
            repair={repair}
            canSign={machine.can_edit}
            wanted={repair.id === wanted}
          />
        ))}
      </ol>
      {pages > 1 && (
        <nav className="pager" aria-label={t.repairs}>
          <button
            type="button"
            className="button quiet small"
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
          >
            {t.previous}
          </button>
          <span>{t.pageOf(page, pages)}</span>
          <button
            type="button"
            className="button quiet small"
            disabled={page >= pages}
            onClick={() => setPage(page + 1)}
          >
            {t.next}
          </button>
        </nav>
      )}
    </section>
  );
}

function Entry({
  repair,
  canSign,
  wanted,
}: {
  repair: Repair;
  canSign: boolean;
  wanted: boolean;
}) {
  const t = useTexts();
  const moment = useMoment();
  const client = useQueryClient();
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (wanted) row.current?.scrollIntoView({ block: 'center' });
  }, [wanted]);
  const [deleting, setDeleting] = useState(false);
  const [noting, setNoting] = useState(false);
  const remove = useMutation({
    mutationFn: () => api.deleteRepair(repair.id),
    onSuccess: () => client.invalidateQueries(),
  });
  const limit = new Date(Date.parse(repair.created_at) + 24 * 3600 * 1000).toISOString();

  return (
    <li ref={row} className={wanted ? 'repair wanted' : 'repair'}>
      <p className="repair-when">
        <time dateTime={repair.done_at}>{moment(repair.done_at)}</time>
        <span className={repair.resolved ? 'state' : 'state open'}>
          {repair.resolved ? <CircleCheck aria-hidden /> : <CircleAlert aria-hidden />}
          {repair.kind === 'maintenance'
            ? repair.resolved
              ? t.maintenanceDone
              : t.maintenancePending
            : repair.resolved
              ? t.resolved
              : t.notResolved}
        </span>
      </p>
      {repair.issue_title && <h3>{repair.issue_title}</h3>}
      <p className="repair-text">{repair.summary}</p>
      <Photos photos={repair.files} />
      <p className="signature">
        {t.signedBy} <strong>{repair.signed_name}</strong>
        {repair.signed_email && <span className="muted"> {repair.signed_email}</span>}
        {repair.minutes && <span className="muted">, {t.minutes(repair.minutes)}</span>}
        {repair.edited_at && (
          <span className="muted">
            , {t.corrected} {moment(repair.edited_at)}
          </span>
        )}
      </p>
      {repair.notes.length > 0 && (
        <ul className="notes">
          {repair.notes.map((note) => (
            <li key={note.id}>
              <p>{note.text}</p>
              <p className="hint" title={note.signed_email ?? undefined}>
                {note.signed_name}, {moment(note.created_at)}
              </p>
            </li>
          ))}
        </ul>
      )}
      {noting ? (
        <NoteForm repair={repair} onClose={() => setNoting(false)} />
      ) : (
        (repair.can_edit || canSign) && (
          <div className="actions">
            {repair.can_edit && (
              <>
                <Upload parent={{ repair_id: repair.id }} kind="photo" />
                <Link
                  to={`/maquinas/${repair.machine_id}/reparaciones/${repair.id}/editar`}
                  className="button quiet small"
                >
                  <Pencil aria-hidden /> {t.correct}
                </Link>
              </>
            )}
            <button type="button" className="button quiet small" onClick={() => setNoting(true)}>
              {t.addNote}
            </button>
            {repair.can_edit && (
              <button
                type="button"
                className="icon"
                aria-label={t.delete}
                title={t.delete}
                onClick={() => setDeleting(true)}
              >
                <Trash2 aria-hidden />
              </button>
            )}
          </div>
        )
      )}
      {repair.can_edit && <p className="hint">{t.correctUntil(moment(limit))}</p>}
      {deleting && (
        <Dialog
          title={t.deleteRepairTitle}
          confirm={t.delete}
          busy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate()}
          onCancel={() => setDeleting(false)}
        >
          {t.deleteRepairText}
        </Dialog>
      )}
    </li>
  );
}

function NoteForm({ repair, onClose }: { repair: Repair; onClose: () => void }) {
  const t = useTexts();
  const client = useQueryClient();
  const { user } = useSession();
  const [text, setText] = useState('');
  const [name, setName] = useState(user?.name ?? '');
  const save = useMutation({
    mutationFn: async () => {
      if (name.trim() !== user?.name) client.setQueryData(['me'], await api.rename(name));
      return api.addNote(repair.id, text);
    },
    onSuccess: async () => {
      await client.invalidateQueries();
      onClose();
    },
  });
  return (
    <form
      className="note-form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <textarea
        aria-label={t.note}
        placeholder={t.noteHint}
        rows={2}
        required
        autoFocus
        maxLength={5000}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {!user?.name && (
        <input
          aria-label={t.yourName}
          placeholder={t.yourName}
          required
          maxLength={80}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      )}
      {save.isError && (
        <p className="error" role="alert">
          {errorText(t, save.error)}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="button dark small" disabled={save.isPending}>
          {t.saveNote}
        </button>
        <button type="button" className="button quiet small" onClick={onClose}>
          {t.cancel}
        </button>
      </div>
    </form>
  );
}
