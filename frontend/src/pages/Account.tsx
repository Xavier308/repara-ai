import { Navigate, useNavigate } from 'react-router';
import AccountForm from '@/components/AccountForm';
import { useTexts } from '@/i18n';
import { useSession } from '@/session';

/** Convierte la cuenta de invitado en una real, con las mismas máquinas. */
export default function Account() {
  const t = useTexts();
  const { user, open } = useSession();
  const navigate = useNavigate();
  if (user && !user.is_guest) return <Navigate to="/maquinas" replace />;
  return (
    <div className="page account">
      <h1>{t.keepTitle}</h1>
      <p className="lead">{t.keepText}</p>
      <AccountForm
        onDone={(session) => {
          open(session, '/maquinas');
          navigate('/maquinas', { replace: true });
        }}
      />
    </div>
  );
}
