import React, { Suspense, lazy, useEffect, useState } from 'react';
import { ThemeProvider } from './context/ThemeContext';
import {
  clearAllLocalAuthState,
  getStoredUser,
  isInstructorUser,
  sanitizeNextPath,
} from './utils/authRedirect';
import { getMe } from './services/api';

const AuthApp = lazy(() => import('./Auth'));
const Dashboard = lazy(() => import('./pages/Dashboard'));

function LoadingShell() {
  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'var(--ww-ground, #F7F8FA)',
        color: 'var(--ww-ink-muted, #64748B)',
        fontFamily: 'var(--ww-font-sans, sans-serif)',
        fontSize: '0.95rem',
      }}
    >
      Loading WriteWisely...
    </div>
  );
}

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(
    () => Boolean(localStorage.getItem('ww_token'))
  );
  const [verifying, setVerifying] = useState(() => Boolean(localStorage.getItem('ww_token')));

  // Validate stored session on mount so expired tokens don't flash protected views
  useEffect(() => {
    let active = true;
    const token = localStorage.getItem('ww_token');
    if (!token) {
      setVerifying(false);
      return;
    }
    getMe()
      .then((res) => {
        if (!active) return;
        if (res?.user) {
          localStorage.setItem('ww_user', JSON.stringify(res.user));
        }
        const params = new URLSearchParams(window.location.search);
        const deepLinkTaskId = params.get('task_id')?.trim();
        if (deepLinkTaskId) {
          sessionStorage.setItem('ww_deeplink_task_id', deepLinkTaskId);
          localStorage.setItem('ww_active_tab', 'lab');
        }
        setIsAuthenticated(true);
      })
      .catch(() => {
        if (!active) return;
        clearAllLocalAuthState();
        setIsAuthenticated(false);
      })
      .finally(() => {
        if (active) setVerifying(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const onAuthLogout = () => setIsAuthenticated(false);
    window.addEventListener('ww:auth:logout', onAuthLogout);
    return () => window.removeEventListener('ww:auth:logout', onAuthLogout);
  }, []);

  const handleAuthenticated = () => {
    const user = getStoredUser();
    const params = new URLSearchParams(window.location.search);
    const requestedNext = sanitizeNextPath(params.get('next'), '');
    const deepLinkTaskId = params.get('task_id')?.trim();
    if (deepLinkTaskId) {
      sessionStorage.setItem('ww_deeplink_task_id', deepLinkTaskId);
    }
    if (requestedNext === '/instructor' && isInstructorUser(user)) {
      localStorage.setItem('ww_active_tab', 'instructor');
    } else if (deepLinkTaskId) {
      localStorage.setItem('ww_active_tab', 'lab');
    } else if (isInstructorUser(user)) {
      localStorage.setItem('ww_active_tab', 'instructor');
    } else if (!localStorage.getItem('ww_active_tab')) {
      localStorage.setItem('ww_active_tab', 'lab');
    }
    setIsAuthenticated(true);
  };

  const handleLogout = () => {
    clearAllLocalAuthState();
    setIsAuthenticated(false);
  };

  return (
    <ThemeProvider>
      {verifying ? (
        <LoadingShell />
      ) : (
        <Suspense fallback={<LoadingShell />}>
          {isAuthenticated ? (
            <Dashboard onLogout={handleLogout} />
          ) : (
            <AuthApp onAuthenticated={handleAuthenticated} />
          )}
        </Suspense>
      )}
    </ThemeProvider>
  );
}
