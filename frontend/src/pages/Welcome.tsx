import { useMutation } from '@tanstack/react-query';
import { type FormEvent, useState } from 'react';
import Field from '@/components/Field';
import { LanguageButton, Logo } from '@/components/Layout';
import Nameplate from '@/components/Nameplate';
import { errorText, useTexts } from '@/i18n';
import { ApiError, api, type MachineInfo } from '@/services/api';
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
};

export default function Welcome() {
  const t = useTexts();
  const { open } = useSession();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  const guest = useMutation({
    mutationFn: api.guest,
    onSuccess: (session) => open(session, '/ejemplos'),
  });
  const account = useMutation({
    mutationFn: () => api[mode](email.trim(), password),
    onSuccess: (session) => open(session, mode === 'register' ? '/ejemplos' : '/maquinas'),
  });

  const accountError = () => {
    const status = account.error instanceof ApiError ? account.error.status : null;
    if (status === 401) return t.badLogin;
    if (status === 409) return t.emailTaken;
    if (status === 422) return t.badEmail;
    return errorText(t, account.error);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    account.mutate();
  };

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
        <form className="panel" onSubmit={submit}>
          <h2>{mode === 'login' ? t.login : t.register}</h2>
          <Field label={t.email}>
            {(ids) => (
              <input
                {...ids}
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            )}
          </Field>
          <Field label={t.password} hint={mode === 'register' ? t.passwordHint : undefined}>
            {(ids) => (
              <input
                {...ids}
                type="password"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                required
                minLength={mode === 'register' ? 8 : undefined}
                maxLength={128}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            )}
          </Field>
          {account.isError && (
            <p className="error" role="alert">
              {accountError()}
            </p>
          )}
          <button type="submit" className="button dark" disabled={account.isPending}>
            {account.isPending ? t.opening : mode === 'login' ? t.login : t.register}
          </button>
          <p className="muted">
            {mode === 'login' ? t.noAccount : t.haveAccount}{' '}
            <button
              type="button"
              className="link"
              onClick={() => {
                setMode(mode === 'login' ? 'register' : 'login');
                account.reset();
              }}
            >
              {mode === 'login' ? t.register : t.login}
            </button>
          </p>
        </form>
      </main>
    </div>
  );
}
