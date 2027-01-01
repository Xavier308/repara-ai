import { useMutation } from '@tanstack/react-query';
import AccountForm from '@/components/AccountForm';
import { useReportEmail } from '@/components/PhotoCredit';
import { LanguageButton, Logo } from '@/components/Layout';
import Nameplate from '@/components/Nameplate';
import { errorText, useTexts } from '@/i18n';
import { api, type MachineInfo } from '@/services/api';
import { useSession } from '@/session';

const SAMPLE: MachineInfo = {
  id: 0,
  name: 'Haas VF-2',
  model: 'VF-2X',
  series: null,
  manufacturer: 'Haas Automation',
  category: null,
  department: 'Production',
  machine_type: 'Precision Equipment',
  is_template: false,
  forked_from_id: null,
  org_id: null,
};

export default function Welcome() {
  const t = useTexts();
  const { open } = useSession();
  const reportEmail = useReportEmail();
  const scanned = /^\/maquinas\/\d+$/.test(window.location.pathname); // al entrar, sigue ahí

  const guest = useMutation({
    mutationFn: api.guest,
    onSuccess: (session) => open(session, '/inicio'),
  });

  return (
    <div className="welcome">
      <header className="bar">
        <Logo />
        <div className="bar-end">
          <LanguageButton />
        </div>
      </header>
      <main>
        <section className="welcome-pitch">
          {scanned && <p className="scanned">{t.scanned}</p>}
          <h1>{t.tagline}</h1>
          <p className="lead">{t.intro}</p>
          <button
            type="button"
            className="button primary big"
            disabled={guest.isPending}
            onClick={() => guest.mutate()}
          >
            {guest.isPending ? t.opening : t.tryGuest}
          </button>
          <p className="muted">{t.guestNote}</p>
          {guest.isError && (
            <p className="error" role="alert">
              {errorText(t, guest.error)}
            </p>
          )}
          <div className="welcome-plate" aria-hidden>
            <Nameplate machine={SAMPLE} photo="/media/haas.webp" />
          </div>
        </section>
        <AccountForm
          onDone={(session) => open(session, '/inicio')}
        />
      </main>
      {reportEmail && (
        <footer className="welcome-foot hint">
          {t.photoRights} <a href={`mailto:${reportEmail}`}>{reportEmail}</a>
        </footer>
      )}
    </div>
  );
}
