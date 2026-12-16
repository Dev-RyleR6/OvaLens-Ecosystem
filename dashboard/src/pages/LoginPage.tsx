import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Eye, EyeOff, AlertCircle, Check, Loader2, LogIn } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import ovalensLogo from '../assets/logos/ovalens_logo_final.svg';
import fuSeal from '../assets/branding/fu_seal.png';
import ccsSeal from '../assets/branding/ccs_seal.png';
import conveyorHero from '../assets/branding/ovalens_conveyor.png';
import './LoginPage.css';

const sanitize = (val: string): string => val.replace(/<[^>]*>?/gm, '').trim();
const isValidEmail = (email: string): boolean => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
const MAX_FAILED_ATTEMPTS = 5;
const LOCKOUT_SECONDS = 30;

const TEAM_MEMBERS = [
  { initials: 'RG', first: 'Ryle Anthony M.', last: 'Gabotero' },
  { initials: 'OC', first: 'Olsen Nathanial', last: 'Cafino' },
  { initials: 'NF', first: 'Neil Allen', last: 'Faburada' },
];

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
    <div className="login-editorial">
      {/* Top Institutional Banner */}
      <header className="login-masthead">
        <div className="login-masthead-inner">
          <img
            src={fuSeal}
            alt="Foundation University seal"
            className="login-crest"
            width={48}
            height={41}
          />
          <div className="login-university-block">
            <p className="login-university-title">Foundation University</p>
            <p className="login-university-sub">College of Computer Studies · Dumaguete City</p>
            <p className="login-capstone-rule">Capstone Project</p>
          </div>
          <img
            src={ccsSeal}
            alt="College of Computer Studies seal"
            className="login-crest"
            width={34}
            height={41}
          />
        </div>
      </header>

      {/* Main Split Viewport: Poster Editorial Left + Sign-In Pinned Right */}
      <main className="login-stage">
        <section className="login-showcase" aria-labelledby="ovalens-hero-title">
          <div>
            <h1 id="ovalens-hero-title" className="login-wordmark">
              OvaLens<span className="login-wordmark-dot" aria-hidden="true">.</span>
            </h1>
          </div>

          <div className="login-lead-grid">
            <h2 className="login-lead-title">
              Automated Candling and Sorting of Local Duck Eggs Using YOLOv8
            </h2>
            <p className="login-lead-copy">
              Built for local duck hatchery operators and poultry researchers, OvaLens replaces slow,
              fatiguing manual Day 10 candling with computer vision. An illuminated conveyor chamber
              inspects each egg, a servo diverter separates fertile eggs from salvageable penoy, and
              every batch is logged automatically.
            </p>
          </div>

          <figure className="login-hardware-figure">
            <div className="login-hardware-frame">
              <img
                src={conveyorHero}
                alt="OvaLens automated LED candling chamber and servo diverter conveyor prototype"
                width={674}
                height={313}
              />
            </div>
            <figcaption className="login-hardware-caption">
              <span className="login-caption-tag" aria-hidden="true">A</span>
              Automated LED candling chamber and servo diverter sorting Day 10 local duck eggs.
            </figcaption>
          </figure>

          <section className="login-workflow-band" aria-label="Day 10 candling workflow">
            <h3 className="login-workflow-title">Day 10 candling</h3>
            <ol className="login-workflow-steps">
              <li className="login-workflow-step">
                <span className="login-workflow-step-label">Load egg</span>
              </li>
              <li className="login-workflow-step">
                <span className="login-workflow-step-label">Candle &amp; detect</span>
              </li>
              <li className="login-workflow-step">
                <span className="login-workflow-step-label">Sort by tray</span>
                <div className="login-workflow-sublist">
                  <span>Fertile to accept tray</span>
                  <span>Infertile to penoy salvage</span>
                </div>
              </li>
              <li className="login-workflow-step">
                <span className="login-workflow-step-label">Log &amp; sync</span>
              </li>
            </ol>
          </section>
        </section>

        {/* Pinned Right Sign-In Column */}
        <section className="login-auth-column" aria-labelledby="login-form-heading">
          <div className="login-card">
            <div className="login-card-brand">
              <div className="login-card-logo">
                <img src={ovalensLogo} alt="OvaLens logo" className="w-10 h-10 object-contain" width={40} height={40} />
              </div>
              <div>
                <h2 id="login-form-heading" className="login-card-title">Hatchery Portal</h2>
                <p className="login-card-subtitle">Sign in to manage batches, stations, and candling logs.</p>
              </div>
            </div>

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
                <span className="text-sm text-slate-600">Remember email on this terminal</span>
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
        </section>
      </main>

      {/* Bottom Team DevIn Maroon Band */}
      <footer className="login-team-footer">
        <div className="login-team-inner">
          <div className="login-team-heading">
            <h2>Meet the team</h2>
            <span className="login-team-tag">Team DevIn</span>
          </div>

          <ul className="login-team-members" aria-label="Capstone project team">
            {TEAM_MEMBERS.map(member => (
              <li key={member.initials} className="login-member">
                <span className="login-member-monogram" aria-hidden="true">{member.initials}</span>
                <span className="login-member-name">
                  {member.first} <strong>{member.last}</strong>
                </span>
              </li>
            ))}
          </ul>

          <div className="login-team-meta">
            <span>Adviser: Mr. Andrew Mores</span>
            <span>BS Information Technology · 2026</span>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default LoginPage;
