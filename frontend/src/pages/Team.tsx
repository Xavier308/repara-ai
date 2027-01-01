import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Trash2 } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import Dialog from '@/components/Dialog';
import Field from '@/components/Field';
import { Failed, Loading } from '@/components/Status';
import TeamTabs from '@/components/TeamTabs';
import { errorText, useLanguage } from '@/i18n';
import { ApiError, api, type Member, type OrgDetail, type Role } from '@/services/api';
import { useSession } from '@/session';

const ROLES: Role[] = ['admin', 'technician', 'learner'];

/** Miembros de un equipo. Solo el admin cambia roles e invita. */
export default function Team() {
  const id = Number(useParams().orgId);
  const query = useQuery({ queryKey: ['org', id], queryFn: () => api.org(id) });
  if (query.isPending) return <Loading />;
  if (query.isError) return <Failed error={query.error} retry={query.refetch} />;
  return <Members key={id} org={query.data} />;
}

type Confirming = { kind: 'remove' | 'leave'; userId: number; email: string } | { kind: 'delete' };

function Members({ org }: { org: OrgDetail }) {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const client = useQueryClient();
  const admin = org.role === 'admin';
  const [confirming, setConfirming] = useState<Confirming | null>(null);
  const refresh = () => client.invalidateQueries();

  const change = useMutation({
    mutationFn: ({ user_id, ...change }: Partial<Member> & { user_id: number }) =>
      api.changeMember(org.id, user_id, change),
    onSettled: refresh,
  });
  const cancel = useMutation({
    mutationFn: (id: number) => api.cancelInvitation(org.id, id),
    onSettled: refresh,
  });
  const confirm = useMutation({
    mutationFn: (what: Confirming) =>
      what.kind === 'delete' ? api.deleteOrg(org.id) : api.removeMember(org.id, what.userId),
    onSuccess: async (_, what) => {
      setConfirming(null);
      if (what.kind !== 'remove') navigate('/equipos', { replace: true });
      await refresh();
    },
  });
  const lastAdmin = (error: unknown) => error instanceof ApiError && error.status === 409;

  return (
    <div className="page teams">
      <div className="page-head">
        <div>
          <h1>{org.name}</h1>
          <p className="muted">{t.yourRole(t[org.role])}</p>
        </div>
      </div>
      <TeamTabs id={org.id} role={org.role} />

      <section>
        <h2>{t.members}</h2>
        <p className="hint">{t.activityNotice}</p>
        <ul className="rows people">
          {org.members.map((member) => {
            const name = member.email ?? member.name ?? t.guest;
            return (
              <li key={member.user_id}>
                <span>
                  {member.name && member.email && <strong>{member.name} </strong>}
                  {name} {member.is_me && <span className="muted">({t.you})</span>}
                </span>
                {admin ? (
                  <select
                    aria-label={`${t.role}: ${name}`}
                    value={member.role}
                    disabled={change.isPending}
                    onChange={(e) =>
                      change.mutate({ user_id: member.user_id, role: e.target.value as Role })
                    }
                  >
                    {ROLES.map((role) => (
                      <option key={role} value={role}>
                        {t[role]}
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="muted">{t[member.role]}</span>
                )}
                {(admin || member.is_me) && (
                  <button
                    type="button"
                    className="link"
                    onClick={() =>
                      setConfirming({
                        kind: member.is_me ? 'leave' : 'remove',
                        userId: member.user_id,
                        email: name,
                      })
                    }
                  >
                    {member.is_me ? t.leave : t.removeMember}
                  </button>
                )}
                {member.role === 'technician' && (admin || member.is_me) && (
                  <fieldset className="permissions" disabled={!admin || change.isPending}>
                    <legend>{t.alsoCan}</legend>
                    {(['can_delete', 'can_invite'] as const).map((permission) => (
                      <label key={permission}>
                        <input
                          type="checkbox"
                          checked={member[permission]}
                          onChange={(e) =>
                            change.mutate({
                              user_id: member.user_id,
                              [permission]: e.target.checked,
                            })
                          }
                        />
                        {t.permissions[permission]}
                      </label>
                    ))}
                  </fieldset>
                )}
              </li>
            );
          })}
          {org.invitations.map((invitation) => (
            <li key={`i${invitation.id}`}>
              <span>
                {invitation.email} <span className="muted">({t.pending})</span>
              </span>
              <span className="muted">{t[invitation.role]}</span>
              <button
                type="button"
                className="link"
                disabled={cancel.isPending}
                onClick={() => cancel.mutate(invitation.id)}
              >
                {t.cancel}
              </button>
            </li>
          ))}
        </ul>
        {(change.isError || cancel.isError) && (
          <p className="error" role="alert">
            {lastAdmin(change.error) ? t.lastAdmin : errorText(t, change.error ?? cancel.error)}
          </p>
        )}
      </section>

      {org.can_invite && <Invite org={org} />}

      <dl className="roles">
        {ROLES.map((role) => (
          <div key={role}>
            <dt>{t[role]}</dt>
            <dd className="muted">{t.roleCan[role]}</dd>
          </div>
        ))}
      </dl>

      {admin && (
        <div className="actions">
          <button
            type="button"
            className="button quiet small delete"
            onClick={() => setConfirming({ kind: 'delete' })}
          >
            <Trash2 aria-hidden /> {t.deleteTeam}
          </button>
        </div>
      )}

      {confirming && (
        <Dialog
          title={
            confirming.kind === 'delete'
              ? t.deleteTeamTitle(org.name)
              : confirming.kind === 'leave'
                ? t.leaveTitle(org.name)
                : t.removeTitle(confirming.email)
          }
          confirm={
            confirming.kind === 'delete'
              ? t.deleteTeam
              : confirming.kind === 'leave'
                ? t.leave
                : t.removeMember
          }
          busy={confirm.isPending}
          error={lastAdmin(confirm.error) ? undefined : confirm.error}
          onConfirm={() => confirm.mutate(confirming)}
          onCancel={() => {
            confirm.reset();
            setConfirming(null);
          }}
        >
          {lastAdmin(confirm.error)
            ? t.lastAdmin
            : confirming.kind === 'delete'
              ? t.deleteTeamText
              : confirming.kind === 'leave'
                ? t.leaveText
                : t.removeText}
        </Dialog>
      )}
    </div>
  );
}

function Invite({ org }: { org: OrgDetail }) {
  const { t, language } = useLanguage();
  const { user } = useSession();
  const client = useQueryClient();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>('technician');
  const invite = useMutation({
    mutationFn: () => api.invite(org.id, email, role, language),
    onSuccess: () => {
      setEmail('');
      return client.invalidateQueries({ queryKey: ['org', org.id] });
    },
  });
  if (user?.is_guest)
    return (
      <section className="panel">
        <h2>{t.invite}</h2>
        <p>{t.guestInvite}</p>
        <div className="actions">
          <Link to="/cuenta" className="button dark">
            {t.keepAccount}
          </Link>
        </div>
      </section>
    );
  // Nadie da más permisos de los que tiene.
  const roles = org.role === 'admin' ? ROLES : ROLES.filter((option) => option !== 'admin');
  const status = invite.error instanceof ApiError ? invite.error.status : 0;
  return (
    <form
      className="panel"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        invite.mutate();
      }}
    >
      <h2>{t.invite}</h2>
      <div className="columns">
        <Field label={t.email}>
          {(ids) => (
            <input
              {...ids}
              type="email"
              required
              maxLength={254}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Field label={t.role} hint={t.roleCan[role]}>
          {(ids) => (
            <select {...ids} value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {roles.map((option) => (
                <option key={option} value={option}>
                  {t[option]}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      {invite.isSuccess && <p role="status">{t.invitedNote}</p>}
      {invite.isError && (
        <p className="error" role="alert">
          {status === 409
            ? t.cannotInvite
            : status === 422
              ? t.badEmail
              : errorText(t, invite.error)}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="button dark" disabled={invite.isPending}>
          {t.sendInvitation}
        </button>
      </div>
    </form>
  );
}
