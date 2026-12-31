import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Share2, Users, Wrench } from 'lucide-react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { errorText, useTexts } from '@/i18n';
import { ApiError, api, type Machine } from '@/services/api';

/** Equipos en los que puede añadir máquinas. */
function useMyTeams() {
  const teams = useQuery({ queryKey: ['orgs'], queryFn: api.orgs });
  return teams.data?.orgs.filter((org) => org.role !== 'learner') ?? [];
}

/** En un ejemplo: añadirlo a sus máquinas o a un equipo, o abrir la copia que ya tiene ahí. */
export function UseExample({ machine }: { machine: Machine }) {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const teams = useMyTeams();
  const wanted = Number(useSearchParams()[0].get('equipo')); // venía desde ese equipo
  const add = useMutation({
    mutationFn: (orgId: number | null) => api.forkMachine(machine.id, orgId ?? undefined),
    onSuccess: async (copy) => {
      await client.invalidateQueries();
      navigate(`/maquinas/${copy.id}`);
    },
  });
  const places = [
    { id: null, name: t.mine },
    ...teams.map((org) => ({ id: org.id as number | null, name: org.name })),
    // Un aprendiz no puede añadirla, pero sí abrir la que ya está.
    ...machine.used_in
      .filter((used) => used.org_id && !teams.some((org) => org.id === used.org_id))
      .map((used) => ({ id: used.org_id, name: used.org_name ?? t.team })),
  ].sort((a, b) => Number(b.id === wanted) - Number(a.id === wanted));

  return (
    <section className="panel use-example first">
      <h2>{t.useMachine}</h2>
      <p className="hint">{t.useMachineHint}</p>
      <ul className="rows">
        {places.map((place) => {
          const used = machine.used_in.find((u) => u.org_id === place.id);
          return (
            <li key={place.id ?? 'mine'}>
              {place.id ? <Users aria-hidden /> : <Wrench aria-hidden />}
              <span>
                <strong>{place.name}</strong>
                {used && <span className="muted">{t.alreadyThere}</span>}
              </span>
              {used ? (
                <Link to={`/maquinas/${used.machine_id}`} className="button quiet small">
                  {t.open}
                </Link>
              ) : (
                <button
                  type="button"
                  className="button primary small"
                  aria-label={t.addTo(place.name)}
                  disabled={add.isPending}
                  onClick={() => add.mutate(place.id)}
                >
                  <Plus aria-hidden /> {t.add}
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {add.isError && (
        <p className="error" role="alert">
          {errorText(t, add.error)}
        </p>
      )}
    </section>
  );
}

/** En una máquina propia: pasarla a un equipo. */
export function ShareMachine({ machine }: { machine: Machine }) {
  const t = useTexts();
  const client = useQueryClient();
  const teams = useMyTeams();
  const move = useMutation({
    mutationFn: (orgId: number) => api.moveMachine(machine.id, orgId),
    onSuccess: () => client.invalidateQueries(),
  });
  if (teams.length === 0) return null;
  const taken = move.error instanceof ApiError && move.error.status === 409;
  return (
    <div className="share first">
      <p className="label">
        <Share2 aria-hidden /> {t.shareWith}
      </p>
      <div className="actions">
        {teams.map((org) => (
          <button
            key={org.id}
            type="button"
            className="button quiet small"
            disabled={move.isPending}
            onClick={() => move.mutate(org.id)}
          >
            <Users aria-hidden /> {org.name}
          </button>
        ))}
      </div>
      <p className="hint">{t.moveHint}</p>
      {move.isError && (
        <p className="error" role="alert">
          {taken ? t.teamHasIt : errorText(t, move.error)}
        </p>
      )}
    </div>
  );
}
