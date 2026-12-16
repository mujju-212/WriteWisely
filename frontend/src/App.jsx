import React, { Suspense, lazy, useEffect, useState } from 'react';
import { ThemeProvider } from './context/ThemeContext';
import {
  clearAllLocalAuthState,
  getStoredUser,
  isInstructorUser,
  sanitizeNextPath,
} from './utils/authRedirect';
import { confirmPilotConsent, getMe } from './services/api';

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

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      errorMessage: error?.message || 'An unexpected rendering error occurred.',
    };
  }

  componentDidCatch(error, info) {
    console.error('WriteWisely UI ErrorBoundary caught error:', error, info);
  }

  handleReload = () => {
    this.setState({ hasError: false, errorMessage: '' });
    window.location.reload();
  };

  handleResetView = () => {
    localStorage.setItem('ww_active_tab', 'dashboard');
    this.setState({ hasError: false, errorMessage: '' });
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }
    return (
      <div
        role="alert"
        style={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '1.5rem',
          background: 'var(--ww-ground, #FAFAFA)',
          color: 'var(--ww-ink, #09090B)',
          fontFamily: 'var(--ww-font-sans, sans-serif)',
        }}
      >
        <div
          style={{
            maxWidth: 440,
            width: '100%',
            padding: '1.75rem',
            borderRadius: 'var(--ww-radius-lg, 14px)',
            background: 'var(--ww-surface, #FFFFFF)',
            border: '1px solid var(--ww-border, #E4E4E7)',
            boxShadow: 'var(--ww-shadow-card, 0 1px 2px rgba(9, 9, 11, 0.04))',
          }}
        >
          <div
            style={{
              fontFamily: 'var(--ww-font-mono, monospace)',
              fontSize: '0.7rem',
              letterSpacing: '0.08em',
              textTransform: 'uppercase',
              color: 'var(--ww-ink-muted, #71717A)',
              marginBottom: '0.5rem',
            }}
          >
            Runtime Recovery
          </div>
          <h2 style={{ margin: '0 0 0.5rem', fontSize: '1.15rem', fontWeight: 700, color: 'var(--ww-ink, #09090B)' }}>
            Something went wrong
          </h2>
          <p style={{ margin: '0 0 1rem', fontSize: '0.86rem', lineHeight: 1.55, color: 'var(--ww-ink-muted, #71717A)' }}>
            WriteWisely hit an unexpected UI error. Your saved drafts and progress are safe.
          </p>
          {this.state.errorMessage && (
            <div
              style={{
                marginBottom: '1.25rem',
                padding: '0.6rem 0.75rem',
                borderRadius: 'var(--ww-radius-sm, 6px)',
                background: 'var(--ww-surface-subtle, #F4F4F5)',
                border: '1px solid var(--ww-border, #E4E4E7)',
                fontFamily: 'var(--ww-font-mono, monospace)',
                fontSize: '0.76rem',
                color: 'var(--ww-ink-secondary, #3F3F46)',
                wordBreak: 'break-word',
              }}
            >
              {this.state.errorMessage}
            </div>
          )}
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.75rem' }}>
            <button
              type="button"
              onClick={this.handleResetView}
              style={{
                padding: '10px 18px',
                borderRadius: 'var(--ww-radius-md, 10px)',
                border: '1px solid var(--ww-border, #E4E4E7)',
                background: 'var(--ww-surface-subtle, #F4F4F5)',
                color: 'var(--ww-ink, #09090B)',
                fontSize: '0.86rem',
                fontWeight: 600,
                cursor: 'pointer',
                fontFamily: 'inherit',
              }}
            >
              Back to Overview
            </button>
            <button
              type="button"
              onClick={this.handleReload}
              style={{
                padding: '10px 18px',
                borderRadius: 'var(--ww-radius-md, 10px)',
                border: 'none',
                background: 'var(--ww-ink, #09090B)',
                color: 'var(--ww-ground, #FAFAFA)',
                fontSize: '0.86rem',
                fontWeight: 600,
                cursor: 'pointer',
                fontFamily: 'inherit',
              }}
            >
              Reload Page
            </button>
          </div>
        </div>
      </div>
    );
  }
}

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(
    () => Boolean(localStorage.getItem('ww_token'))
  );
  const [verifying, setVerifying] = useState(() => Boolean(localStorage.getItem('ww_token')));
  const [needsConsent, setNeedsConsent] = useState(() => Boolean(getStoredUser()?.needs_consent));
  const [ageChecked, setAgeChecked] = useState(false);
  const [consentChecked, setConsentChecked] = useState(false);
  const [consentBusy, setConsentBusy] = useState(false);
  const [consentError, setConsentError] = useState('');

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
          setNeedsConsent(Boolean(res.user.needs_consent));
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
    setNeedsConsent(Boolean(user?.needs_consent));
    setIsAuthenticated(true);
  };

  const handleConfirmConsent = async (e) => {
    e.preventDefault();
    setConsentError('');
    setConsentBusy(true);
    try {
      const res = await confirmPilotConsent({
        age_confirmed_18_plus: ageChecked,
        pilot_consent: consentChecked,
        consent_version: 'pilot_v1',
      });
      if (res?.user) {
        localStorage.setItem('ww_user', JSON.stringify(res.user));
        setNeedsConsent(Boolean(res.user.needs_consent));
      } else {
        setNeedsConsent(false);
      }
    } catch (err) {
      setConsentError(err.message || 'Unable to save consent.');
    } finally {
      setConsentBusy(false);
    }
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
        <ErrorBoundary>
          <Suspense fallback={<LoadingShell />}>
            {isAuthenticated && needsConsent ? (
              <div
                style={{
                  minHeight: '100vh',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  padding: '1.5rem',
                  background: 'var(--ww-ground, #FAFAFA)',
                  fontFamily: 'var(--ww-font-sans, sans-serif)',
                }}
              >
                <form
                  onSubmit={handleConfirmConsent}
                  style={{
                    maxWidth: 460,
                    width: '100%',
                    padding: '1.75rem',
                    borderRadius: 'var(--ww-radius-lg, 14px)',
                    background: 'var(--ww-surface, #FFFFFF)',
                    border: '1px solid var(--ww-border, #E4E4E7)',
                    boxShadow: 'var(--ww-shadow-card, 0 1px 2px rgba(9, 9, 11, 0.04))',
                    color: 'var(--ww-ink, #09090B)',
                  }}
                >
                  <h2 style={{ margin: '0 0 0.5rem', fontSize: '1.15rem', fontWeight: 700, color: 'var(--ww-ink, #09090B)' }}>
                    Confirm Pilot Privacy &amp; 18+ Eligibility
                  </h2>
                  <p style={{ margin: '0 0 1rem', fontSize: '0.86rem', color: 'var(--ww-ink-muted, #71717A)', lineHeight: 1.5 }}>
                    Your account was provisioned by your cohort trainer. Before accessing the Placement Writing Lab, please confirm your eligibility and DPDP privacy notice.
                  </p>
                  {consentError && (
                    <div className="wl-banner wl-banner-warn" style={{ marginBottom: '0.85rem' }}>{consentError}</div>
                  )}
                  <label style={{ display: 'flex', gap: '0.55rem', alignItems: 'flex-start', fontSize: '0.86rem', marginBottom: '0.75rem', cursor: 'pointer', color: 'var(--ww-ink-secondary, #3F3F46)' }}>
                    <input
                      type="checkbox"
                      checked={ageChecked}
                      onChange={(e) => setAgeChecked(e.target.checked)}
                      style={{ marginTop: 3, accentColor: 'var(--ww-ink, #09090B)' }}
                    />
                    <span>I confirm that I am 18 years of age or older.</span>
                  </label>
                  <label style={{ display: 'flex', gap: '0.55rem', alignItems: 'flex-start', fontSize: '0.86rem', marginBottom: '1.25rem', cursor: 'pointer', color: 'var(--ww-ink-secondary, #3F3F46)' }}>
                    <input
                      type="checkbox"
                      checked={consentChecked}
                      onChange={(e) => setConsentChecked(e.target.checked)}
                      style={{ marginTop: 3, accentColor: 'var(--ww-ink, #09090B)' }}
                    />
                    <span>I acknowledge the WriteWisely Placement Lab pilot privacy notice (DPDP Act compliant; drafts are never used for model training and can be exported or deleted anytime).</span>
                  </label>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.75rem' }}>
                    <button
                      type="button"
                      onClick={handleLogout}
                      style={{
                        padding: '10px 18px',
                        borderRadius: 'var(--ww-radius-md, 10px)',
                        border: '1px solid var(--ww-border, #E4E4E7)',
                        background: 'var(--ww-surface-subtle, #F4F4F5)',
                        color: 'var(--ww-ink, #09090B)',
                        fontSize: '0.875rem',
                        fontWeight: 600,
                        cursor: 'pointer',
                        fontFamily: 'inherit',
                      }}
                    >
                      Sign Out
                    </button>
                    <button
                      type="submit"
                      disabled={consentBusy || !ageChecked || !consentChecked}
                      style={{
                        padding: '10px 18px',
                        borderRadius: 'var(--ww-radius-md, 10px)',
                        border: 'none',
                        background: 'var(--ww-ink, #09090B)',
                        color: 'var(--ww-ground, #FAFAFA)',
                        fontSize: '0.875rem',
                        fontWeight: 600,
                        cursor: consentBusy || !ageChecked || !consentChecked ? 'not-allowed' : 'pointer',
                        opacity: consentBusy || !ageChecked || !consentChecked ? 0.45 : 1,
                        fontFamily: 'inherit',
                        transition: 'opacity 0.15s ease',
                      }}
                    >
                      {consentBusy ? 'Saving...' : 'Confirm & Continue'}
                    </button>
                  </div>
                </form>
              </div>
            ) : isAuthenticated ? (
              <Dashboard onLogout={handleLogout} />
            ) : (
              <AuthApp onAuthenticated={handleAuthenticated} />
            )}
          </Suspense>
        </ErrorBoundary>
      )}
    </ThemeProvider>
  );
}
