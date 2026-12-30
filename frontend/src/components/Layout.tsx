import { LogOut } from 'lucide-react';
import { useState } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router';
import Dialog from '@/components/Dialog';
import { useLanguage } from '@/i18n';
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
  const leave = () => {
    navigate('/', { replace: true });
    close();
  };
  return (
    <>
      <header className="bar">
        <Link to="/maquinas" aria-label="Repara AI">
          <Logo />
        </Link>
        <nav>
          <NavLink to="/maquinas">{t.mine}</NavLink>
          <NavLink to="/ejemplos">{t.examples}</NavLink>
          {user?.is_guest && <NavLink to="/cuenta">{t.keepAccount}</NavLink>}
        </nav>
        <div className="bar-end">
          <LanguageButton />
          {user?.email && <span className="bar-user">{user.email}</span>}
          <button
            type="button"
            className="bar-button"
            onClick={() => (user && !user.is_guest ? leave() : setLeaving(true))}
          >
            <LogOut aria-hidden />
            <span>{t.logout}</span>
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
