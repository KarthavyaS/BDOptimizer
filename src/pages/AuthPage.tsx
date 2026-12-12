import React, { useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Factory,
  Lock,
  Mail,
  Moon,
  Sun,
  User,
} from 'lucide-react';
import { UserSession } from '../contracts/models';
import { PLANNER_AVATAR_URL } from '../data/demoFactory';
import { apiClient, initialBackendConfig, setSelectedBusinessId } from '../services/api';

interface StoredSingleUser {
  name: string;
  email: string;
  organization: string;
  password: string;
}

const SINGLE_USER_STORAGE_KEY = 'strataplan-single-user';
const HERO_IMAGE = '/src/assets/images/hero_factory_floor_1797090461927.jpg';

interface AuthPageProps {
  initialTab?: 'signin' | 'register';
  onBackToLanding: () => void;
  onAuthenticated: (session: UserSession) => void;
  isDark: boolean;
  onToggleTheme: () => void;
}

function loadStoredUser(): StoredSingleUser | null {
  try {
    const raw = localStorage.getItem(SINGLE_USER_STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as StoredSingleUser;
  } catch {
    return null;
  }
}

export const AuthPage: React.FC<AuthPageProps> = ({
  initialTab = 'signin',
  onBackToLanding,
  onAuthenticated,
  isDark,
  onToggleTheme,
}) => {
  const [storedUser, setStoredUser] = useState<StoredSingleUser | null>(() =>
    loadStoredUser()
  );
  const [mode, setMode] = useState<'signin' | 'register'>(initialTab);
  const [showPassword, setShowPassword] = useState(false);
  const [imgError, setImgError] = useState(false);

  // Sign In fields
  const [signInEmail, setSignInEmail] = useState(storedUser?.email ?? '');
  const [signInPassword, setSignInPassword] = useState('');

  // Register fields
  const [regName, setRegName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regOrg, setRegOrg] = useState('Albright Precision · Site 01');
  const [regPassword, setRegPassword] = useState('');
  const [regConfirm, setRegConfirm] = useState('');

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    const email = signInEmail.trim().toLowerCase();
    if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setErrorMsg('Please enter a valid work email address.');
      return;
    }
    if (!signInPassword) {
      setErrorMsg('Please enter your password.');
      return;
    }

    if (initialBackendConfig.mode === 'live') {
      try {
        await apiClient.login(initialBackendConfig, email, signInPassword);
        const businesses = await apiClient.listBusinesses(initialBackendConfig);
        if (businesses.length > 0) {
          setSelectedBusinessId(businesses[0].id);
        } else {
          const created = await apiClient.createBusiness(initialBackendConfig, 'Default Business', {});
          setSelectedBusinessId(created.id);
        }
        onAuthenticated({
          user_id: 'usr-live',
          name: email.split('@')[0],
          email,
          role: 'Planner',
          avatar_url: PLANNER_AVATAR_URL,
          organization: businesses[0]?.name ?? 'Live Workspace',
        });
        return;
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : 'Login failed.');
        return;
      }
    }

    if (!storedUser) {
      setErrorMsg(
        'No registered account found yet. Switch to Register or continue with the Demo Planner account below.'
      );
      return;
    }

    if (
      storedUser.email.toLowerCase() !== email ||
      storedUser.password !== signInPassword
    ) {
      setErrorMsg('Incorrect email or password for the registered workspace user.');
      return;
    }

    onAuthenticated({
      user_id: 'usr-single',
      name: storedUser.name,
      email: storedUser.email,
      role: 'Planner',
      avatar_url: PLANNER_AVATAR_URL,
      organization: storedUser.organization,
    });
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    const name = regName.trim();
    const email = regEmail.trim().toLowerCase();
    const org = regOrg.trim() || 'Albright Precision · Site 01';

    if (name.length < 2) {
      setErrorMsg('Please enter your full name.');
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setErrorMsg('Please enter a valid work email address.');
      return;
    }
    if (regPassword.length < 6) {
      setErrorMsg('Password must be at least 6 characters.');
      return;
    }
    if (regPassword !== regConfirm) {
      setErrorMsg('Password confirmation does not match.');
      return;
    }

    if (initialBackendConfig.mode === 'live') {
      try {
        await apiClient.register(initialBackendConfig, email, regPassword, org);
        const created = await apiClient.createBusiness(initialBackendConfig, org || 'Default Business', {});
        setSelectedBusinessId(created.id);
        onAuthenticated({
          user_id: 'usr-live',
          name,
          email,
          role: 'Planner',
          avatar_url: PLANNER_AVATAR_URL,
          organization: org,
        });
        return;
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : 'Registration failed.');
        return;
      }
    }

    const nextUser: StoredSingleUser = {
      name,
      email,
      organization: org,
      password: regPassword,
    };

    localStorage.setItem(SINGLE_USER_STORAGE_KEY, JSON.stringify(nextUser));
    setStoredUser(nextUser);
    setSuccessMsg('Account registered. Signing you into the planning workspace…');

    onAuthenticated({
      user_id: 'usr-single',
      name: nextUser.name,
      email: nextUser.email,
      role: 'Planner',
      avatar_url: PLANNER_AVATAR_URL,
      organization: nextUser.organization,
    });
  };

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-12 bg-[#F7F8FA] dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      {/* Left Architectural Image Panel */}
      <div className="hidden lg:flex lg:col-span-6 relative bg-slate-900 overflow-hidden">
        {!imgError && (
          <img
            src={HERO_IMAGE}
            alt="Precision machining floor"
            referrerPolicy="no-referrer"
            onError={() => setImgError(true)}
            className="absolute inset-0 w-full h-full object-cover"
          />
        )}
        <div
          className="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-slate-950/55 to-slate-950/30"
          aria-hidden="true"
        />

        <div className="relative z-10 flex flex-col justify-between p-10 text-white w-full">
          <button
            type="button"
            onClick={onBackToLanding}
            className="inline-flex items-center gap-2 text-sm font-medium text-slate-200 hover:text-white self-start transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>StrataPlan Overview</span>
          </button>

          <div className="space-y-4 max-w-md">
            <div className="text-xs font-mono text-blue-300">
              Single-User Workspace Access
            </div>
            <h1 className="font-display text-3xl font-bold tracking-tight leading-tight">
              Verified factory scheduling, built for operational clarity.
            </h1>
            <p className="text-sm text-slate-300 leading-relaxed">
              Sign in with your planner credentials or register a single local workspace account to import orders, inspect the knowledge graph, and release verified plans.
            </p>
          </div>
        </div>
      </div>

      {/* Right Authentication Panel */}
      <div className="lg:col-span-6 flex flex-col justify-between p-6 sm:p-10">
        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={onBackToLanding}
            className="lg:hidden inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back</span>
          </button>
          <span className="font-display text-base font-bold tracking-tight text-slate-900 dark:text-slate-100 lg:hidden">
            StrataPlan
          </span>
          <div className="hidden lg:block text-xs text-slate-500 dark:text-slate-400">
            Albright Precision · Planning Portal
          </div>

          <button
            type="button"
            onClick={onToggleTheme}
            className="p-2 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
          >
            {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
        </div>

        <div className="w-full max-w-md mx-auto my-auto py-8 space-y-6">
          <div>
            <h2 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
              {mode === 'signin' ? 'Sign in to StrataPlan' : 'Register planner account'}
            </h2>
            <p className="mt-1.5 text-sm text-slate-500 dark:text-slate-400">
              {mode === 'signin'
                ? 'Access your site schedule, scenario comparisons, and release controls.'
                : 'Create your single-user planner profile for this workspace.'}
            </p>
          </div>

          {/* Segmented Sign In / Register Switch */}
          <div className="grid grid-cols-2 p-1 rounded-lg bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
            <button
              type="button"
              onClick={() => {
                setMode('signin');
                setErrorMsg(null);
              }}
              className={`py-2 rounded-md text-xs font-semibold transition-colors ${
                mode === 'signin'
                  ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setErrorMsg(null);
              }}
              className={`py-2 rounded-md text-xs font-semibold transition-colors ${
                mode === 'register'
                  ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
              }`}
            >
              Register
            </button>
          </div>

          {errorMsg && (
            <div
              role="alert"
              className="p-3 rounded-lg border border-red-200 dark:border-red-900 bg-red-50/70 dark:bg-red-950/30 text-xs text-red-800 dark:text-red-300"
            >
              {errorMsg}
            </div>
          )}

          {successMsg && (
            <div
              role="status"
              className="p-3 rounded-lg border border-emerald-200 dark:border-emerald-900 bg-emerald-50/70 dark:bg-emerald-950/30 text-xs text-emerald-800 dark:text-emerald-300 flex items-center gap-2"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{successMsg}</span>
            </div>
          )}

          {mode === 'signin' ? (
            <form onSubmit={handleSignIn} className="space-y-4">
              {storedUser && (
                <div className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-xs text-slate-600 dark:text-slate-300 flex items-center justify-between gap-2">
                  <span>
                    Registered user: <strong className="text-slate-900 dark:text-slate-100">{storedUser.email}</strong>
                  </span>
                </div>
              )}

              <div>
                <label
                  htmlFor="signin-email"
                  className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5"
                >
                  Work Email
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    id="signin-email"
                    type="email"
                    required
                    value={signInEmail}
                    onChange={(e) => setSignInEmail(e.target.value)}
                    placeholder="planner@company.com"
                    className="w-full h-10 pl-9 pr-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="signin-password"
                  className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5"
                >
                  Password
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    id="signin-password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    value={signInPassword}
                    onChange={(e) => setSignInPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full h-10 pl-9 pr-10 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                className="w-full h-10 rounded-lg bg-blue-700 hover:bg-blue-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-sm font-semibold text-white inline-flex items-center justify-center gap-2 transition-colors"
              >
                <span>Sign In</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
          ) : (
            <form onSubmit={handleRegister} className="space-y-4">
              <div>
                <label
                  htmlFor="reg-name"
                  className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5"
                >
                  Full Name
                </label>
                <div className="relative">
                  <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    id="reg-name"
                    type="text"
                    required
                    value={regName}
                    onChange={(e) => setRegName(e.target.value)}
                    placeholder="Elena Rostova"
                    className="w-full h-10 pl-9 pr-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="reg-email"
                  className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5"
                >
                  Work Email
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    id="reg-email"
                    type="email"
                    required
                    value={regEmail}
                    onChange={(e) => setRegEmail(e.target.value)}
                    placeholder="planner@company.com"
                    className="w-full h-10 pl-9 pr-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="reg-org"
                  className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5"
                >
                  Site / Facility Name
                </label>
                <div className="relative">
                  <Factory className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    id="reg-org"
                    type="text"
                    required
                    value={regOrg}
                    onChange={(e) => setRegOrg(e.target.value)}
                    className="w-full h-10 pl-9 pr-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="reg-password"
                    className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5"
                  >
                    Password
                  </label>
                  <input
                    id="reg-password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={6}
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                    placeholder="Min 6 chars"
                    className="w-full h-10 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>

                <div>
                  <label
                    htmlFor="reg-confirm"
                    className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5"
                  >
                    Confirm Password
                  </label>
                  <input
                    id="reg-confirm"
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={6}
                    value={regConfirm}
                    onChange={(e) => setRegConfirm(e.target.value)}
                    placeholder="Re-enter password"
                    className="w-full h-10 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                  />
                </div>
              </div>

              <button
                type="submit"
                className="w-full h-10 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-sm font-semibold text-white inline-flex items-center justify-center gap-2 transition-colors"
              >
                <span>Create Account & Enter Workspace</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
          )}

        </div>

        <div className="text-xs text-slate-400 text-center lg:text-left">
          StrataPlan · Discrete Manufacturing Decision Suite
        </div>
      </div>
    </div>
  );
};

export default AuthPage;
