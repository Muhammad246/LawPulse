import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import Session from './components/Session';
import AuthLayout from './layouts/AuthLayout';
import Dashboard from './pages/Dashboard';
import Contracts from './pages/Contracts';
import Upload from './pages/Upload';
import Analysis from './pages/Analysis';
import History from './pages/History';
import Settings from './pages/Settings';

const Home = lazy(() => import('./pages/Home'));
const landing = (
  <Suspense
    fallback={
      <main className="auth-check" role="status">
        Loading…
      </main>
    }
  >
    <Home />
  </Suspense>
);

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={landing} />
        <Route element={<Session />}>
          <Route path="/login" element={<AuthLayout />} />
          <Route path="/register" element={<AuthLayout />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/contracts" element={<Contracts />} />
          <Route path="/upload" element={<Upload />} />
          <Route path="/analysis" element={<Analysis />} />
          <Route path="/analysis/:contractId" element={<Analysis />} />
          <Route path="/history" element={<History />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

