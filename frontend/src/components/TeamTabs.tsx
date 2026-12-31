import { NavLink } from 'react-router';
import { useTexts } from '@/i18n';
import type { Role } from '@/services/api';

/** Secciones de un equipo. La actividad es solo del admin. */
export default function TeamTabs({ id, role }: { id: number; role?: Role }) {
  const t = useTexts();
  return (
    <nav className="tabs" aria-label={t.team}>
      <NavLink to={`/equipos/${id}`} end>
        {t.machines}
      </NavLink>
      <NavLink to={`/equipos/${id}/miembros`}>{role === 'admin' ? t.membersAdmin : t.members}</NavLink>
      {role === 'admin' && <NavLink to={`/equipos/${id}/actividad`}>{t.activity}</NavLink>}
    </nav>
  );
}
