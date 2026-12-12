import React, { useState } from 'react';
import { LogOut, Shield, Sliders, UserRound, X } from 'lucide-react';
import { UserPreferences, UserRole, UserSession } from '../contracts/models';

interface WorkspaceAuthModalProps {
  open: boolean;
  onClose: () => void;
  session: UserSession;
  onUpdateSession: (next: UserSession) => void;
  preferences: UserPreferences;
  onUpdatePreferences: (next: UserPreferences) => void;
}

export const WorkspaceAuthModal: React.FC<WorkspaceAuthModalProps> = ({
  open,
  onClose,
  session,
  onUpdateSession,
  preferences,
  onUpdatePreferences,
}) => {
  const [tab, setTab] = useState<'account' | 'preferences' | 'signin'>('account');
  const [emailInput, setEmailInput] = useState(session.email);
  const [roleInput, setRoleInput] = useState<UserRole>(session.role);
  const [orgInput, setOrgInput] = useState(session.organization);

  if (!open) return null;

  const handleSignInSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onUpdateSession({
      ...session,
      email: emailInput.trim() || session.email,
      name: emailInput.split('@')[0].replace('.', ' ') || session.name,
      role: roleInput,
      organization: orgInput.trim() || session.organization,
    });
    setTab('account');
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/50 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="workspace-auth-title"
    >
      <div className="w-full max-w-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl shadow-xl overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <h2
            id="workspace-auth-title"
            className="font-display text-base font-semibold text-slate-900 dark:text-slate-100"
          >
            Workspace Account & Preferences
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
            aria-label="Close account settings"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-6 pt-3 border-b border-slate-200 dark:border-slate-800 flex gap-4 text-xs font-medium">
          <button
            type="button"
            onClick={() => setTab('account')}
            className={`pb-2.5 border-b-2 transition-colors ${
              tab === 'account'
                ? 'border-blue-700 text-blue-700 dark:border-blue-400 dark:text-blue-400'
                : 'border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400'
            }`}
          >
            Organization & Role
          </button>
          <button
            type="button"
            onClick={() => setTab('preferences')}
            className={`pb-2.5 border-b-2 transition-colors ${
              tab === 'preferences'
                ? 'border-blue-700 text-blue-700 dark:border-blue-400 dark:text-blue-400'
                : 'border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400'
            }`}
          >
            Planner Preferences
          </button>
          <button
            type="button"
            onClick={() => setTab('signin')}
            className={`pb-2.5 border-b-2 transition-colors ${
              tab === 'signin'
                ? 'border-blue-700 text-blue-700 dark:border-blue-400 dark:text-blue-400'
                : 'border-transparent text-slate-500 hover:text-slate-800 dark:text-slate-400'
            }`}
          >
            SSO Sign-In
          </button>
        </div>

        <div className="p-6 space-y-5">
          {tab === 'account' && (
            <>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-11 h-11 rounded-lg bg-slate-100 dark:bg-slate-800 flex items-center justify-center text-slate-600 dark:text-slate-300">
                    <UserRound className="w-6 h-6" />
                  </div>
                  <div>
                    <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {session.name}
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                      {session.role} Â· {session.organization}
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setTab('signin')}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span>Switch Account</span>
                </button>
              </div>
            </>
          )}

          {tab === 'preferences' && (
            <div className="space-y-4 text-xs">
              <div className="flex items-center gap-2 text-slate-700 dark:text-slate-300 font-semibold">
                <Sliders className="w-4 h-4 text-blue-700 dark:text-blue-400" />
                <span>Display & Scheduling Defaults</span>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-slate-600 dark:text-slate-400 mb-1">
                    Currency Format
                  </label>
                  <select
                    value={preferences.currency}
                    onChange={(e) =>
                      onUpdatePreferences({
                        ...preferences,
                        currency: e.target.value as 'USD' | 'EUR',
                      })
                    }
                    className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                  >
                    <option value="USD">USD ($)</option>
                    <option value="EUR">EUR (â‚¬)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-slate-600 dark:text-slate-400 mb-1">
                    Default Gantt Zoom
                  </label>
                  <select
                    value={preferences.default_horizon_days}
                    onChange={(e) =>
                      onUpdatePreferences({
                        ...preferences,
                        default_horizon_days: Number(e.target.value) as 2 | 3 | 5,
                      })
                    }
                    className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                  >
                    <option value={2}>2 Days</option>
                    <option value={3}>3 Days</option>
                    <option value={5}>5 Days (Full Week)</option>
                  </select>
                </div>
              </div>

              <label className="flex items-center gap-2.5 pt-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={preferences.show_baseline_ghosts}
                  onChange={(e) =>
                    onUpdatePreferences({
                      ...preferences,
                      show_baseline_ghosts: e.target.checked,
                    })
                  }
                  className="rounded border-slate-300 text-blue-700 focus:ring-blue-600"
                />
                <span className="text-slate-700 dark:text-slate-300">
                  Show Baseline (EDD) ghost bars by default on Gantt chart
                </span>
              </label>
            </div>
          )}

          {tab === 'signin' && (
            <form onSubmit={handleSignInSubmit} className="space-y-4 text-xs">
              <div className="flex items-center gap-2 text-slate-600 dark:text-slate-400">
                <Shield className="w-4 h-4 text-blue-700 dark:text-blue-400" />
                <span>Enterprise SSO & Site-Scoped Session</span>
              </div>

              <div>
                <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Work Email
                </label>
                <input
                  type="email"
                  required
                  value={emailInput}
                  onChange={(e) => setEmailInput(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Site Role
                  </label>
                  <select
                    value={roleInput}
                    onChange={(e) => setRoleInput(e.target.value as UserRole)}
                    className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                  >
                    <option value="Planner">Planner</option>
                    <option value="Supervisor">Supervisor</option>
                    <option value="Approver">Approver</option>
                  </select>
                </div>

                <div>
                  <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Organization / Site
                  </label>
                  <input
                    type="text"
                    value={orgInput}
                    onChange={(e) => setOrgInput(e.target.value)}
                    className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950"
                  />
                </div>
              </div>

              <button
                type="submit"
                className="w-full py-2.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white"
              >
                Sign In to Workspace
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
