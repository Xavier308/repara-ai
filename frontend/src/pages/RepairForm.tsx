import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useState } from 'react';
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router';
import Field from '@/components/Field';
import Microphone from '@/components/Microphone';
import { Failed, Loading } from '@/components/Status';
import { errorText, useTexts } from '@/i18n';
import { api, type Machine, type Repair, type RepairInput } from '@/services/api';
import { useSession } from '@/session';
import { canRecord } from '@/voice';

export default function RepairForm() {
  const params = useParams();
  const id = Number(params.id);
  const repairId = params.repairId === undefined ? undefined : Number(params.repairId);
  const { user } = useSession();
  const machine = useQuery({ queryKey: ['machine', id], queryFn: () => api.machine(id) });
  const repair = useQuery({
    queryKey: ['repair', repairId],
    queryFn: () => api.repair(repairId!),
    enabled: repairId !== undefined,
  });
  if (machine.isError) return <Failed error={machine.error} retry={machine.refetch} />;
  if (repair.isError) return <Failed error={repair.error} retry={repair.refetch} />;
  if (machine.isPending || !user || (repairId !== undefined && repair.isPending))
    return <Loading />;
  if (!machine.data.can_edit || (repair.data && !repair.data.can_edit))
    return <Navigate to={`/maquinas/${id}`} replace />;
  return <Form machine={machine.data} repair={repair.data} name={user.name ?? ''} />;
}

/** Fecha en la hora del usuario, como la pide `datetime-local`. */
function local(date: Date): string {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function Form({
  machine,
  repair,
  name: savedName,
}: {
  machine: Machine;
  repair?: Repair;
  name: string;
}) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const asked = useSearchParams()[0].get('falla') ?? '';
  const [name, setName] = useState(savedName);
  const [kind, setKind] = useState<Repair['kind']>(repair?.kind ?? 'repair');
  const [issue, setIssue] = useState(repair ? String(repair.issue_id ?? '') : asked);
  const [summary, setSummary] = useState(repair?.summary ?? '');
  const [resolved, setResolved] = useState(repair?.resolved ?? true);
  const [minutes, setMinutes] = useState(String(repair?.minutes ?? ''));
  const [initial] = useState(() => local(repair ? new Date(repair.done_at) : new Date()));
  const [when, setWhen] = useState(initial);

  const save = useMutation({
    mutationFn: async () => {
      if (name.trim() !== savedName) client.setQueryData(['me'], await api.rename(name));
      const data: RepairInput = {
        kind,
        issue_id: Number(issue) || null,
        summary,
        resolved,
        minutes: Number(minutes) || null,
        // Sin tocar, la hora exacta la pone el servidor (o se queda la que tenía).
        done_at: when === initial ? null : new Date(when).toISOString(),
      };
      return repair ? api.editRepair(repair.id, data) : api.addRepair(machine.id, data);
    },
    onSuccess: (saved) => {
      navigate(`/maquinas/${machine.id}?reparacion=${saved.id}`, { replace: true });
      return client.invalidateQueries();
    },
  });
  // Una falla del ejemplo cambia de id al personalizarla.
  const issues = machine.issues;
  const gone = issue && !issues.some((i) => String(i.id) === issue);

  return (
    <form
      className="page form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div>
        <h1>{repair ? t.correctRepair : t.logRepair}</h1>
        <p className="muted">{machine.name}</p>
      </div>
      <fieldset className="choice">
        <legend>{t.whatWasIt}</legend>
        {(['repair', 'maintenance'] as const).map((value) => (
          <label key={value}>
            <input
              type="radio"
              name="kind"
              checked={kind === value}
              onChange={() => setKind(value)}
            />
            {t[value]}
          </label>
        ))}
      </fieldset>
      {(issues.length > 0 || gone) && (
        <Field label={t.whichIssue} optional>
          {(ids) => (
            <select {...ids} value={issue} onChange={(e) => setIssue(e.target.value)}>
              <option value="">{t.noneOfThese}</option>
              {gone && repair?.issue_title && <option value={issue}>{repair.issue_title}</option>}
              {issues.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.title}
                </option>
              ))}
            </select>
          )}
        </Field>
      )}
      <Field label={t.whatDidYouDo} hint={canRecord() ? t.dictateHint : undefined}>
        {(ids) => (
          <div className="dictate">
            <textarea
              {...ids}
              rows={4}
              required
              maxLength={5000}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
            />
            {canRecord() && (
              <Microphone
                machineId={machine.id}
                label={t.dictate}
                disabled={save.isPending}
                onText={(text) => setSummary((old) => [old.trim(), text].filter(Boolean).join(' '))}
              />
            )}
          </div>
        )}
      </Field>
      <fieldset className="choice">
        <legend>{t.isItSolved}</legend>
        <label>
          <input
            type="radio"
            name="resolved"
            checked={resolved}
            onChange={() => setResolved(true)}
          />
          {t.yesSolved}
        </label>
        <label>
          <input
            type="radio"
            name="resolved"
            checked={!resolved}
            onChange={() => setResolved(false)}
          />
          {t.notYet}
        </label>
      </fieldset>
      <div className="columns">
        <Field label={t.when}>
          {(ids) => (
            <input
              {...ids}
              type="datetime-local"
              required
              max={local(new Date())}
              value={when}
              onChange={(e) => setWhen(e.target.value)}
            />
          )}
        </Field>
        <Field label={t.howLong} optional>
          {(ids) => (
            <input
              {...ids}
              type="number"
              inputMode="numeric"
              min={1}
              max={100000}
              value={minutes}
              onChange={(e) => setMinutes(e.target.value)}
            />
          )}
        </Field>
      </div>
      <Field label={t.signature} hint={t.signatureHint}>
        {(ids) => (
          <input
            {...ids}
            required
            pattern=".*\S.*"
            autoComplete="name"
            maxLength={80}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        )}
      </Field>
      {save.isError && (
        <p className="error" role="alert">
          {errorText(t, save.error)}
        </p>
      )}
      <div className="actions form-end">
        <button type="submit" className="button primary" disabled={save.isPending}>
          {save.isPending ? t.saving : repair ? t.save : t.sign}
        </button>
        <button
          type="button"
          className="button quiet"
          onClick={() => navigate(`/maquinas/${machine.id}`, { replace: true })}
        >
          {t.cancel}
        </button>
      </div>
      {!repair && <p className="hint">{t.photosAfter}</p>}
    </form>
  );
}
