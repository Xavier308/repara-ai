import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useState } from 'react';
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router';
import Field from '@/components/Field';
import { Failed, Loading } from '@/components/Status';
import { errorText, useTexts } from '@/i18n';
import { ApiError, api, type Machine, type MachineInput } from '@/services/api';

/** Antes del formulario, las formas más rápidas: partir de un ejemplo o pasar una propia. */
export function NewMachine() {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const orgId = Number(useSearchParams()[0].get('equipo')) || undefined;
  const [chosen, setChosen] = useState('');
  const mine = useQuery({
    queryKey: ['machines', 'mine', 'all'],
    queryFn: () => api.machines('mine', '', 1, undefined, 100),
    enabled: orgId !== undefined,
  });
  const move = useMutation({
    mutationFn: () => api.moveMachine(Number(chosen), orgId!),
    onSuccess: async (saved) => {
      await client.invalidateQueries();
      navigate(`/maquinas/${saved.id}`, { replace: true });
    },
  });
  const taken = move.error instanceof ApiError && move.error.status === 409;
  return (
    <>
      <div className="page form shortcuts">
        <h1>{t.newMachine}</h1>
        <section className="panel">
          <h2>{t.fromExample}</h2>
          <p>{t.fromExampleText}</p>
          <div className="actions">
            <Link to={`/ejemplos${orgId ? `?equipo=${orgId}` : ''}`} className="button dark">
              {t.seeExamples}
            </Link>
          </div>
        </section>
        {orgId && (mine.data?.items.length ?? 0) > 0 && (
          <form
            className="panel"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              move.mutate();
            }}
          >
            <h2>{t.fromMine}</h2>
            <Field label={t.machine} hint={t.moveHint}>
              {(ids) => (
                <select
                  {...ids}
                  required
                  value={chosen}
                  onChange={(e) => setChosen(e.target.value)}
                >
                  <option value="" />
                  {mine.data?.items.map((machine) => (
                    <option key={machine.id} value={machine.id}>
                      {machine.name} ({machine.model})
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {move.isError && (
              <p className="error" role="alert">
                {taken ? t.teamHasIt : errorText(t, move.error)}
              </p>
            )}
            <div className="actions">
              <button type="submit" className="button dark" disabled={move.isPending}>
                {t.shareIt}
              </button>
            </div>
          </form>
        )}
      </div>
      <MachineForm />
    </>
  );
}

export function EditMachine() {
  const id = Number(useParams().id);
  const query = useQuery({ queryKey: ['machine', id], queryFn: () => api.machine(id) });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  if (!query.data.can_edit) return <Navigate to={`/maquinas/${id}`} replace />;
  return <MachineForm key={id} machine={query.data} />;
}

function MachineForm({ machine }: { machine?: Machine }) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const orgId = Number(useSearchParams()[0].get('equipo')) || undefined;
  const [values, setValues] = useState({
    name: machine?.name ?? '',
    model: machine?.model ?? '',
    manufacturer: machine?.manufacturer ?? '',
    series: machine?.series ?? '',
    machine_type: machine?.machine_type ?? '',
    category: machine?.category ?? '',
    department: machine?.department ?? '',
    description: machine?.description ?? '',
  });

  const save = useMutation({
    mutationFn: () => {
      const data = Object.fromEntries(
        Object.entries(values).map(([name, value]) => [name, value.trim() || null]),
      ) as unknown as MachineInput;
      return machine ? api.updateMachine(machine.id, data) : api.createMachine(data, orgId);
    },
    onSuccess: async (saved) => {
      await client.invalidateQueries();
      navigate(`/maquinas/${saved.id}`, { replace: Boolean(machine) });
    },
  });

  const text = (name: Exclude<keyof typeof values, 'description'>, label: string) => {
    const required = name === 'name' || name === 'model';
    return (
      <Field label={label} optional={!required}>
        {(ids) => (
          <input
            {...ids}
            required={required}
            pattern={required ? '.*\\S.*' : undefined}
            maxLength={100}
            value={values[name]}
            onChange={(e) => setValues({ ...values, [name]: e.target.value })}
          />
        )}
      </Field>
    );
  };

  return (
    <form
      className="page form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {machine ? <h1>{t.editMachine}</h1> : <h2>{t.fromScratch}</h2>}
      <div className="columns">
        {text('name', t.name)}
        {text('model', t.model)}
        {text('manufacturer', t.manufacturer)}
        {text('series', t.series)}
        {text('machine_type', t.type)}
        {text('category', t.category)}
        {text('department', t.department)}
      </div>
      <Field label={t.description} optional>
        {(ids) => (
          <textarea
            {...ids}
            rows={4}
            maxLength={10_000}
            value={values.description}
            onChange={(e) => setValues({ ...values, description: e.target.value })}
          />
        )}
      </Field>
      {save.isError && (
        <p className="error" role="alert">
          {errorText(t, save.error)}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="button primary" disabled={save.isPending}>
          {save.isPending ? t.saving : machine ? t.save : t.addMachine}
        </button>
        <Link to={
            machine ? `/maquinas/${machine.id}` : orgId ? `/equipos/${orgId}` : '/maquinas'
          } className="button quiet">
          {t.cancel}
        </Link>
      </div>
    </form>
  );
}
