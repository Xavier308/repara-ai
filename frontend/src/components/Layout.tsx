import { LogOut, Search } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router';
import Dialog from '@/components/Dialog';
import { useLanguage } from '@/i18n';
import { api } from '@/services/api';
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

export default function Layout() {
  const { t } = useLanguage();
  const { user, close } = useSession();
  const [leaving, setLeaving] = useState(false);
  const navigate = useNavigate();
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
          <NavLink to="/inicio">{t.home}</NavLink>
          <NavLink to="/maquinas">{t.mine}</NavLink>
          <NavLink to="/equipos">
            {t.teams}
            {invitations > 0 && (
              <span className="count" aria-label={t.invitationCount(invitations)}>
                {invitations}
              </span>
            )}
          </NavLink>
          <NavLink to="/ejemplos">{t.examples}</NavLink>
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
