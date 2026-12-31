import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useState } from 'react';
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router';
import Field from '@/components/Field';
import { Failed, Loading } from '@/components/Status';
import { errorText, useTexts } from '@/i18n';
import { api, type Machine, type MachineInput } from '@/services/api';

export function NewMachine() {
  return <MachineForm />;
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
      <h1>{machine ? t.editMachine : t.newMachine}</h1>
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
