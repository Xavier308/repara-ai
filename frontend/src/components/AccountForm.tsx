import { useMutation, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useEffect, useState } from 'react';
import Field from '@/components/Field';
import PasswordInput from '@/components/PasswordInput';
import { errorText, useLanguage } from '@/i18n';
import { ApiError, api } from '@/services/api';
import { useSession } from '@/session';

type Mode = 'login' | 'register' | 'reset';
type Session = Awaited<ReturnType<typeof api.login>>;

const RESEND_SECONDS = 60;

/** Entrar, crear cuenta o cambiar la contraseña. Un invitado solo puede guardar su cuenta. */
export default function AccountForm({ onDone }: { onDone: (session: Session, mode: Mode) => void }) {
  const { t, language } = useLanguage();
  const { signedIn } = useSession();
  const client = useQueryClient();
  const [mode, setMode] = useState<Mode>(signedIn ? 'register' : 'login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(0); // códigos enviados; 0 muestra el primer paso
  const [canResend, setCanResend] = useState(false);

  useEffect(() => {
    if (!sent) return;
    setCanResend(false);
    const timer = setTimeout(() => setCanResend(true), RESEND_SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [sent]);

  const sendCode = useMutation({
    mutationFn: () => api.sendCode(email.trim(), language),
    onSuccess: () => {
      setCode('');
      confirm.reset();
      setSent((n) => n + 1);
    },
  });
  const account = useMutation({
    mutationFn: async () => {
      if (mode === 'login') return api.login(email.trim(), password);
      const options = await client.fetchQuery({
        queryKey: ['auth-options'],
        queryFn: api.authOptions,
        staleTime: Number.POSITIVE_INFINITY,
      });
      if (!options.email_codes) {
        if (mode === 'reset') throw new ApiError(503);
        return api.register(email.trim(), password);
      }
      await sendCode.mutateAsync();
      return null;
    },
    onSuccess: (session) => session && onDone(session, mode),
  });
  const confirm = useMutation({
    mutationFn: () => api.confirm(email.trim(), password, code.trim(), language),
    onSuccess: (session) => onDone(session, mode),
  });

  const message = (error: unknown) => {
    const status = error instanceof ApiError ? error.status : null;
    if (status === 400) return t.badCode;
    if (status === 401) return t.badLogin;
    if (status === 409) return signedIn ? t.emailTakenGuest : t.emailTaken;
    if (status === 422) return sent ? t.badCode : t.badEmail;
    if (status === 503) return t.emailNotSent;
    return errorText(t, error);
  };
  const change = (next: Mode) => {
    setMode(next);
    setPassword('');
    account.reset();
  };
  const submit = (action: { mutate: () => void }) => (e: FormEvent) => {
    e.preventDefault();
    action.mutate();
  };
  const problem = (error: unknown) =>
    error != null && (
      <p className="error" role="alert">
        {message(error)}
      </p>
    );

  if (sent > 0)
    return (
      <form className="panel" onSubmit={submit(confirm)}>
        <h2>{t.checkEmail}</h2>
        <p role="status">{t.codeSent(email.trim())}</p>
        <Field label={t.code} hint={t.codeHint}>
          {(ids) => (
            <input
              {...ids}
              key={sent}
              className="code"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="\s*[0-9]{6}\s*"
              title={t.codeFormat}
              required
              autoFocus
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
          )}
        </Field>
        {problem(confirm.error ?? sendCode.error)}
        <button type="submit" className="button dark" disabled={confirm.isPending}>
          {confirm.isPending ? t.opening : t.confirmCode}
        </button>
        <p className="muted">
          <button
            type="button"
            className="link"
            disabled={!canResend || sendCode.isPending}
            onClick={() => sendCode.mutate()}
          >
            {t.resend}
          </button>{' '}
          {!canResend && t.resendWait}
        </p>
        <button
          type="button"
          className="link"
          onClick={() => {
            setSent(0);
            account.reset();
            confirm.reset();
            sendCode.reset();
          }}
        >
          {t.changeEmail}
        </button>
      </form>
    );

  const title = { login: t.login, register: t.register, reset: t.resetPassword }[mode];
  const isNew = mode !== 'login';
  return (
    <form className="panel" onSubmit={submit(account)}>
      <h2>{title}</h2>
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
      <Field
        label={mode === 'reset' ? t.newPassword : t.password}
        hint={isNew ? t.passwordHint : undefined}
      >
        {(ids) => (
          <PasswordInput
            {...ids}
            key={mode}
            autoComplete={isNew ? 'new-password' : 'current-password'}
            required
            minLength={isNew ? 8 : undefined}
            maxLength={128}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        )}
      </Field>
      {problem(account.error)}
      <button type="submit" className="button dark" disabled={account.isPending}>
        {account.isPending ? t.opening : mode === 'reset' ? t.sendCode : title}
      </button>
      {mode === 'login' && (
        <button type="button" className="link" onClick={() => change('reset')}>
          {t.forgot}
        </button>
      )}
      {!signedIn && (
        <p className="muted">
          {mode === 'login' ? t.noAccount : t.haveAccount}{' '}
          <button
            type="button"
            className="link"
            onClick={() => change(mode === 'login' ? 'register' : 'login')}
          >
            {mode === 'login' ? t.register : t.login}
          </button>
        </p>
      )}
    </form>
  );
}
