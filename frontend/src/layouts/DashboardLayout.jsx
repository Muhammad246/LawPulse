import { useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../services/api';
import { LogOut, PanelLeft, ChevronRight, Plus, House } from 'lucide-react';
import Sidebar from '../components/Sidebar';
import { Theme } from '../components/Navbar';
export default function DashboardLayout({ title, children, actions }) {
  const [logoutError, fail] = useState(false);
  async function logout() {
    try {
      await api.post('/auth/logout');
      window.location.replace('/');
    } catch {
      fail(true);
    }
  }
  const [compact, set] = useState(
    () => sessionStorage.getItem('compact') === 'true',
  );
  return (
    <div className={'shell ' + (compact ? 'compact' : '')}>
      <Sidebar />
      <div className="work">
        <header className="bar">
          <div className="row">
            <button
              className="icon collapse"
              aria-expanded={!compact}
              aria-label="Toggle sidebar"
              onClick={() => {
                sessionStorage.setItem('compact', String(!compact));
                set(!compact);
              }}
            >
              <PanelLeft />
            </button>
            <Link className="mobile" to="/" aria-label="LawPulse home">
              <House />
            </Link>
            <Link to="/dashboard">Workspace</Link>
            <ChevronRight />
            {title}
          </div>
          <div className="row">
            <Theme />
            <button
              className="icon"
              aria-label="Sign out"
              title="Sign out"
              onClick={logout}
            >
              <LogOut />
            </button>
          </div>
        </header>
        <main>
          <div className="bar heading">
            <h1>{title}</h1>
            {actions ??
              (title !== 'Upload contract' && (
                <Link className="btn" to="/upload">
                  <Plus />
                  Upload contract
                </Link>
              ))}
          </div>
          {logoutError && (
            <div role="alert">Sign out failed. Please try again.</div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}
