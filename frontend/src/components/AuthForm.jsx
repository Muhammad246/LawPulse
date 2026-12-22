import { useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  Mail,
  LockKeyhole,
  Eye,
  EyeOff,
  ArrowRight,
  LoaderCircle,
  AlertCircle,
} from 'lucide-react';
import { extractErrorMessage } from '../services/api';

const MIN_PASSWORD = 7;
const MAX_PASSWORD = 128;
const passwordHint = `Use ${MIN_PASSWORD}–${MAX_PASSWORD} characters.`;

function validation(values, register) {
  const errors = {};
  const email = values.email.trim();
  if (!email) errors.email = 'Enter your email address.';
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || email.length > 254)
    errors.email = 'Enter a valid email address.';
  const length = Array.from(values.password).length;
  if (!values.password.trim()) errors.password = 'Enter your password.';
  else if (length < MIN_PASSWORD || length > MAX_PASSWORD)
    errors.password = passwordHint;
  if (register) {
    if (!values.confirm) errors.confirm = 'Confirm your password.';
    else if (values.password !== values.confirm)
      errors.confirm = 'Passwords do not match.';
  }
  return errors;
}

function Strength({ password }) {
  const length = Array.from(password).length;
  const valid =
    length >= MIN_PASSWORD && length <= MAX_PASSWORD && password.trim().length > 0;
  // A simple length and variety hint, never an extra registration rule.
  const score = !valid
    ? 0
    : length >= 16 && new Set(password).size >= 9
      ? 3
      : length >= 12 && new Set(password).size >= 7
        ? 2
        : 1;
  return (
    <div className="auth-strength" aria-live="polite" id="password-hint">
      <span aria-hidden="true">
        {[1, 2, 3].map((n) => (
          <i key={n} className={n <= score ? 'filled' : ''} />
        ))}
      </span>
      {score
        ? [
            '',
            'Weak · Try a longer phrase',
            'Fair · More length helps',
            'Strong length and variety',
          ][score]
        : passwordHint}
    </div>
  );
}

function Field({ name, label, value, register, error, change, blur, busy }) {
  const [visible, show] = useState(false);
  const password = name !== 'email';
  const Icon = password ? LockKeyhole : Mail;
  const Toggle = visible ? EyeOff : Eye;
  const hint = register && name === 'password';
  const described = [hint ? 'password-hint' : '', error ? name + '-error' : '']
    .filter(Boolean)
    .join(' ');
  return (
    <div className="auth-field">
      <label htmlFor={'auth-' + name}>{label}</label>
      <div className="auth-entry">
        <Icon size={18} aria-hidden="true" />
        <input
          id={'auth-' + name}
          name={name}
          required
          readOnly={busy}
          type={password ? (visible ? 'text' : 'password') : 'email'}
          autoComplete={
            !password ? 'email' : register ? 'new-password' : 'current-password'
          }
          autoCapitalize="none"
          spellCheck={false}
          maxLength={password ? undefined : 254}
          minLength={password ? MIN_PASSWORD : undefined}
          placeholder={
            !password
              ? 'you@example.com'
              : name === 'confirm'
                ? 'Re-enter your password'
                : register
                  ? 'Create a password'
                  : 'Enter your password'
          }
          aria-invalid={!!error}
          aria-describedby={described || undefined}
          value={value}
          onChange={change}
          onBlur={blur}
        />
        {password && (
          <button
            className="icon"
            type="button"
            disabled={busy}
            aria-controls={'auth-' + name}
            aria-label={
              (visible ? 'Hide ' : 'Show ') +
              (name === 'confirm' ? 'confirmation password' : 'password')
            }
            onClick={() => show(!visible)}
          >
            <Toggle aria-hidden="true" />
          </button>
        )}
      </div>
      {hint && <Strength password={value} />}
      {error && (
        <div className="auth-error" id={name + '-error'} role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export default function AuthForm({
  register,
  demo,
  notice,
  clearNotice,
  authenticate,
  email,
  setEmail,
  heading,
}) {
  const location = useLocation();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [touched, touch] = useState({});
  const [error, fail] = useState('');
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const values = { email, password, confirm };
  const errors = validation(values, register);
  function field(name, label, set) {
    return (
      <Field
        {...{ name, label, register, busy }}
        value={values[name]}
        change={(e) => {
          set(e.target.value);
          fail('');
          clearNotice();
        }}
        blur={() => touch((prev) => ({ ...prev, [name]: true }))}
        error={touched[name] ? errors[name] : null}
      />
    );
  }
  async function submit(event) {
    event.preventDefault();
    if (locked.current) return;
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    const invalid = Object.keys(validation(data, register));
    setEmail(data.email);
    setPassword(data.password);
    setConfirm(data.confirm || '');
    touch({ email: true, password: true, confirm: true });
    if (invalid.length) {
      form.elements.namedItem(invalid[0]).focus();
      return;
    }
    locked.current = true;
    setBusy(true);
    fail('');
    try {
      await authenticate(register, {
        email: data.email.trim(),
        password: data.password,
      });
    } catch (err) {
      locked.current = false;
      setBusy(false);
      fail(err.response || err.code ? extractErrorMessage(err) : err.message);
    }
  }
  return (
    <form className="auth-form" noValidate onSubmit={submit} aria-busy={busy}>
      <h1 id="auth-title" ref={heading} tabIndex={-1}>
        {register ? 'Create your workspace.' : 'Welcome back.'}
      </h1>
      <p className="auth-subtitle">
        {register
          ? 'Begin your journey with LawPulse.'
          : 'Sign in to continue to your legal intelligence workspace.'}
      </p>
      {register && demo && (
        <p className="auth-mode">
          Demo mode · Only approved demonstration contracts are available in
          this workspace.
        </p>
      )}
      {(error || notice) && (
        <div role="alert" className="auth-alert">
          <AlertCircle size={18} />
          {error || notice}
        </div>
      )}
      {field('email', 'Email address', setEmail)}
      {field('password', 'Password', setPassword)}
      {register && field('confirm', 'Confirm password', setConfirm)}
      <button type="submit" className="btn auth-submit" disabled={busy}>
        {busy ? (
          <>
            <LoaderCircle aria-hidden="true" />
            {register ? 'Creating account…' : 'Signing in…'}
          </>
        ) : (
          <>
            {register ? 'Create account' : 'Sign in'}
            <ArrowRight aria-hidden="true" />
          </>
        )}
      </button>
      <p className="auth-switch">
        {register ? 'Already have an account?' : 'New to LawPulse?'}{' '}
        <Link
          to={register ? '/login' : '/register'}
          state={location.state}
          aria-disabled={busy}
          onClick={(event) => {
            if (locked.current) event.preventDefault();
            else clearNotice();
          }}
        >
          {register ? 'Sign in' : 'Create an account'}
        </Link>
      </p>
    </form>
  );
}
