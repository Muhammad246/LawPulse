import { Link } from 'react-router-dom';
import { Moon, Sun, Menu, X, ArrowUpRight, Scale } from 'lucide-react';
import { useState } from 'react';

export function Brand() {
  return (
    <Link className="brand" to="/">
      <Scale size={32} strokeWidth={1.6} />
      LawPulse
    </Link>
  );
}

export function Theme() {
  const [dark, setDark] = useState(
    document.documentElement.dataset.theme === 'dark',
  );
  function toggle() {
    const theme = dark ? 'light' : 'dark';
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('lex-theme', theme);
    setDark(!dark);
  }
  return (
    <button
      className="icon"
      aria-label={dark ? 'Use light theme' : 'Use dark theme'}
      onClick={toggle}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}

export default function Navbar() {
  const [open, set] = useState(false);
  return (
    <header>
      <div className="wrap bar">
        <Brand />
        <nav className={open ? 'open' : ''} onClick={() => set(false)}>
          <a href="#features">Platform</a>
          <a href="#how-it-works">How it works</a>
          <a href="#context">Pakistani law</a>
        </nav>
        <div className="row">
          <Theme />
          <Link className="btn" to="/dashboard">
            Open Workspace <ArrowUpRight />
          </Link>
          <button
            className="icon mobile"
            aria-expanded={open}
            aria-label="Navigation"
            onClick={() => set(!open)}
          >
            {open ? <X /> : <Menu />}
          </button>
        </div>
      </div>
    </header>
  );
}
