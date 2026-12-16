import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Eye, EyeOff, AlertCircle, Check, Loader2, LogIn } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import ovalensLogo from '../assets/logos/ovalens_logo_final.svg';
import conveyorHero from '../assets/branding/ovalens_conveyor.png';
import './LoginPage.css';

const sanitize = (val: string): string => val.replace(/<[^>]*>?/gm, '').trim();
const isValidEmail = (email: string): boolean => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
const MAX_FAILED_ATTEMPTS = 5;
const LOCKOUT_SECONDS = 30;

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { login, isAuthenticated } = useAuth();
  const [email, setEmail] = useState(() => localStorage.getItem('ovalens_remembered_email') || '');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [isLoading, setIsLoading] = useState(false);
  const [isSuccess, setIsSuccess] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [failedAttempts, setFailedAttempts] = useState(() => {
    const saved = sessionStorage.getItem('ovalens_attempts');
    return saved ? parseInt(saved, 10) : 0;
  });
  const [lockoutTimer, setLockoutTimer] = useState(0);

  useEffect(() => {
    if (isAuthenticated && !isLoading && !isSuccess) {
      const from = (location.state as any)?.from?.pathname || '/';
      navigate(from, { replace: true });
    }
  }, [isAuthenticated, isLoading, isSuccess, navigate, location]);

  useEffect(() => {
    let timer: ReturnType<typeof setInterval>;
    if (lockoutTimer > 0) {
      timer = setInterval(() => {
        setLockoutTimer(prev => {
          if (prev <= 1) {
            setFailedAttempts(0);
            sessionStorage.removeItem('ovalens_attempts');
            return 0;
          }
          return prev - 1;
        });
      }, 1000);
    }
    return () => clearInterval(timer);
  }, [lockoutTimer]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (lockoutTimer > 0 || isLoading || isSuccess) return;
    setErrorMessage(null);
    const cleanEmail = sanitize(email).toLowerCase();
    if (!cleanEmail || !isValidEmail(cleanEmail)) {
      setErrorMessage('Please enter a valid email address.');
      return;
    }
    if (!password) {
      setErrorMessage('Please enter your password.');
      return;
    }
    setIsLoading(true);
    try {
      // Passwords are credentials: preserve every character, including whitespace.
      await login({ email: cleanEmail, password });
      if (rememberMe) localStorage.setItem('ovalens_remembered_email', cleanEmail);
      else localStorage.removeItem('ovalens_remembered_email');
      setFailedAttempts(0);
      sessionStorage.removeItem('ovalens_attempts');
      setIsSuccess(true);
      await new Promise(res => setTimeout(res, 400));
      const targetPath = (location.state as any)?.from?.pathname;
      const safeDestination = targetPath?.startsWith('/') && !targetPath.startsWith('//') ? targetPath : '/';
      navigate(safeDestination, { replace: true });
    } catch (err: any) {
      const attempts = failedAttempts + 1;
      setFailedAttempts(attempts);
      sessionStorage.setItem('ovalens_attempts', attempts.toString());
      if (attempts >= MAX_FAILED_ATTEMPTS) {
        setLockoutTimer(LOCKOUT_SECONDS);
        setErrorMessage(`Too many failed attempts. Try again in ${LOCKOUT_SECONDS} seconds.`);
      } else if (!err.response) {
        setErrorMessage('Unable to connect. Check your network and try signing in again.');
      } else {
        setErrorMessage(err.response?.data?.detail || 'Invalid email or password. Please try again.');
      }
    } finally { setIsLoading(false); }
  };

  const isDisabled = lockoutTimer > 0 || isLoading || isSuccess;

  return (
    <div className="login-shell">
      {/* Left Hardware & Product Context Pane */}
      <aside className="login-showcase-pane" aria-label="OvaLens hatchery overview">
        <div className="login-brand-bar">
          <img src={ovalensLogo} alt="OvaLens logo" className="w-9 h-9 object-contain" width={36} height={36} />
          <div>
            <p className="login-brand-name">OvaLens</p>
            <p className="login-brand-location">Foundation University Hatchery System</p>
          </div>
        </div>

        <div className="login-hero-block">
          <p className="login-wordmark" aria-hidden="true">
            OvaLens<span className="login-wordmark-dot">.</span>
          </p>
          <p className="login-hero-headline">
            Automated candling and sorting for Day 10 local duck eggs.
          </p>
          <p className="login-hero-summary">
            An illuminated inspection chamber and servo diverter sort fertile trays from salvageable
            penoy at the conveyor while syncing batch records to the central hatchery database.
          </p>

          <div className="login-hardware-stage">
            <img
              src={conveyorHero}
              alt="OvaLens automated LED candling chamber and servo diverter conveyor"
              width={674}
              height={313}
            />
          </div>
        </div>

        <dl className="login-spec-strip">
          <div>
            <dt className="login-spec-label">Inspection checkpoint</dt>
            <dd className="login-spec-value">Day 10 Candling</dd>
          </div>
          <div>
            <dt className="login-spec-label">Vision sorting model</dt>
            <dd className="login-spec-value">YOLOv8 (Fertile · Penoy)</dd>
          </div>
          <div>
            <dt className="login-spec-label">Edge storage mode</dt>
            <dd className="login-spec-value">Offline-first SQLite WAL</dd>
          </div>
        </dl>
      </aside>

      {/* Right Sign-In Pane */}
      <main className="login-auth-pane">
        <div className="login-mobile-brand">
          <img src={ovalensLogo} alt="OvaLens logo" className="w-9 h-9 object-contain" width={36} height={36} />
          <div>
            <p className="login-brand-name">OvaLens</p>
            <p className="login-brand-location">Foundation University Hatchery</p>
          </div>
        </div>

        <div className="login-form-container">
          <h1 className="login-form-heading">Sign in to OvaLens</h1>
          <p className="login-form-subtitle">
            Enter your account credentials to manage incubation batches, device stations, and candling logs.
          </p>

          {errorMessage && (
            <div id="login-error" role="alert" className="mb-4 p-3 bg-red-50 border border-red-200 rounded-lg text-red-800 flex items-start gap-2.5 text-sm">
              <AlertCircle aria-hidden="true" className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
          )}
          {lockoutTimer > 0 && (
            <div role="status" className="mb-4 p-3 bg-amber-50 border border-amber-200 rounded-lg text-amber-800 text-center text-sm">
              Sign-in paused in this browser. Please wait <strong>{lockoutTimer}s</strong>.
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4" aria-busy={isLoading}>
            <div>
              <label htmlFor="loginpage-field-1" className="block text-sm font-medium mb-1.5">Email address</label>
              <input
                id="loginpage-field-1"
                aria-describedby={errorMessage ? 'login-error' : undefined}
                type="email"
                required
                disabled={isDisabled}
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder="name@ovalens.fu.edu.ph"
                autoComplete="email"
                className="w-full px-3.5 py-2.5 bg-card border border-input rounded-lg text-foreground placeholder:text-slate-500 disabled:opacity-60"
              />
            </div>

            <div>
              <label htmlFor="loginpage-field-2" className="block text-sm font-medium mb-1.5">Password</label>
              <div className="relative">
                <input
                  id="loginpage-field-2"
                  aria-describedby={errorMessage ? 'login-error' : undefined}
                  type={showPassword ? 'text' : 'password'}
                  required
                  disabled={isDisabled}
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  className="w-full pl-3.5 pr-12 py-2.5 bg-card border border-input rounded-lg text-foreground placeholder:text-slate-500 disabled:opacity-60"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  disabled={isDisabled}
                  className="absolute right-0 top-1/2 -translate-y-1/2 min-h-11 w-11 flex items-center justify-center rounded-lg text-slate-600 hover:text-foreground hover:bg-slate-100"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff aria-hidden="true" className="w-4 h-4" /> : <Eye aria-hidden="true" className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <label className="flex items-center gap-2.5 cursor-pointer select-none">
              <input type="checkbox" checked={rememberMe} onChange={e => setRememberMe(e.target.checked)} disabled={isDisabled} />
              <span className="text-sm text-slate-600">Remember email</span>
            </label>

            <div className="pt-1">
              <button type="submit" disabled={isDisabled} className="primary-action w-full">
                {isSuccess ? <Check aria-hidden="true" /> : isLoading ? <Loader2 aria-hidden="true" className="animate-spin" /> : <LogIn aria-hidden="true" />}
                <span>{isSuccess ? 'Signed in' : isLoading ? 'Signing in…' : 'Sign In'}</span>
              </button>
            </div>

            {(isLoading || isSuccess) && (
              <p role="status" className="text-sm text-slate-600 text-center">
                {isSuccess ? 'Signed in. Opening the dashboard…' : 'Checking your credentials…'}
              </p>
            )}
          </form>
        </div>

        <p className="login-auth-footer">
          Foundation University · Automated Duck Egg Hatchery
        </p>
      </main>
    </div>
  );
};

export default LoginPage;
