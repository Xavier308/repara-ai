import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';
import { errorText, useTexts } from '@/i18n';
import { ApiError, api, type Machine } from '@/services/api';

/** Pasa una máquina propia a un equipo, o personaliza un ejemplo para él. */
export function AddToTeam({ machine }: { machine: Machine }) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const teams = useQuery({ queryKey: ['orgs'], queryFn: api.orgs });
  const options = teams.data?.orgs.filter((org) => org.role !== 'learner') ?? [];
  const [chosen, setChosen] = useState<number | null>(null);
  const team = options.find((org) => org.id === chosen) ?? options[0];
  const add = useMutation({
    mutationFn: (orgId: number) =>
      machine.is_template
        ? api.forkMachine(machine.id, orgId)
        : api.moveMachine(machine.id, orgId),
    onSuccess: async (saved) => {
      await client.invalidateQueries();
      navigate(`/maquinas/${saved.id}`);
    },
  });
  if (!team) return null;
  const taken = add.error instanceof ApiError && add.error.status === 409;
  return (
    <div className="add-to-team">
      {options.length > 1 && (
        <select
          aria-label={t.team}
          value={team.id}
          onChange={(e) => setChosen(Number(e.target.value))}
        >
          {options.map((org) => (
            <option key={org.id} value={org.id}>
              {org.name}
            </option>
          ))}
        </select>
      )}
      <button
        type="button"
        className="button quiet small"
        disabled={add.isPending}
        onClick={() => add.mutate(team.id)}
      >
        {machine.is_template ? t.customizeFor(team.name) : t.moveTo(team.name)}
      </button>
      {!machine.is_template && <p className="hint">{t.moveHint}</p>}
      {add.isError && (
        <p className="error" role="alert">
          {taken ? t.teamHasIt : errorText(t, add.error)}
        </p>
      )}
    </div>
  );
}
