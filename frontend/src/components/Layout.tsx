import { LogOut, Search } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import Dialog from '@/components/Dialog';
import { useLanguage } from '@/i18n';
import { api, type Machine } from '@/services/api';
import { useSession } from '@/session';

export function Logo() {
  return (
    <span className="logo">
      <svg viewBox="0 0 32 32" aria-hidden>
        <rect width="32" height="32" rx="5" />
        <path d="M18.5 4 7 18h7l-1.5 10L25 13.500h-7.500z" />
      </svg>
      Repara AI
    </span>
  );
}

export function LanguageButton() {
  const { language, toggle } = useLanguage();
  return (
    <button type="button" className="bar-button" lang={language === 'es' ? 'en' : 'es'} onClick={toggle}>
      {language === 'es' ? 'English' : 'Español'}
    </button>
  );
}

/** A qué parte del menú pertenece la pantalla: una máquina puede ser propia, de un equipo o un ejemplo. */
function useSection(): string | undefined {
  const { pathname, search } = useLocation();
  const params = new URLSearchParams(search);
  const labels = pathname === '/etiquetas';
  const id = Number(labels ? params.get('maquina') : pathname.match(/^\/maquinas\/(\d+)/)?.[1]);
  // Sin pedir nada: la pantalla ya carga la máquina, y aquí solo se mira.
  const machine = useQuery<Machine>({
    queryKey: ['machine', id],
    queryFn: () => api.machine(id),
    enabled: false,
  }).data;
  const teams = useQuery({ queryKey: ['orgs'], queryFn: api.orgs }).data;
  if (id) {
    if (!machine) return undefined;
    if (machine.is_template) return '/ejemplos';
    // Las de un lugar de ejemplo salen en Mis máquinas.
    const team = teams?.orgs.find((org) => org.id === machine.org_id);
    return machine.org_id && !team?.is_demo ? '/equipos' : '/maquinas';
  }
  if (labels || pathname === '/maquinas/nueva') return params.get('equipo') ? '/equipos' : '/maquinas';
  return `/${pathname.split('/')[1]}`;
}

export default function Layout() {
  const { t } = useLanguage();
  const { user, close } = useSession();
  const [leaving, setLeaving] = useState(false);
  const navigate = useNavigate();
  const section = useSection();
  const tab = (to: string) =>
    section === to ? ({ to, className: 'active', 'aria-current': 'page' } as const) : { to };
  const teams = useQuery({ queryKey: ['orgs'], queryFn: api.orgs });
  const invitations = teams.data?.invitations.length ?? 0;
  const leave = () => {
    navigate('/', { replace: true });
    close();
  };
  return (
    <>
      <header className="bar">
        <Link to="/inicio" aria-label="Repara AI">
          <Logo />
        </Link>
        <nav>
          <Link {...tab('/inicio')}>{t.home}</Link>
          <Link {...tab('/maquinas')}>{t.mine}</Link>
          <Link {...tab('/equipos')}>
            {t.teams}
            {invitations > 0 && (
              <span className="count" aria-label={t.invitationCount(invitations)}>
                {invitations}
              </span>
            )}
          </Link>
          <Link {...tab('/ejemplos')}>{t.examples}</Link>
          {user?.is_guest && (
            <NavLink to="/cuenta" className="keep-link">
              {t.keepAccount}
            </NavLink>
          )}
        </nav>
        <div className="bar-end">
          <NavLink to="/buscar" className="bar-button" aria-label={t.findIssue}>
            <Search aria-hidden />
            <span className="wide">{t.findIssue}</span>
          </NavLink>
          <LanguageButton />
          {user?.email && <span className="bar-user">{user.email}</span>}
          <button
            type="button"
            className="bar-button"
            aria-label={t.logout}
            onClick={() => (user && !user.is_guest ? leave() : setLeaving(true))}
          >
            <LogOut aria-hidden />
            <span className="wide">{t.logout}</span>
          </button>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
      {leaving && (
        <Dialog
          title={t.guestLogoutTitle}
          confirm={t.logout}
          onConfirm={leave}
          onCancel={() => setLeaving(false)}
        >
          {t.guestLogoutText}
        </Dialog>
      )}
    </>
  );
}
