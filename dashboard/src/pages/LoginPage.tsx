import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Eye, EyeOff, AlertCircle, Check, Loader2, LogIn, Mail, Lock, Droplets, Cpu, Radio } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import ovalensLogo from '../assets/logos/ovalens_logo_final.svg';
import conveyorHero from '../assets/branding/ovalens_conveyor_lit.png';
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
    <div className="login-page">
      <div className="login-frame">
        {/* Left Half: Balanced Showcase */}
        <aside className="login-showcase" aria-label="System overview">
          <div className="login-brand-pill">
            <img src={ovalensLogo} alt="" aria-hidden="true" className="w-7 h-7 object-contain" width={28} height={28} />
            <span>Foundation University Hatchery</span>
          </div>

          <div className="login-hero">
            <p className="login-wordmark">
              OvaLens<span className="login-wordmark-dot" aria-hidden="true">.</span>
            </p>
            <p className="login-lead">
              Automated Candling &amp; Sorting for
              <br />
              Day 10 Duck Eggs.
            </p>
            <p className="login-summary">
              YOLO26n vision chamber with servo diverter sorting and synchronized batch logs
            </p>
            <div className="login-chips" aria-label="System highlights">
              <span className="login-chip">
                <Droplets aria-hidden="true" className="w-3.5 h-3.5 shrink-0 text-amber-300" />
                <span>Day 10 Candling</span>
              </span>
              <span className="login-chip">
                <Cpu aria-hidden="true" className="w-3.5 h-3.5 shrink-0 text-sky-300" />
                <span>YOLO26n ONNX</span>
              </span>
              <span className="login-chip">
                <Radio aria-hidden="true" className="w-3.5 h-3.5 shrink-0 text-emerald-300" />
                <span>ESP32 + Edge</span>
              </span>
            </div>
          </div>

          <div className="login-hardware-box">
            <img
              src={conveyorHero}
              alt="Automated LED candling chamber and servo diverter conveyor prototype"
              width={674}
              height={313}
            />
          </div>
        </aside>

        {/* Right Half: Focused Sign-In */}
        <main className="login-panel">
          <div className="login-form-inner">
            <div className="login-mobile-brand">
              <img src={ovalensLogo} alt="" aria-hidden="true" className="w-8 h-8 object-contain" width={32} height={32} />
              <span className="login-mobile-wordmark">
                OvaLens<span className="login-wordmark-dot" aria-hidden="true">.</span>
              </span>
            </div>

            <h1 className="login-title">Sign in</h1>
            <p className="login-subtitle">
              Enter your hatchery account credentials.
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
                <div className="relative">
                  <Mail aria-hidden="true" className="w-4 h-4 text-slate-400 pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2" />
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
                    className="w-full min-w-0 pl-10 pr-3.5 py-2.5 bg-card border border-input rounded-lg text-foreground placeholder:text-slate-400 disabled:opacity-60"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="loginpage-field-2" className="block text-sm font-medium mb-1.5">Password</label>
                <div className="relative">
                  <Lock aria-hidden="true" className="w-4 h-4 text-slate-400 pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2" />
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
                    className="w-full min-w-0 pl-10 pr-12 py-2.5 bg-card border border-input rounded-lg text-foreground placeholder:text-slate-400 disabled:opacity-60"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    disabled={isDisabled}
                    className="!min-w-0 !min-h-0 !p-0 absolute right-1 top-1/2 -translate-y-1/2 h-9 w-9 flex items-center justify-center rounded-lg bg-transparent text-slate-500 hover:text-foreground hover:bg-slate-100"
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
                  <span>{isSuccess ? 'Signed in' : isLoading ? 'Signing in…' : 'Sign in'}</span>
                </button>
              </div>

              {(isLoading || isSuccess) && (
                <p role="status" className="text-sm text-slate-600 text-center">
                  {isSuccess ? 'Signed in. Opening the dashboard…' : 'Checking your credentials…'}
                </p>
              )}
            </form>

            <div className="login-panel-footer">
              <p>Foundation University College of Computer Studies · Dumaguete City</p>
              <p>Itik Pinas Candling, Sorting &amp; Hatchery Management</p>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
};

export default LoginPage;
