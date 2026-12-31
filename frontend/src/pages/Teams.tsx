import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronRight, Users } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import Field from '@/components/Field';
import { Failed, Loading } from '@/components/Status';
import { errorText, useTexts } from '@/i18n';
import { ApiError, api } from '@/services/api';

/** Equipos en los que está y las invitaciones que le esperan. */
export default function Teams() {
  const t = useTexts();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [name, setName] = useState('');
  const query = useQuery({ queryKey: ['orgs'], queryFn: api.orgs });
  const create = useMutation({
    mutationFn: () => api.createOrg(name),
    onSuccess: async (org) => {
      await client.invalidateQueries({ queryKey: ['orgs'] });
      navigate(`/equipos/${org.id}/miembros`);
    },
  });
  const answer = useMutation({
    mutationFn: ({ id, accept }: { id: number; accept: boolean }) =>
      api.answerInvitation(id, accept),
    onSettled: () => client.invalidateQueries({ queryKey: ['orgs'] }),
  });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  const { orgs, invitations } = query.data;

  return (
    <div className="page teams">
      <div>
        <h1>{t.teams}</h1>
        <p className="muted">{t.teamsIntro}</p>
      </div>

      {invitations.map((invitation) => (
        <section key={invitation.id} className="panel invitation">
          <h2>{t.invitedTo(invitation.org_name)}</h2>
          <p>
            {invitation.invited_by && `${t.invitedBy(invitation.invited_by)} `}
            {t.asRole(t[invitation.role])} {t.roleCan[invitation.role]}
          </p>
          <div className="actions">
            <button
              type="button"
              className="button primary"
              disabled={answer.isPending}
              onClick={() => answer.mutate({ id: invitation.id, accept: true })}
            >
              {t.accept}
            </button>
            <button
              type="button"
              className="button quiet"
              disabled={answer.isPending}
              onClick={() => answer.mutate({ id: invitation.id, accept: false })}
            >
              {t.decline}
            </button>
          </div>
        </section>
      ))}
      {answer.isError && (
        <p className="error" role="alert">
          {errorText(t, answer.error)}
        </p>
      )}

      {orgs.length > 0 && (
        <ul className="rows">
          {orgs.map((org) => (
            <li key={org.id}>
              <Link to={`/equipos/${org.id}`}>
                <Users aria-hidden />
                <span>
                  <strong>{org.name}</strong>
                  <span className="muted">
                    {t[org.role]}, {t.memberCount(org.members)}
                  </span>
                </span>
                <ChevronRight aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      )}

      <form
        className="panel"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <h2>{t.newTeam}</h2>
        <Field label={t.teamName} hint={t.teamNameHint}>
          {(ids) => (
            <input
              {...ids}
              required
              pattern=".*\S.*"
              maxLength={60}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        {create.isError && (
          <p className="error" role="alert">
            {create.error instanceof ApiError && create.error.status === 409
              ? t.tooManyTeams
              : errorText(t, create.error)}
          </p>
        )}
        <div className="actions">
          <button type="submit" className="button dark" disabled={create.isPending}>
            {t.createTeam}
          </button>
        </div>
      </form>
    </div>
  );
}
