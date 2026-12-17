import BrandLogo from './components/BrandLogo'
import { useTheme } from './context/ThemeContext'
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  GraduationCap,
  Mail,
  Lock,
  Eye,
  EyeOff,
  User,
  Phone,
  ChevronDown,
  ArrowLeft,
  CheckCircle,
  Circle,
  XCircle,
  AlertCircle,
  ShieldCheck, Sun, Moon,
  KeyRound,
  UserPlus,
  LogIn,
  Send,
  Sparkles,
  BookOpen,
  Layers,
  TrendingUp,
  Award,
  AlertTriangle,
  Lightbulb,
  SkipForward,
  Rocket,
  BarChart2,
  Check,
} from 'lucide-react'

const API_BASE = '/api/auth'

async function postJson(path, payload, token) {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
  })

  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(data.detail || data.message || 'Request failed')
  }
  return data
}

function validateEmail(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
}

function AuthLayout({ children }) {
  const { theme, toggleTheme } = useTheme()
  return (
    <div className="ww-auth-shell">
      {/* Left Precision Showcase Panel */}
      <div className="ww-auth-showcase">
        <div className="ww-auth-showcase-inner flex items-center justify-between">
          <BrandLogo size={38} showBadge />
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontFamily: 'var(--ww-font-mono)', fontSize: '0.68rem', color: 'var(--ww-accent-bright)', background: 'var(--ww-accent-soft)', border: '1px solid var(--ww-accent-border)', padding: '4px 10px', borderRadius: 999, fontWeight: 600 }}>
              v2.0
            </span>
            <button
              type="button"
              onClick={toggleTheme}
              className="ww-topbar-theme-btn"
              title="Toggle light or dark workspace"
            >
              {theme === 'dark' ? <Sun size={14} strokeWidth={1.75} /> : <Moon size={14} strokeWidth={1.75} />}
              {theme === 'dark' ? 'Light' : 'Dark'}
            </button>
          </div>
        </div>

        <div className="ww-auth-showcase-inner" style={{ maxWidth: 460 }}>
          <h1 style={{ fontSize: '2.35rem', fontWeight: 800, letterSpacing: '-0.035em', lineHeight: 1.12, color: 'var(--ww-ink)', marginBottom: 16 }}>
            Workplace writing,<br />
            <span style={{ color: 'var(--ww-ink-muted)' }}>
              measured with precision.
            </span>
          </h1>
          <p style={{ color: 'var(--ww-ink-muted)', fontSize: '0.94rem', lineHeight: 1.62, marginBottom: 26 }}>
            Train on realistic engineering &amp; placement writing simulations with strict hints-only coaching, linked Draft → Revision diffs, and unaided transfer verification.
          </p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {[
              { icon: ShieldCheck, title: 'Unaided Baseline → Transfer', desc: 'Live AI hints disabled on assessments for verifiable gains.' },
              { icon: Layers, title: '5-Dimension Evidence Rubric', desc: 'Purpose, Accuracy, Clarity, Tone & Next Action with quotes.' },
              { icon: TrendingUp, title: 'Verified Feedback Integrity', desc: 'Every draft is rubric-checked or queued for instructor review — never fake scores.' },
            ].map(({ icon: Icon, title, desc }) => (
              <div key={title} className="ww-auth-feat">
                <div style={{ width: 30, height: 30, borderRadius: 8, background: 'var(--ww-accent-soft)', border: '1px solid var(--ww-accent-border)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, marginTop: 1 }}>
                  <Icon style={{ width: 15, height: 15, color: 'var(--ww-accent-bright)' }} />
                </div>
                <div>
                  <div className="ww-auth-feat-title">{title}</div>
                  <div className="ww-auth-feat-desc">{desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div
          className="ww-auth-showcase-inner"
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(3, 1fr)',
            border: '1px solid var(--ww-border)',
            borderRadius: 10,
            background: 'var(--ww-surface)',
            overflow: 'hidden',
          }}
        >
          {[
            { value: '9', label: 'Workplace briefs' },
            { value: '30', label: 'Grammar levels' },
            { value: '5-Axis', label: 'Evidence rubric' },
          ].map((item, idx) => (
            <div
              key={item.label}
              style={{
                padding: '14px 16px',
                borderLeft: idx > 0 ? '1px solid var(--ww-border)' : 'none',
              }}
            >
              <div style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--ww-ink)', letterSpacing: '-0.02em', fontFamily: 'var(--ww-font-mono)' }}>
                {item.value}
              </div>
              <div style={{ fontSize: '0.73rem', color: 'var(--ww-ink-muted)', marginTop: 2 }}>
                {item.label}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Right Precision Form Panel */}
      <div className="ww-auth-form-pane">
        <div className="ww-auth-card">{children}</div>
      </div>
    </div>
  )
}

const WW_PRIMARY = 'var(--ww-ink)'
const WW_PRIMARY_LIGHT = 'var(--ww-accent-soft)'

function StepIndicator({ currentStep }) {
  const steps = [
    { number: 1, label: 'Details', icon: User },
    { number: 2, label: 'Verify', icon: ShieldCheck },
    { number: 3, label: 'Assessment', icon: BarChart2 },
    { number: 4, label: 'Result', icon: Award },
  ]

  return (
    <div className="flex items-center justify-center mb-8">
      {steps.map((step, idx) => {
        const completed = step.number < currentStep
        const current = step.number === currentStep
        const Icon = step.icon
        return (
          <React.Fragment key={step.number}>
            <div className="flex flex-col items-center">
              <div
                style={{
                  width: 34, height: 34, borderRadius: '50%',
                  background: completed || current ? WW_PRIMARY : 'var(--ww-surface-subtle)',
                  color: completed || current ? 'var(--ww-ground)' : 'var(--ww-ink-muted)',
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  boxShadow: current ? `0 0 0 4px ${WW_PRIMARY_LIGHT}` : 'none',
                  transition: 'all 0.3s ease',
                }}
              >
                {completed ? <Check className="w-3.5 h-3.5" /> : <Icon className="w-3.5 h-3.5" />}
              </div>
              <span style={{ fontSize: '0.7rem', marginTop: 4, fontWeight: current ? 700 : 500, color: completed || current ? WW_PRIMARY : 'var(--ww-ink-muted)' }}>
                {step.label}
              </span>
            </div>
            {idx < steps.length - 1 && (
              <div style={{ width: 40, height: 2, background: step.number < currentStep ? WW_PRIMARY : 'var(--ww-border)', marginBottom: 20, transition: 'background 0.3s ease', flexShrink: 0 }} />
            )}
          </React.Fragment>
        )
      })}
    </div>
  )
}

function OtpInput({ value, setValue, disabled }) {
  const inputRefs = useRef([])

  const setDigit = (index, char) => {
    const next = [...value]
    next[index] = char
    setValue(next)
  }

  const handleChange = (index, raw) => {
    const digit = raw.replace(/\D/g, '').slice(-1)
    setDigit(index, digit)
    if (digit && index < 5) {
      inputRefs.current[index + 1]?.focus()
    }
  }

  const handleKeyDown = (index, e) => {
    if (e.key === 'Backspace' && !value[index] && index > 0) {
      setDigit(index - 1, '')
      inputRefs.current[index - 1]?.focus()
    }
  }

  const handlePaste = (e) => {
    e.preventDefault()
    const digits = (e.clipboardData.getData('text') || '').replace(/\D/g, '').slice(0, 6)
    if (!digits) return
    const next = ['', '', '', '', '', '']
    digits.split('').forEach((d, idx) => {
      next[idx] = d
    })
    setValue(next)
    const lastIndex = Math.min(digits.length - 1, 5)
    if (lastIndex >= 0) {
      inputRefs.current[lastIndex]?.focus()
    }
  }

  return (
    <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginBottom: 24 }} onPaste={handlePaste}>
      {value.map((digit, idx) => (
        <input
          key={idx}
          ref={(el) => { inputRefs.current[idx] = el }}
          type="text"
          inputMode="numeric"
          maxLength={1}
          disabled={disabled}
          value={digit}
          onChange={(e) => handleChange(idx, e.target.value)}
          onKeyDown={(e) => handleKeyDown(idx, e)}
          style={{
            width: 48, height: 52, textAlign: 'center', fontSize: '1.4rem',
            fontWeight: 700, color: 'var(--ww-ink)',
            border: `2px solid ${digit ? WW_PRIMARY : 'rgba(148, 163, 184, 0.45)'}`,
            borderRadius: 12, background: digit ? 'var(--ww-accent-soft)' : 'var(--ww-surface-subtle)',
            outline: 'none', transition: 'all 0.2s ease', fontFamily: 'inherit',
          }}
          onFocus={(e) => { e.target.style.boxShadow = `0 0 0 3px ${WW_PRIMARY_LIGHT}`; e.target.style.borderColor = WW_PRIMARY; }}
          onBlur={(e) => { e.target.style.boxShadow = 'none'; e.target.style.borderColor = digit ? WW_PRIMARY : 'rgba(148, 163, 184, 0.45)'; }}
        />
      ))}
    </div>
  )
}

export function LoginPage({ setCurrentPage, setAuthData, onAuthenticated }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [errors, setErrors] = useState({})
  const [isLoading, setIsLoading] = useState(false)
  const [resendingOtp, setResendingOtp] = useState(false)
  const [loginError, setLoginError] = useState('')

  const needsEmailVerification = /verify your email/i.test(loginError)

  const handleRecoverVerification = async () => {
    const cleanEmail = email.trim()
    if (!validateEmail(cleanEmail)) return
    setResendingOtp(true)
    try {
      await postJson('/resend-otp', { email: cleanEmail }).catch(() => null)
      setAuthData?.((prev) => ({ ...prev, email: cleanEmail, password }))
      setCurrentPage('signup-otp')
    } finally {
      setResendingOtp(false)
    }
  }

  const validateLogin = () => {
    const nextErrors = {}
    if (!email || !validateEmail(email)) {
      nextErrors.email = 'Please enter a valid email'
    }
    if (!password) {
      nextErrors.password = 'Password is required'
    }
    setErrors(nextErrors)
    return Object.keys(nextErrors).length === 0
  }

  const onSubmit = async (e) => {
    e.preventDefault()
    setLoginError('')
    if (!validateLogin()) return

    setIsLoading(true)
    try {
      const data = await postJson('/login', { email, password })
      if (!data?.token || !data?.user) {
        throw new Error('Invalid login response')
      }
      if ((data.user.email || '').toLowerCase() !== email.toLowerCase()) {
        throw new Error('Session mismatch detected')
      }

      localStorage.setItem('ww_token', data.token)
      localStorage.setItem('ww_user', JSON.stringify(data.user))
      onAuthenticated?.()
    } catch (error) {
      setLoginError(error.message || 'Incorrect email or password. Please try again.')
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <AuthLayout>
      {/* Mobile logo */}
      <div className="md:hidden flex items-center gap-2 mb-8">
        <BrandLogo size={34} />
      </div>

      <div className="mb-8">
        <h2 style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--ww-ink)', marginBottom: 6 }}>Welcome back</h2>
        <p style={{ fontSize: '0.9rem', color: '#6B7280' }}>Sign in to continue your learning journey</p>
      </div>

      <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
        <div>
          <label style={{ display: 'block', fontSize: '0.875rem', fontWeight: 600, color: '#374151', marginBottom: 6 }}>
            <Mail className="inline w-3.5 h-3.5 mr-1.5" style={{ color: WW_PRIMARY }} />
            Email address
          </label>
          <input
            type="email"
            autoComplete="email"
            placeholder="Enter your email address"
            value={email}
            onChange={(e) => { setEmail(e.target.value); if (errors.email) setErrors((p) => ({ ...p, email: '' })) }}
            style={{
              width: '100%', padding: '12px 16px', borderRadius: 12, fontSize: '0.9rem',
              border: `1.5px solid ${errors.email ? '#FCA5A5' : '#D1D5DB'}`,
              background: errors.email ? 'var(--ww-danger-soft)' : 'var(--ww-surface)', color: 'var(--ww-ink)', outline: 'none',
              transition: 'border-color 0.2s, box-shadow 0.2s',
            }}
            onFocus={(e) => { e.target.style.borderColor = WW_PRIMARY; e.target.style.boxShadow = `0 0 0 3px ${WW_PRIMARY_LIGHT}`; }}
            onBlur={(e) => { e.target.style.boxShadow = 'none'; e.target.style.borderColor = errors.email ? '#FCA5A5' : '#D1D5DB'; }}
          />
          {errors.email && <span style={{ fontSize: '0.75rem', color: '#EF4444', marginTop: 4, display: 'flex', alignItems: 'center', gap: 4 }}><AlertCircle className="w-3 h-3" />{errors.email}</span>}
        </div>

        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
            <label style={{ fontSize: '0.875rem', fontWeight: 600, color: '#374151' }}>
              <Lock className="inline w-3.5 h-3.5 mr-1.5" style={{ color: WW_PRIMARY }} />
              Password
            </label>
            <button type="button" style={{ fontSize: '0.82rem', color: WW_PRIMARY, fontWeight: 600, background: 'none', border: 'none', cursor: 'pointer' }} onClick={() => setCurrentPage('forgot-email')}>
              Forgot password?
            </button>
          </div>
          <div style={{ position: 'relative' }}>
            <input
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => { setPassword(e.target.value); if (errors.password) setErrors((p) => ({ ...p, password: '' })) }}
              style={{
                width: '100%', padding: '12px 48px 12px 16px', borderRadius: 12, fontSize: '0.9rem',
                border: `1.5px solid ${errors.password ? '#FCA5A5' : '#D1D5DB'}`,
                background: errors.password ? 'var(--ww-danger-soft)' : 'var(--ww-surface)', color: 'var(--ww-ink)', outline: 'none',
                transition: 'border-color 0.2s, box-shadow 0.2s',
              }}
              onFocus={(e) => { e.target.style.borderColor = WW_PRIMARY; e.target.style.boxShadow = `0 0 0 3px ${WW_PRIMARY_LIGHT}`; }}
              onBlur={(e) => { e.target.style.boxShadow = 'none'; e.target.style.borderColor = errors.password ? '#FCA5A5' : '#D1D5DB'; }}
            />
            <button type="button" onClick={() => setShowPassword((p) => !p)}
              style={{ position: 'absolute', right: 14, top: '50%', transform: 'translateY(-50%)', background: 'transparent', border: 'none', cursor: 'pointer', color: 'var(--ww-ink-muted)', display: 'flex', padding: 0 }}>
              {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
          {errors.password && <span style={{ fontSize: '0.75rem', color: '#EF4444', marginTop: 4, display: 'flex', alignItems: 'center', gap: 4 }}><AlertCircle className="w-3 h-3" />{errors.password}</span>}
        </div>

        {loginError && (
          <div style={{ background: 'var(--ww-danger-soft)', border: '1px solid var(--ww-danger-border)', borderRadius: 12, padding: '11px 14px', display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <XCircle className="w-4 h-4" style={{ color: 'var(--ww-danger)', flexShrink: 0 }} />
              <span style={{ fontSize: '0.85rem', color: 'var(--ww-danger)' }}>{loginError}</span>
            </div>
            {needsEmailVerification && (
              <button
                type="button"
                disabled={resendingOtp}
                onClick={handleRecoverVerification}
                style={{
                  alignSelf: 'flex-start',
                  padding: '6px 12px',
                  borderRadius: 8,
                  border: '1px solid var(--ww-danger-border)',
                  background: 'var(--ww-surface)',
                  color: 'var(--ww-ink)',
                  fontSize: '0.8rem',
                  fontWeight: 600,
                  cursor: resendingOtp ? 'not-allowed' : 'pointer',
                  fontFamily: 'inherit',
                }}
              >
                {resendingOtp ? 'Sending code...' : 'Enter OTP / Resend verification code →'}
              </button>
            )}
          </div>
        )}

        <button type="submit" disabled={isLoading}
          style={{ width: '100%', padding: '13px', background: 'var(--ww-ink)', color: 'var(--ww-ground)', border: 'none', borderRadius: 12, fontSize: '0.95rem', fontWeight: 700, cursor: isLoading ? 'not-allowed' : 'pointer', opacity: isLoading ? 0.75 : 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8, transition: 'all 0.2s', fontFamily: 'inherit' }}
          onMouseEnter={(e) => { if (!isLoading) e.target.style.background = '#4B4FCC'; }}
          onMouseLeave={(e) => { e.target.style.background = WW_PRIMARY; }}
        >
          {isLoading ? (<><span style={{ width: 16, height: 16, border: '2px solid rgba(255,255,255,0.4)', borderTop: '2px solid #fff', borderRadius: '50%', display: 'inline-block', animation: 'spin 0.7s linear infinite' }} />Signing in...</>) : (<>Sign In <LogIn className="w-4 h-4" /></>)}
        </button>
      </form>

      <div style={{ display: 'flex', alignItems: 'center', gap: 12, margin: '20px 0' }}>
        <div style={{ flex: 1, height: 1, background: '#E5E7EB' }} />
        <span style={{ fontSize: '0.75rem', color: '#9CA3AF' }}>or</span>
        <div style={{ flex: 1, height: 1, background: '#E5E7EB' }} />
      </div>

      <p style={{ textAlign: 'center', fontSize: '0.875rem', color: 'var(--ww-ink-muted)' }}>
        Don't have an account?{' '}
        <button type="button" style={{ color: WW_PRIMARY, fontWeight: 700, background: 'transparent', border: 'none', cursor: 'pointer', marginLeft: 4, padding: 0 }} onClick={() => setCurrentPage('signup-details')}>
          Create one now
        </button>
      </p>

      <div style={{ marginTop: 14, paddingTop: 14, borderTop: '1px solid var(--ww-border)', textAlign: 'center' }}>
        <p style={{ fontSize: '0.8rem', color: 'var(--ww-ink-muted)', margin: 0 }}>
          Invited by a cohort trainer?{' '}
          <button
            type="button"
            style={{ color: WW_PRIMARY, fontWeight: 600, background: 'transparent', border: 'none', cursor: 'pointer', padding: 0, textDecoration: 'underline' }}
            onClick={() => {
              if (email.trim()) setAuthData?.((prev) => ({ ...prev, email: email.trim() }))
              setCurrentPage('setup-account')
            }}
          >
            Have an invite / setup code?
          </button>
        </p>
      </div>
    </AuthLayout>
  )
}

export function ForgotEmailPage({ setCurrentPage, authData, setAuthData }) {
  const [email, setEmail] = useState(authData.email || '')
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(false)

  const handleSend = async () => {
    setError('')
    if (!validateEmail(email)) {
      setError('Please enter a valid email address')
      return
    }

    setIsLoading(true)
    try {
      await postJson('/forgot-password', { email })
      setAuthData((prev) => ({ ...prev, email }))
      setCurrentPage('forgot-otp')
    } catch (e) {
      setError(e.message || 'Unable to send reset code')
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <AuthLayout>
      <button
        type="button"
        className="flex items-center gap-2 mb-8 cursor-pointer bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink-secondary)] transition-all duration-200"
        onClick={() => setCurrentPage('login')}
      >
        <ArrowLeft className="w-4.5 h-4.5" />
        <span className="text-sm">Back to Login</span>
      </button>

      <div className="w-14 h-14 bg-[var(--ww-accent-soft)] rounded-2xl flex items-center justify-center mx-auto mb-6">
        <Mail className="w-7 h-7 text-[var(--ww-ink)]" />
      </div>

      <h2 className="text-2xl font-bold text-[var(--ww-ink)] text-center mb-2">Forgot your password?</h2>
      <p className="text-center text-[var(--ww-ink-muted)] text-sm mb-8">
        No worries! Enter your email address and we'll send you a reset code.
      </p>

      <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">Email address</label>
      <input
        type="email"
        placeholder="Enter your registered email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        className="w-full px-4 py-3 rounded-xl border border-[var(--ww-border-strong)] bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition-all duration-200"
      />

      {error && <p className="mt-2 text-xs text-red-500">{error}</p>}

      <button
        type="button"
        disabled={isLoading}
        onClick={handleSend}
        className="w-full mt-6 py-3 px-6 db-btn-primary font-semibold text-sm rounded-xl transition-all duration-200 flex items-center justify-center gap-2 disabled:opacity-70 disabled:cursor-not-allowed"
      >
        {isLoading ? (
          <>
            <span className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
            Sending...
          </>
        ) : (
          <>
            Send Reset Code
            <Send className="w-4 h-4" />
          </>
        )}
      </button>
    </AuthLayout>
  )
}

function OtpPageBase({
  title,
  subtitle,
  email,
  backTarget,
  verifyLabel,
  onVerify,
  onResend,
  setCurrentPage,
  currentStep,
}) {
  const [otp, setOtp] = useState(['', '', '', '', '', ''])
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [countdown, setCountdown] = useState(30)
  const [canResend, setCanResend] = useState(false)
  const [resendCount, setResendCount] = useState(0)

  useEffect(() => {
    if (canResend) return undefined
    const timer = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          clearInterval(timer)
          setCanResend(true)
          return 0
        }
        return prev - 1
      })
    }, 1000)

    return () => clearInterval(timer)
  }, [canResend])

  const submit = async () => {
    const joined = otp.join('')
    setError('')

    if (joined.length < 6) {
      setError('Please enter the complete 6-digit code')
      return
    }

    setIsLoading(true)
    try {
      await onVerify(joined)
    } catch (e) {
      setError(e.message || 'Invalid code')
    } finally {
      setIsLoading(false)
    }
  }

  const resend = async () => {
    if (!canResend || resendCount >= 3) return
    setError('')
    try {
      await onResend()
      setCountdown(30)
      setCanResend(false)
      setResendCount((prev) => prev + 1)
    } catch (e) {
      setError(e.message || 'Failed to resend code')
    }
  }

  return (
    <AuthLayout>
      {currentStep ? <StepIndicator currentStep={currentStep} /> : null}

      <button
        type="button"
        className="flex items-center gap-2 mb-8 cursor-pointer bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink-secondary)] transition-all duration-200"
        onClick={() => setCurrentPage(backTarget)}
      >
        <ArrowLeft className="w-4.5 h-4.5" />
        <span className="text-sm">Back</span>
      </button>

      <div className="w-14 h-14 bg-[var(--ww-accent-soft)] rounded-2xl flex items-center justify-center mx-auto mb-6">
        <Mail className="w-7 h-7 text-[var(--ww-ink)]" />
      </div>

      <h2 className="text-2xl font-bold text-[var(--ww-ink)] text-center mb-2">{title}</h2>
      <p className="text-center text-[var(--ww-ink-muted)] text-sm mb-2">{subtitle}</p>
      <p className="text-center text-sm text-[var(--ww-ink-muted)] mb-6">
        <span className="font-semibold text-[var(--ww-ink)]">{email}</span>
      </p>

      <OtpInput value={otp} setValue={setOtp} disabled={isLoading} />

      <div className="text-center text-sm mb-6">
        {!canResend && (
          <p className="text-slate-400">
            Resend code in <span className="text-[var(--ww-ink-muted)] font-medium">{countdown}s</span>
          </p>
        )}
        {canResend && resendCount < 3 && (
          <p className="text-[var(--ww-ink-muted)]">
            Didn't receive it?{' '}
            <button
              type="button"
              className="bg-transparent border-0 p-0 text-[var(--ww-ink)] font-semibold hover:opacity-80 transition-all duration-200 cursor-pointer"
              onClick={resend}
            >
              Resend Code
            </button>
          </p>
        )}
        {resendCount >= 3 && (
          <p className="text-red-500 text-xs">Too many attempts. Please try again in 10 minutes.</p>
        )}
      </div>

      {error && (
        <div
          role="alert"
          style={{
            background: 'var(--ww-danger-soft)',
            border: '1px solid var(--ww-danger-border)',
            color: 'var(--ww-danger)',
            borderRadius: 12,
            padding: '10px 12px',
            marginBottom: 16,
            textAlign: 'center',
            fontSize: '0.85rem',
          }}
        >
          {error}
        </div>
      )}

      <button
        type="button"
        disabled={isLoading || otp.join('').length < 6}
        onClick={submit}
        className="w-full py-3 px-6 db-btn-primary font-semibold text-sm rounded-xl transition-all duration-200 flex items-center justify-center gap-2 disabled:opacity-70 disabled:cursor-not-allowed"
      >
        {isLoading ? (
          <>
            <span className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
            Verifying...
          </>
        ) : (
          <>
            {verifyLabel}
            <ShieldCheck className="w-4 h-4" />
          </>
        )}
      </button>
    </AuthLayout>
  )
}

export function ForgotOtpPage({ setCurrentPage, authData, setAuthData }) {
  return (
    <OtpPageBase
      title="Check your email"
      subtitle="We sent a 6-digit code to"
      email={authData.email}
      backTarget="forgot-email"
      verifyLabel="Verify Code"
      setCurrentPage={setCurrentPage}
      onVerify={async (otp) => {
        await postJson('/verify-reset-otp', { email: authData.email, otp })
        setAuthData((prev) => ({ ...prev, otp }))
        setCurrentPage('forgot-password')
      }}
      onResend={async () => {
        await postJson('/forgot-password', { email: authData.email })
      }}
    />
  )
}

export function ForgotNewPasswordPage({ setCurrentPage, authData }) {
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [showPass, setShowPass] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [errors, setErrors] = useState({})
  const [isLoading, setIsLoading] = useState(false)

  const rules = {
    length: password.length >= 8,
    number: /\d/.test(password),
    capital: /[A-Z]/.test(password),
  }

  const reset = async () => {
    const nextErrors = {}
    if (!rules.length || !rules.number || !rules.capital) {
      nextErrors.password = 'Password does not meet all requirements'
    }
    if (password !== confirm) {
      nextErrors.confirm = 'Passwords do not match'
    }
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length) return

    setIsLoading(true)
    try {
      await postJson('/reset-password', {
        email: authData.email,
        otp: authData.otp,
        new_password: password,
      })
      setCurrentPage('forgot-success')
    } catch (e) {
      setErrors({ password: e.message || 'Unable to reset password' })
    } finally {
      setIsLoading(false)
    }
  }

  const Rule = ({ active, text }) => (
    <div className="flex items-center gap-2">
      {active ? (
        <CheckCircle className="w-3.5 h-3.5 text-green-600" />
      ) : (
        <Circle className="w-3.5 h-3.5 text-slate-300" />
      )}
      <span className={`text-xs ${active ? 'text-green-600' : 'text-slate-400'}`}>{text}</span>
    </div>
  )

  return (
    <AuthLayout>
      <button
        type="button"
        className="flex items-center gap-2 mb-8 cursor-pointer bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink-secondary)] transition-all duration-200"
        onClick={() => setCurrentPage('forgot-otp')}
      >
        <ArrowLeft className="w-4.5 h-4.5" />
        <span className="text-sm">Back</span>
      </button>

      <div className="w-14 h-14 bg-[var(--ww-accent-soft)] rounded-2xl flex items-center justify-center mx-auto mb-6">
        <ShieldCheck className="w-7 h-7 text-[var(--ww-ink)]" />
      </div>

      <h2 className="text-2xl font-bold text-[var(--ww-ink)] text-center mb-2">Create new password</h2>
      <p className="text-center text-[var(--ww-ink-muted)] text-sm mb-8">
        Your new password must be different from your previous password
      </p>

      <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">New Password</label>
      <div className="relative">
        <input
          type={showPass ? 'text' : 'password'}
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Enter new password"
          className="w-full px-4 py-3 pr-12 rounded-xl border border-[var(--ww-border-strong)] bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition-all duration-200"
        />
        <button
          type="button"
          className="absolute right-3 top-3 bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink)] transition-all duration-200 cursor-pointer"
          onClick={() => setShowPass((p) => !p)}
        >
          {showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      </div>

      <div className="flex flex-col gap-1.5 mt-2 mb-3">
        <Rule active={rules.length} text="At least 8 characters" />
        <Rule active={rules.number} text="At least one number" />
        <Rule active={rules.capital} text="At least one capital letter" />
      </div>

      <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">Confirm Password</label>
      <div className="relative">
        <input
          type={showConfirm ? 'text' : 'password'}
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          placeholder="Confirm new password"
          className="w-full px-4 py-3 pr-12 rounded-xl border border-[var(--ww-border-strong)] bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition-all duration-200"
        />
        <button
          type="button"
          className="absolute right-3 top-3 bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink)] transition-all duration-200 cursor-pointer"
          onClick={() => setShowConfirm((p) => !p)}
        >
          {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      </div>

      {errors.confirm && <p className="text-red-500 text-xs mt-1">{errors.confirm}</p>}
      {errors.password && <p className="text-red-500 text-xs mt-1">{errors.password}</p>}

      <button
        type="button"
        disabled={isLoading || !rules.length || !rules.number || !rules.capital || password !== confirm}
        onClick={reset}
        className="w-full mt-6 py-3 px-6 db-btn-primary font-semibold text-sm rounded-xl transition-all duration-200 flex items-center justify-center gap-2 disabled:opacity-70 disabled:cursor-not-allowed"
      >
        {isLoading ? (
          <>
            <span className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
            Resetting...
          </>
        ) : (
          <>
            Reset Password
            <KeyRound className="w-4 h-4" />
          </>
        )}
      </button>
    </AuthLayout>
  )
}

export function ForgotSuccessPage({ setCurrentPage }) {
  return (
    <AuthLayout>
      <div className="w-20 h-20 bg-green-50 rounded-full flex items-center justify-center mx-auto mb-6">
        <CheckCircle className="w-10 h-10 text-green-600" />
      </div>
      <h2 className="text-2xl font-bold text-[var(--ww-ink)] text-center mb-3">Password Reset Successfully!</h2>
      <p className="text-center text-[var(--ww-ink-muted)] text-sm mb-8">
        Your password has been updated. You can now sign in with your new password.
      </p>
      <button
        type="button"
        onClick={() => setCurrentPage('login')}
        className="w-full py-3 px-6 db-btn-primary font-semibold text-sm rounded-xl transition-all duration-200 flex items-center justify-center gap-2"
      >
        Go to Login
        <LogIn className="w-4 h-4" />
      </button>
    </AuthLayout>
  )
}

function SignupTextInput({ label, value, onValue, icon: Icon, type = 'text', placeholder, error, right, autoComplete }) {
  return (
    <div>
      {label ? <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">{label}</label> : null}
      <div className="relative">
        <Icon className="w-4 h-4 text-slate-400 absolute left-3 top-3.5" />
        <input
          type={type}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onValue(e.target.value)}
          placeholder={placeholder}
          className={`w-full pl-10 ${right ? 'pr-12' : 'pr-4'} py-3 rounded-xl border bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm placeholder:text-[var(--ww-ink-muted)] focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition-all duration-200 ${
            error ? 'border-red-400 bg-[var(--ww-danger-soft)]' : 'border-[var(--ww-border-strong)]'
          }`}
        />
        {right}
      </div>
      {error && <p className="text-red-500 text-xs mt-1">{error}</p>}
    </div>
  )
}

export function SignupDetailsPage({ setCurrentPage, setAuthData }) {
  const [formData, setFormData] = useState({
    name: '',
    email: '',
    phone: '',
    password: '',
    confirm: '',
    role: '',
    cohort_id: '',
    instructor_invite_code: '',
  })
  const [showPass, setShowPass] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [errors, setErrors] = useState({})
  const [isLoading, setIsLoading] = useState(false)
  const [ageConfirmed18, setAgeConfirmed18] = useState(false)
  const [pilotConsent, setPilotConsent] = useState(false)

  const rules = {
    length: formData.password.length >= 8,
    number: /\d/.test(formData.password),
    capital: /[A-Z]/.test(formData.password),
  }

  const validateDetails = () => {
    const newErrors = {}

    if (!formData.name || formData.name.trim().length < 2) {
      newErrors.name = 'Please enter your full name'
    }

    if (!formData.email || !validateEmail(formData.email)) {
      newErrors.email = 'Please enter a valid email address'
    }

    if (formData.phone && formData.phone.length < 8) {
      newErrors.phone = 'Please enter a valid phone number'
    }

    if (!formData.password || formData.password.length < 8) {
      newErrors.password = 'Password must be at least 8 characters'
    } else if (!/\d/.test(formData.password)) {
      newErrors.password = 'Password must contain at least one number'
    } else if (!/[A-Z]/.test(formData.password)) {
      newErrors.password = 'Password must contain at least one capital letter'
    }

    if (formData.password !== formData.confirm) {
      newErrors.confirm = 'Passwords do not match'
    }

    if (!formData.role) {
      newErrors.role = 'Please select your role'
    }
    if (!ageConfirmed18 || !pilotConsent) {
      newErrors.submit = 'Please confirm you are 18+ and accept the pilot privacy notice.'
    }

    setErrors(newErrors)
    return Object.keys(newErrors).length === 0
  }

  const submit = async () => {
    if (!validateDetails()) return

    setIsLoading(true)
    try {
      const payload = {
        name: formData.name.trim(),
        email: formData.email.trim(),
        phone: formData.phone.trim(),
        password: formData.password,
        role: formData.role,
        age_confirmed_18_plus: ageConfirmed18,
        pilot_consent: pilotConsent,
      }
      if (formData.cohort_id.trim()) {
        payload.cohort_id = formData.cohort_id.trim()
      }
      if (formData.role === 'teacher' && formData.instructor_invite_code.trim()) {
        payload.instructor_invite_code = formData.instructor_invite_code.trim()
      }

      await postJson('/signup', payload)

      setAuthData((prev) => ({
        ...prev,
        name: formData.name.trim(),
        email: formData.email.trim(),
        phone: formData.phone.trim(),
        password: formData.password,
        role: formData.role,
        cohort_id: formData.cohort_id.trim(),
      }))
      setCurrentPage('signup-otp')
    } catch (e) {
      setErrors((prev) => ({ ...prev, submit: e.message || 'Unable to create account' }))
    } finally {
      setIsLoading(false)
    }
  }

  const onChange = (key, value) => {
    setFormData((prev) => ({ ...prev, [key]: value }))
    if (errors[key]) {
      setErrors((prev) => ({ ...prev, [key]: '' }))
    }
  }

  return (
    <AuthLayout>
      <StepIndicator currentStep={1} />
      <h2 className="text-2xl font-bold text-[var(--ww-ink)] mb-1">Create your account</h2>
      <p className="text-sm text-[var(--ww-ink-muted)] mb-6">Start your grammar learning journey</p>

      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
        className="flex flex-col gap-4"
      >
        <SignupTextInput
          label="Full Name"
          value={formData.name}
          onValue={(v) => onChange('name', v)}
          icon={User}
          placeholder="Enter your full name"
          error={errors.name}
        />

        <SignupTextInput
          label="Email Address"
          type="email"
          value={formData.email}
          onValue={(v) => onChange('email', v)}
          icon={Mail}
          placeholder="Enter your email address"
          error={errors.email}
        />

        <div>
          <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">
            Phone Number <span className="text-slate-400 text-xs">(optional)</span>
          </label>
          <SignupTextInput
            label=""
            value={formData.phone}
            onValue={(v) => onChange('phone', v)}
            icon={Phone}
            placeholder="+91 98765 43210"
            error={errors.phone}
          />
        </div>

        <SignupTextInput
          label="Password"
          value={formData.password}
          onValue={(v) => onChange('password', v)}
          icon={Lock}
          type={showPass ? 'text' : 'password'}
          autoComplete="new-password"
          placeholder="Create a strong password"
          error={errors.password}
          right={
            <button
              type="button"
              className="absolute right-3 top-3 bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink)] transition-all duration-200"
              onClick={() => setShowPass((p) => !p)}
            >
              {showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          }
        />

        <div className="flex flex-col gap-1.5 mt-[-4px] mb-1">
          <div className="flex items-center gap-2">
            {rules.length ? <CheckCircle className="w-3.5 h-3.5 text-green-600" /> : <Circle className="w-3.5 h-3.5 text-slate-300" />}
            <span className={`text-xs ${rules.length ? 'text-green-600' : 'text-slate-400'}`}>At least 8 characters</span>
          </div>
          <div className="flex items-center gap-2">
            {rules.number ? <CheckCircle className="w-3.5 h-3.5 text-green-600" /> : <Circle className="w-3.5 h-3.5 text-slate-300" />}
            <span className={`text-xs ${rules.number ? 'text-green-600' : 'text-slate-400'}`}>At least one number</span>
          </div>
          <div className="flex items-center gap-2">
            {rules.capital ? <CheckCircle className="w-3.5 h-3.5 text-green-600" /> : <Circle className="w-3.5 h-3.5 text-slate-300" />}
            <span className={`text-xs ${rules.capital ? 'text-green-600' : 'text-slate-400'}`}>At least one capital letter</span>
          </div>
        </div>

        <SignupTextInput
          label="Confirm Password"
          value={formData.confirm}
          onValue={(v) => onChange('confirm', v)}
          icon={Lock}
          type={showConfirm ? 'text' : 'password'}
          autoComplete="new-password"
          placeholder="Confirm your password"
          error={errors.confirm}
          right={
            <button
              type="button"
              className="absolute right-3 top-3 bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink)] transition-all duration-200"
              onClick={() => setShowConfirm((p) => !p)}
            >
              {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          }
        />

        <div>
          <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">Role / Occupation</label>
          <div className="relative">
            <select
              value={formData.role}
              onChange={(e) => onChange('role', e.target.value)}
              className={`w-full px-4 py-3 rounded-xl border bg-[var(--ww-surface)] text-sm appearance-none focus:outline-none focus:ring-2 focus:ring-blue-500 transition-all duration-200 ${
                formData.role ? 'text-[var(--ww-ink)] border-[var(--ww-border-strong)]' : 'text-[var(--ww-ink-muted)] border-[var(--ww-border-strong)]'
              } ${errors.role ? 'border-red-400 bg-[var(--ww-danger-soft)]' : ''}`}
            >
              <option value="" disabled>
                What describes you best?
              </option>
              <option value="student">🎓 Student</option>
              <option value="professional">💼 Professional</option>
              <option value="writer">✍️ Writer</option>
              <option value="teacher">👨‍🏫 Teacher</option>
              <option value="other">👤 Other</option>
            </select>
            <ChevronDown className="w-4 h-4 text-slate-400 absolute right-3 top-3.5 pointer-events-none" />
          </div>
          {errors.role && <p className="text-red-500 text-xs mt-1">{errors.role}</p>}
        </div>

        <div>
          <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">
            Cohort Code <span className="text-slate-400 text-xs">(optional)</span>
          </label>
          <SignupTextInput
            label=""
            value={formData.cohort_id}
            onValue={(v) => onChange('cohort_id', v)}
            icon={Layers}
            placeholder="e.g. hkbk-2026 (optional)"
            error={errors.cohort_id}
          />
        </div>

        {formData.role === 'teacher' && (
          <div>
            <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">
              Instructor Invite Code <span className="text-slate-400 text-xs">(required for Instructor Console)</span>
            </label>
            <SignupTextInput
              label=""
              value={formData.instructor_invite_code}
              onValue={(v) => onChange('instructor_invite_code', v)}
              icon={ShieldCheck}
              placeholder="Enter cohort trainer invite code"
              error={errors.instructor_invite_code}
            />
          </div>
        )}

        {errors.submit && (
          <div
            role="alert"
            style={{
              background: 'var(--ww-danger-soft)',
              border: '1px solid var(--ww-danger-border)',
              color: 'var(--ww-danger)',
              borderRadius: 10,
              padding: '10px 12px',
              fontSize: '0.82rem',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <AlertCircle className="w-4 h-4 flex-shrink-0" />
            <span>{errors.submit}</span>
          </div>
        )}

        
            <div className="space-y-2.5 pt-2 pb-1 text-xs text-[var(--ww-ink-muted)]">
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={ageConfirmed18}
                  onChange={(e) => setAgeConfirmed18(e.target.checked)}
                  className="mt-0.5 rounded border-slate-300"
                  required
                />
                <span>I confirm I am <strong>18 years of age or older</strong> (adult-only pilot).</span>
              </label>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={pilotConsent}
                  onChange={(e) => setPilotConsent(e.target.checked)}
                  className="mt-0.5 rounded border-slate-300"
                  required
                />
                <span>I acknowledge the pilot privacy notice (my drafts are not used for model training and can be deleted anytime).</span>
              </label>
            </div>
            <button
          type="submit"
          disabled={isLoading}
          className="w-full py-3 px-6 db-btn-primary font-semibold text-sm rounded-xl transition-all duration-200 flex items-center justify-center gap-2 disabled:opacity-70 disabled:cursor-not-allowed"
        >
          {isLoading ? (
            <>
              <span className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
              Creating...
            </>
          ) : (
            <>
              Create Account
              <UserPlus className="w-4 h-4" />
            </>
          )}
        </button>

        <p className="text-center text-sm text-[var(--ww-ink-muted)]">
          Already have an account?{' '}
          <button
            type="button"
            className="bg-transparent border-0 p-0 text-[var(--ww-ink)] font-semibold hover:opacity-80 transition-all duration-200"
            onClick={() => setCurrentPage('login')}
          >
            Sign in here
          </button>
        </p>
      </form>
    </AuthLayout>
  )
}

export function SignupOtpPage({ setCurrentPage, authData, setAuthData, onAuthenticated }) {
  return (
    <OtpPageBase
      title="Verify your email"
      subtitle="We sent a 6-digit code to"
      email={authData.email}
      backTarget="signup-details"
      verifyLabel="Verify & Continue"
      setCurrentPage={setCurrentPage}
      currentStep={2}
      onVerify={async (otp) => {
        const data = await postJson('/verify-otp', { email: authData.email, otp })
        if (data?.token) {
          localStorage.setItem('ww_token', data.token)
        }
        if (data?.user) {
          localStorage.setItem('ww_user', JSON.stringify(data.user))
        }
        setAuthData((prev) => ({ ...prev, otp }))
        const role = String(data?.user?.role || '').toLowerCase()
        if (data?.user?.is_instructor || role === 'teacher' || role === 'instructor' || role === 'admin') {
          onAuthenticated?.()
          return
        }
        setCurrentPage('signup-quiz')
      }}
      onResend={async () => {
        await postJson('/resend-otp', { email: authData.email })
      }}
    />
  )
}

export function AssessmentQuizPage({ setCurrentPage, setAuthData }) {
  const [currentQuestion, setCurrentQuestion] = useState(0)
  const [answers, setAnswers] = useState([])
  const [selected, setSelected] = useState(null)
  const [isAnimating, setIsAnimating] = useState(false)

  const questions = useMemo(
    () => [
      { id: 1, difficulty: 'easy', category: 'spelling', question: 'Which word is spelled correctly?', options: ['recieve', 'receive', 'receve', 'recive'], correct: 1, weakness: 'spelling' },
      { id: 2, difficulty: 'easy', category: 'grammar', question: 'Choose the correct sentence:', options: ["She don't like coffee", "She doesn't likes coffee", "She doesn't like coffee", 'She not like coffee'], correct: 2, weakness: 'subject_verb' },
      { id: 3, difficulty: 'easy', category: 'punctuation', question: 'Which is correctly punctuated?', options: ['I love cats, dogs and birds.', 'I love cats, dogs, and birds.', 'I love cats dogs, and birds.', 'I love, cats, dogs, and birds.'], correct: 1, weakness: 'punctuation' },
      { id: 4, difficulty: 'easy', category: 'apostrophe', question: "The book belongs to Sarah. Choose the correct form:", options: ["Sarahs book", "Sarah's book", "Sarahs' book", "Sarahs's book"], correct: 1, weakness: 'punctuation' },
      { id: 5, difficulty: 'medium', category: 'homophones', question: "Fill in the blank: '___ going to ___ house over there.'", options: ['Their, they\'re', "They're, their", 'There, their', 'Their, there'], correct: 1, weakness: 'homophones' },
      { id: 6, difficulty: 'medium', category: 'subject_verb', question: 'Which sentence is grammatically correct?', options: ['The team of players are ready.', 'The team of players is ready.', 'The team of players were ready.', 'The team of players am ready.'], correct: 1, weakness: 'subject_verb' },
      { id: 7, difficulty: 'medium', category: 'sentence_structure', question: 'Which is a complete sentence?', options: ['Running through the park every day.', 'Because it was raining outside.', 'She runs through the park daily.', 'The big old park near the school.'], correct: 2, weakness: 'sentence_structure' },
      { id: 8, difficulty: 'medium', category: 'tense', question: "Choose the correct tense: 'Yesterday I ___ to the market and ___ fresh vegetables.'", options: ['go, buy', 'went, bought', 'gone, buyed', 'go, bought'], correct: 1, weakness: 'tenses' },
      { id: 9, difficulty: 'hard', category: 'formal_writing', question: 'Which is the correct opening for a formal email to your manager?', options: ["Hey boss! Can't make it tmrw 😷", "Hi, I won't be coming tomorrow.", 'I am writing to inform you that I will be unable to attend tomorrow.', "Just letting you know I'm sick."], correct: 2, weakness: 'formal_writing' },
      { id: 10, difficulty: 'hard', category: 'advanced_grammar', question: "Identify the error: 'Neither of the students have submitted their assignment.'", options: ['"students" should be "student"', '"have" should be "has"', '"their" should be "his"', 'No error in the sentence'], correct: 1, weakness: 'advanced_grammar' },
    ],
    []
  )

  const levelMessages = {
    1: "Let's start from the foundations! You'll be surprised how fast you improve.",
    2: "Good start! You know the basics. Let's strengthen your grammar and punctuation.",
    3: 'Solid foundation! Time to tackle the trickier grammar rules.',
    4: "Impressive! Let's polish your writing to a professional level.",
    5: 'Excellent! You have strong grammar skills. Let\'s perfect your writing style.',
  }

  const current = questions[currentQuestion]

  const categoryLabel = (category) => {
    const map = {
      spelling: 'SPELLING',
      grammar: 'GRAMMAR',
      subject_verb: 'GRAMMAR',
      punctuation: 'PUNCTUATION',
      apostrophe: 'PUNCTUATION',
      homophones: 'WORD USAGE',
      sentence_structure: 'SENTENCE STRUCTURE',
      tense: 'VERB TENSES',
      formal_writing: 'FORMAL WRITING',
      advanced_grammar: 'ADVANCED GRAMMAR',
    }
    return map[category] || String(category || '').toUpperCase()
  }

  const calculateResult = (finalAnswers) => {
    const score = finalAnswers.filter((a) => a.correct).length

    const wrongCategories = finalAnswers.filter((a) => !a.correct).map((a) => a.weakness)
    const weaknesses = [...new Set(wrongCategories)]

    const correctCategories = finalAnswers
      .filter((a) => a.correct)
      .map((a) => questions.find((q) => q.id === a.questionId)?.category)
      .filter(Boolean)

    const strengths = [...new Set(correctCategories)].filter((s) => !weaknesses.includes(s))

    let level = 1
    let levelLabel = 'Beginner'
    if (score <= 3) {
      level = 1
      levelLabel = 'Beginner'
    } else if (score <= 5) {
      level = 2
      levelLabel = 'Elementary'
    } else if (score <= 7) {
      level = 3
      levelLabel = 'Intermediate'
    } else if (score <= 9) {
      level = 4
      levelLabel = 'Upper Intermediate'
    } else {
      level = 5
      levelLabel = 'Advanced'
    }

    setAuthData((prev) => ({
      ...prev,
      score,
      level,
      levelLabel,
      strengths,
      weaknesses,
      quizAnswers: finalAnswers,
      levelMessage: levelMessages[level],
      skipped: false,
    }))

    setCurrentPage('signup-result')
  }

  const selectOption = (index) => {
    if (selected !== null || isAnimating) return

    setSelected(index)
    setTimeout(() => {
      const picked = {
        questionId: current.id,
        selected: index,
        correct: index === current.correct,
        weakness: current.weakness,
      }
      const nextAnswers = [...answers, picked]

      setAnswers(nextAnswers)
      setSelected(null)
      setIsAnimating(true)

      setTimeout(() => {
        if (currentQuestion < 9) {
          setCurrentQuestion((prev) => prev + 1)
          setIsAnimating(false)
        } else {
          calculateResult(nextAnswers)
        }
      }, 300)
    }, 600)
  }

  const progress = `${((currentQuestion + 1) / 10) * 100}%`
  const letters = ['A', 'B', 'C', 'D']

  return (
    <AuthLayout>
      <StepIndicator currentStep={3} />

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <div>
          <h2 style={{ fontSize: '1.4rem', fontWeight: 800, color: 'var(--ww-ink)', margin: 0 }}>Writing Assessment</h2>
          <p style={{ fontSize: '0.82rem', color: '#6B7280', margin: '2px 0 0' }}>Help us personalise your learning path</p>
        </div>
        <button type="button"
          style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.8rem', color: '#9CA3AF', background: 'none', border: 'none', cursor: 'pointer' }}
          onClick={() => { setAuthData((prev) => ({ ...prev, level: 1, levelLabel: 'Beginner', score: 0, strengths: [], weaknesses: [], skipped: true })); setCurrentPage('signup-result'); }}
        >
          Skip <SkipForward className="w-3.5 h-3.5" />
        </button>
      </div>

      <div style={{ opacity: isAnimating ? 0 : 1, transition: 'opacity 0.3s ease', background: 'var(--ww-surface)', borderRadius: 16, border: '1.5px solid var(--ww-border)', padding: '1.75rem', boxShadow: 'var(--ww-shadow-card)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <p style={{ fontSize: '0.82rem', color: '#6B7280' }}>
            Question <strong style={{ color: WW_PRIMARY }}>{currentQuestion + 1}</strong> / 10
          </p>
          <span style={{
            fontSize: '0.72rem', fontWeight: 700, padding: '3px 10px', borderRadius: 999, textTransform: 'capitalize',
            background: current.difficulty === 'easy' ? '#F0FDF4' : current.difficulty === 'medium' ? '#FFF7ED' : '#FFF1F2',
            color: current.difficulty === 'easy' ? '#16A34A' : current.difficulty === 'medium' ? '#EA580C' : '#DC2626',
          }}>{current.difficulty}</span>
        </div>

        <div style={{ width: '100%', height: 6, background: 'var(--ww-surface-subtle)', borderRadius: 999, marginBottom: 24, overflow: 'hidden' }}>
          <div style={{ height: '100%', width: progress, background: WW_PRIMARY, borderRadius: 999, transition: 'width 0.5s ease' }} />
        </div>

        <p style={{ fontSize: '0.72rem', fontWeight: 700, letterSpacing: '0.08em', color: WW_PRIMARY, textTransform: 'uppercase', marginBottom: 8 }}>{categoryLabel(current.category)}</p>
        <h3 style={{ fontSize: '1.05rem', fontWeight: 600, color: 'var(--ww-ink)', lineHeight: 1.5, marginBottom: 20 }}>{current.question}</h3>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {current.options.map((option, index) => {
            const active = selected === index
            return (
              <button key={option} type="button" onClick={() => selectOption(index)}
                style={{
                  width: '100%', textAlign: 'left', padding: '13px 18px', borderRadius: 12,
                  border: `2px solid ${active ? WW_PRIMARY : 'var(--ww-border)'}`,
                  background: active ? WW_PRIMARY_LIGHT : 'var(--ww-surface-elevated)',
                  color: 'var(--ww-ink)',
                  fontWeight: active ? 600 : 400, cursor: 'pointer',
                  display: 'flex', alignItems: 'center', gap: 14,
                  transition: 'all 0.18s ease', fontFamily: 'inherit', fontSize: '0.9rem',
                }}
                onMouseEnter={(e) => { if (!active) { e.currentTarget.style.borderColor = WW_PRIMARY; e.currentTarget.style.background = WW_PRIMARY_LIGHT; } }}
                onMouseLeave={(e) => { if (!active) { e.currentTarget.style.borderColor = 'var(--ww-border)'; e.currentTarget.style.background = 'var(--ww-surface-elevated)'; } }}
              >
                <div style={{ width: 28, height: 28, borderRadius: '50%', background: active ? WW_PRIMARY : 'var(--ww-surface-subtle)', color: active ? 'var(--ww-ground)' : 'var(--ww-ink-muted)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '0.75rem', fontWeight: 700, flexShrink: 0 }}>
                  {letters[index]}
                </div>
                <span style={{ flex: 1 }}>{option}</span>
              </button>
            )
          })}
        </div>
      </div>
    </AuthLayout>
  )
}

export function SignupResultPage({ authData, setAuthData, onAuthenticated }) {
  const levelMessages = {
    1: "Let's start from the foundations! You'll be surprised how fast you improve.",
    2: "Good start! You know the basics. Let's strengthen your grammar and punctuation.",
    3: 'Solid foundation! Time to tackle the trickier grammar rules.',
    4: "Impressive! Let's polish your writing to a professional level.",
    5: 'Excellent! You have strong grammar skills. Let\'s perfect your writing style.',
  }

  const levelIcon = {
    1: BookOpen,
    2: BookOpen,
    3: Layers,
    4: TrendingUp,
    5: Award,
  }[authData.level || 1]

  const score = authData.score || 0

  const complete = () => {
    onAuthenticated?.()
  }

  const ListBlock = ({ title, icon: Icon, items, empty, tone }) => {
    const isGreen = tone === 'green'
    const fg = isGreen ? 'var(--ww-ok)' : 'var(--ww-warn)'
    const bg = isGreen ? 'var(--ww-ok-soft)' : 'var(--ww-warn-soft)'
    const bd = isGreen ? 'var(--ww-ok-border)' : 'var(--ww-warn-border)'
    return (
      <div style={{ background: bg, border: `1px solid ${bd}`, borderRadius: 12, padding: 14 }}>
        <div className="flex items-center gap-2 mb-2.5">
          <Icon className="w-4 h-4" style={{ color: fg }} />
          <p className="text-sm font-semibold" style={{ color: fg, margin: 0 }}>{title}</p>
        </div>
        {items.length > 0 ? (
          <div className="flex flex-col gap-1.5">
            {items.map((item) => (
              <div key={item} className="flex items-center gap-2">
                <div className="w-1.5 h-1.5 rounded-full" style={{ background: fg }} />
                <span className="text-xs capitalize" style={{ color: 'var(--ww-ink-secondary)' }}>
                  {String(item).replace(/_/g, ' ')}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs" style={{ color: 'var(--ww-ink-muted)', margin: 0 }}>{empty}</p>
        )}
      </div>
    )
  }

  return (
    <AuthLayout>
      <div style={{ overflowY: 'auto', maxHeight: '80vh', paddingRight: 4 }}>
      <StepIndicator currentStep={4} />

      <div style={{ width: 56, height: 56, background: WW_PRIMARY_LIGHT, borderRadius: 16, display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 20px' }}>
        <Sparkles className="w-7 h-7" style={{ color: WW_PRIMARY }} />
      </div>

      <h2 style={{ fontSize: '1.5rem', fontWeight: 800, color: 'var(--ww-ink)', textAlign: 'center', marginBottom: 6 }}>Your Learning Profile is Ready!</h2>
      <p style={{ textAlign: 'center', fontSize: '0.875rem', color: 'var(--ww-ink-muted)', marginBottom: 24 }}>
        {authData.skipped
          ? "You're starting at Level 1 — you can personalize anytime as you practice."
          : "We've personalised your learning path based on your answers"}
      </p>

        <div style={{ background: 'var(--ww-surface)', borderRadius: 16, border: '1px solid var(--ww-border)', padding: 24, marginBottom: 16 }}>
          {authData.skipped ? (
            <div style={{ textAlign: 'center', marginBottom: 16 }}>
              <span style={{ display: 'inline-block', padding: '5px 12px', borderRadius: 999, background: 'var(--ww-surface-subtle)', border: '1px solid var(--ww-border)', color: 'var(--ww-ink-secondary)', fontSize: '0.78rem', fontWeight: 600 }}>
                Assessment Skipped — Starting at Level 1
              </span>
            </div>
          ) : (
            <>
              <div className="flex gap-2 justify-center mb-4 flex-wrap">
                {Array.from({ length: 10 }).map((_, idx) => (
                  <div
                    key={idx}
                    style={{
                      width: 28, height: 28, borderRadius: '50%', fontSize: '0.75rem', fontWeight: 700,
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      background: idx < score ? 'var(--ww-ink)' : 'var(--ww-surface-subtle)',
                      color: idx < score ? 'var(--ww-ground)' : 'var(--ww-ink-muted)',
                    }}
                  >
                    {idx + 1}
                  </div>
                ))}
              </div>

              <p className="text-center mb-4 text-base text-[var(--ww-ink-muted)]">
                You scored <span className="text-2xl font-bold text-[var(--ww-ink)]">{score}</span> out of 10
              </p>
            </>
          )}

          <div style={{ height: 1, background: 'var(--ww-border)' }} />

          <div className="mt-4 text-center">
            <p className="text-xs font-semibold tracking-wider text-slate-400 uppercase mb-2">YOUR STARTING LEVEL</p>
            <div className="inline-flex items-center gap-3 bg-blue-600 text-white px-8 py-4 rounded-2xl mx-auto">
              {React.createElement(levelIcon, { className: 'w-6 h-6 text-white' })}
              <div>
                <p className="text-xl font-bold">LEVEL {authData.level}</p>
                <p className="text-sm font-medium text-blue-200">{authData.levelLabel}</p>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-4 mt-6">
            <ListBlock
              title="Your Strengths"
              icon={CheckCircle}
              items={authData.strengths || []}
              empty="Complete more lessons to discover your strengths!"
              tone="green"
            />
            <ListBlock
              title="Focus Areas"
              icon={AlertTriangle}
              items={authData.weaknesses || []}
              empty={authData.skipped ? 'Complete lessons or practice tasks to identify focus areas.' : 'Amazing! No major weak areas found.'}
              tone="orange"
            />
          </div>

          <div style={{ background: 'var(--ww-surface-subtle)', border: '1px solid var(--ww-border)', borderRadius: 12, padding: 14, marginTop: 16, display: 'flex', alignItems: 'flex-start', gap: 12 }}>
            <Lightbulb className="w-4.5 h-4.5 text-[var(--ww-ink)] flex-shrink-0 mt-0.5" />
            <p className="text-sm text-[var(--ww-ink)] leading-relaxed">{levelMessages[authData.level || 1]}</p>
          </div>

          <div className="mt-6 mb-6">
            <p className="text-sm font-semibold text-[var(--ww-ink)] mb-3">What happens next:</p>
            <div className="flex flex-col gap-2">
              {[
                `We'll start you at Level ${authData.levelLabel}`,
                'Focus lessons target your weak areas first',
                'Track your improvement with detailed analytics',
              ].map((text, idx) => (
                <div key={text} className="flex items-center gap-3">
                  <div className="w-6 h-6 rounded-full bg-blue-600 text-white text-xs font-bold flex items-center justify-center">
                    {idx + 1}
                  </div>
                  <p className="text-sm text-[var(--ww-ink-muted)]">{text}</p>
                </div>
              ))}
            </div>
          </div>

          <button
            type="button"
            onClick={complete}
            className="w-full py-4 db-btn-primary font-bold text-base rounded-xl flex items-center justify-center gap-2 transition-all duration-200"
          >
            <Rocket className="w-5 h-5" />
            Start Learning Now
          </button>

          <div className="text-center mt-3">
            <button
            type="button"
            style={{ fontSize: '0.75rem', color: '#9CA3AF', background: 'none', border: 'none', textDecoration: 'underline', cursor: 'pointer' }}
            onClick={() => { setAuthData((prev) => ({ ...prev, level: 1, levelLabel: 'Beginner' })); complete(); }}
          >
            Prefer to start from Level 1 instead?
          </button>
        </div>
        </div>
      </div>
    </AuthLayout>
  )
}

export function SetupAccountPage({ setCurrentPage, authData, onAuthenticated }) {
  const [email, setEmail] = useState(authData?.email || '')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [showPass, setShowPass] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(false)

  const rules = {
    length: password.length >= 8,
    number: /\d/.test(password),
    capital: /[A-Z]/.test(password),
  }

  const handleSetup = async (e) => {
    e.preventDefault()
    setError('')
    const cleanEmail = email.trim()
    const cleanCode = code.replace(/\D/g, '')
    if (!validateEmail(cleanEmail)) {
      setError('Please enter your invited email address.')
      return
    }
    if (cleanCode.length !== 6) {
      setError('Please enter the 6-digit setup code from your welcome email.')
      return
    }
    if (!rules.length || !rules.number || !rules.capital) {
      setError('Password must be at least 8 characters with 1 number and 1 capital letter.')
      return
    }
    if (password !== confirm) {
      setError('Passwords do not match.')
      return
    }

    setIsLoading(true)
    try {
      await postJson('/verify-reset-otp', { email: cleanEmail, otp: cleanCode })
      await postJson('/reset-password', { email: cleanEmail, otp: cleanCode, new_password: password })
      const loginData = await postJson('/login', { email: cleanEmail, password })
      if (loginData?.token && loginData?.user) {
        localStorage.setItem('ww_token', loginData.token)
        localStorage.setItem('ww_user', JSON.stringify(loginData.user))
        onAuthenticated?.()
        return
      }
      setCurrentPage('login')
    } catch (err) {
      setError(err.message || 'Unable to verify setup code. Check your code or request a new one.')
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <AuthLayout>
      <button
        type="button"
        className="flex items-center gap-2 mb-6 cursor-pointer bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink-secondary)] transition-all duration-200"
        onClick={() => setCurrentPage('login')}
      >
        <ArrowLeft className="w-4.5 h-4.5" />
        <span className="text-sm">Back to Login</span>
      </button>

      <div className="w-14 h-14 bg-[var(--ww-accent-soft)] rounded-2xl flex items-center justify-center mx-auto mb-5">
        <ShieldCheck className="w-7 h-7 text-[var(--ww-ink)]" />
      </div>

      <h2 className="text-2xl font-bold text-[var(--ww-ink)] text-center mb-1.5">Set up your cohort account</h2>
      <p className="text-center text-[var(--ww-ink-muted)] text-sm mb-6">
        Enter the 6-digit welcome setup code from your cohort trainer email to create your password.
      </p>

      <form noValidate onSubmit={handleSetup} className="flex flex-col gap-3.5">
        <div>
          <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">Invited Email Address</label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@college.edu"
            className="w-full px-4 py-3 rounded-xl border border-[var(--ww-border-strong)] bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm focus:outline-none"
          />
        </div>

        <div>
          <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">6-Digit Setup Code</label>
          <input
            type="text"
            inputMode="numeric"
            maxLength={6}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            placeholder="e.g. 219413"
            className="w-full px-4 py-3 rounded-xl border border-[var(--ww-border-strong)] bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm tracking-widest font-mono focus:outline-none"
          />
        </div>

        <div>
          <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">Create Password</label>
          <div className="relative">
            <input
              type={showPass ? 'text' : 'password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 8 chars, 1 number, 1 uppercase"
              className="w-full px-4 py-3 pr-11 rounded-xl border border-[var(--ww-border-strong)] bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm focus:outline-none"
            />
            <button
              type="button"
              className="absolute right-3 top-3 bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink)] cursor-pointer"
              onClick={() => setShowPass((p) => !p)}
            >
              {showPass ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
        </div>

        <div>
          <label className="text-sm font-medium text-[var(--ww-ink-secondary)] mb-1.5 block">Confirm Password</label>
          <div className="relative">
            <input
              type={showConfirm ? 'text' : 'password'}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              placeholder="Re-enter your password"
              className="w-full px-4 py-3 pr-11 rounded-xl border border-[var(--ww-border-strong)] bg-[var(--ww-surface)] text-[var(--ww-ink)] text-sm focus:outline-none"
            />
            <button
              type="button"
              className="absolute right-3 top-3 bg-transparent border-0 p-0 text-[var(--ww-ink-muted)] hover:text-[var(--ww-ink)] cursor-pointer"
              onClick={() => setShowConfirm((p) => !p)}
            >
              {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              background: 'var(--ww-danger-soft)',
              border: '1px solid var(--ww-danger-border)',
              color: 'var(--ww-danger)',
              borderRadius: 10,
              padding: '10px 12px',
              fontSize: '0.82rem',
              display: 'flex',
              alignItems: 'center',
              gap: 8,
            }}
          >
            <AlertCircle className="w-4 h-4 flex-shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <button
          type="submit"
          disabled={isLoading}
          className="w-full mt-2 py-3 px-6 db-btn-primary font-semibold text-sm rounded-xl flex items-center justify-center gap-2 disabled:opacity-70"
        >
          {isLoading ? 'Activating account...' : 'Set Password & Sign In →'}
        </button>
      </form>
    </AuthLayout>
  )
}

export function AuthApp({ onAuthenticated }) {
  const [currentPage, setCurrentPage] = useState('login')
  const [animKey, setAnimKey] = useState(0)
  const [authData, setAuthData] = useState({
    name: '',
    email: '',
    phone: '',
    password: '',
    role: '',
    otp: '',
    quizAnswers: [],
    score: 0,
    level: 1,
    levelLabel: 'Beginner',
    strengths: [],
    weaknesses: [],
  })

  const navigate = (page) => {
    setAnimKey((k) => k + 1)
    setCurrentPage(page)
  }

  const props = { setCurrentPage: navigate, authData, setAuthData, onAuthenticated }

  const renderPage = () => {
    switch (currentPage) {
      case 'login': return <LoginPage {...props} />
      case 'setup-account': return <SetupAccountPage {...props} />
      case 'forgot-email': return <ForgotEmailPage {...props} />
      case 'forgot-otp': return <ForgotOtpPage {...props} />
      case 'forgot-password': return <ForgotNewPasswordPage {...props} />
      case 'forgot-success': return <ForgotSuccessPage {...props} />
      case 'signup-details': return <SignupDetailsPage {...props} />
      case 'signup-otp': return <SignupOtpPage {...props} />
      case 'signup-quiz': return <AssessmentQuizPage {...props} />
      case 'signup-result': return <SignupResultPage {...props} />
      default: return <LoginPage {...props} />
    }
  }

  return (
    <div key={animKey} className="ww-page-enter" style={{ minHeight: '100vh' }}>
      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }
      `}</style>
      {renderPage()}
    </div>
  )
}

export default AuthApp
