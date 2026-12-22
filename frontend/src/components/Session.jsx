import { useEffect, useRef, useState } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import api, { extractErrorMessage } from '../services/api';
import '../layouts/auth.css';

const destination =
  /^\/(dashboard|contracts|upload|history|settings|analysis(?:\/[a-f\d]{24})?)(?:[?#].*)?$/i;

export default function Session() {
  const location = useLocation();
  const path = location.pathname.toLowerCase().replace(/\/$/, '');
  const authPage = path === '/login' || path === '/register';
  const [user, setUser] = useState();
  const [notice, setNotice] = useState('');
  const [entered, setEntered] = useState(false);
  const pending = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    const expire = () => {
      controller.abort();
      setUser(null);
      setEntered(false);
      setNotice('Please sign in again.');
    };
    const sessionChanged = (event) => {
      if (event.key === 'lex-session-change') expire();
    };
    const restored = (event) => {
      if (event.persisted) window.location.reload();
    };
    window.addEventListener('storage', sessionChanged);
    window.addEventListener('pageshow', restored);
    window.addEventListener('lex-expired', expire);
    api
      .get('/auth/me', { signal: controller.signal })
      .then(({ data }) => {
        if (!controller.signal.aborted) setUser(data);
      })
      .catch((e) => {
        if (controller.signal.aborted) return;
        setUser(null);
        if (e.response?.status !== 401) setNotice(extractErrorMessage(e));
      });
    return () => {
      controller.abort();
      window.removeEventListener('storage', sessionChanged);
      window.removeEventListener('pageshow', restored);
      window.removeEventListener('lex-expired', expire);
    };
  }, []);

  async function authenticate(register, credentials) {
    if (pending.current) throw new Error('A request is already in progress.');
    pending.current = true;
    setNotice('');
    try {
      const { data } = await api.post(
        register ? '/auth/register' : '/auth/login',
        credentials,
      );
      setEntered(true);
      setUser(data);
    } finally {
      pending.current = false;
    }
  }

  if (user === undefined)
    return (
      <main className="auth-check" role="status">
        Checking session…
      </main>
    );
  if (user) {
    if (authPage) {
      const from = location.state?.from;
      return (
        <Navigate
          replace
          to={
            typeof from === 'string' && destination.test(from)
              ? from
              : '/dashboard'
          }
        />
      );
    }
    return (
      <div className={entered ? 'auth-entered' : undefined}>
        <Outlet context={user} />
      </div>
    );
  }
  if (!authPage)
    return (
      <Navigate
        replace
        to="/login"
        state={{ from: location.pathname + location.search + location.hash }}
      />
    );
  return (
    <Outlet
      context={{
        register: path === '/register',
        authenticate,
        notice,
        clearNotice: () => setNotice(''),
      }}
    />
  );
}
