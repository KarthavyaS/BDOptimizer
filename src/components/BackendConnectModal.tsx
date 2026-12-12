import React, { useState } from 'react';
import { Check, PlugZap, Server, X } from 'lucide-react';
import { BackendConfig } from '../contracts/models';
import { apiClient } from '../services/api';

interface BackendConnectModalProps {
  open: boolean;
  config: BackendConfig;
  onSave: (next: BackendConfig) => void;
  onClose: () => void;
}

const CONTRACT_ENDPOINTS = [
  { method: 'GET', path: '/health', desc: 'Service readiness check (no prefix)' },
  { method: 'POST', path: '/api/v1/auth/login', desc: 'Authentication login' },
  { method: 'POST', path: '/api/v1/auth/register', desc: 'Authentication register' },
  { method: 'POST', path: '/api/v1/businesses', desc: 'Create or list businesses' },
  { method: 'POST', path: '/api/v1/extract', desc: 'Extract intake data' },
  { method: 'POST', path: '/api/v1/imports', desc: 'Upload intake data' },
  { method: 'GET', path: '/api/v1/knowledge/graph', desc: 'Knowledge graph retrieval' },
  { method: 'GET/POST', path: '/api/v1/rules', desc: 'Fetch and update rules' },
  { method: 'POST', path: '/api/v1/scenarios', desc: 'Create/list/compare scenarios' },
  { method: 'POST', path: '/api/v1/optimization/runs', desc: 'Start optimization run' },
  { method: 'GET', path: '/api/v1/optimization/runs/{id}', desc: 'Poll optimization status' },
  { method: 'GET', path: '/api/v1/usage', desc: 'Usage metrics' },
  { method: 'POST', path: '/api/v1/releases', desc: 'Persist release' },
];

export const BackendConnectModal: React.FC<BackendConnectModalProps> = ({
  open,
  config,
  onSave,
  onClose,
}) => {
  const [mode, setMode] = useState<'demo' | 'live'>(config.mode);
  const [baseUrl, setBaseUrl] = useState(config.baseUrl);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(
    config.lastHealthCheck ?? null
  );

  if (!open) return null;

  const handleTest = async () => {
    setTesting(true);
    const res = await apiClient.checkHealth({ mode, baseUrl });
    setTestResult(res);
    setTesting(false);
  };

  const handleApply = () => {
    onSave({
      mode,
      baseUrl: baseUrl.trim() || 'http://localhost:8000',
      lastHealthCheck: testResult
        ? { ...testResult, checkedAt: new Date().toISOString() }
        : undefined,
    });
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/50 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="backend-modal-title"
    >
      <div className="w-full max-w-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl shadow-xl overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <PlugZap className="w-4 h-4 text-blue-700 dark:text-blue-400" />
            <h2
              id="backend-modal-title"
              className="font-display text-base font-semibold text-slate-900 dark:text-slate-100"
            >
              Backend Integration & Data Source
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-6 space-y-6 max-h-[75vh] overflow-y-auto">
          {/* Mode selector */}
          <div>
            <div className="text-xs font-semibold text-slate-600 dark:text-slate-300 mb-2">
              Execution Mode
            </div>
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setMode('demo')}
                className={`text-left p-3.5 rounded-lg border transition-colors ${
                  mode === 'demo'
                    ? 'border-blue-700 bg-blue-50/60 dark:border-blue-500 dark:bg-blue-950/30'
                    : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50'
                }`}
              >
                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Built-In Local Engine
                </div>
                <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Runs the local deterministic scheduler, mathematical checker, and CSV parser.
                </div>
              </button>

              <button
                type="button"
                onClick={() => setMode('live')}
                className={`text-left p-3.5 rounded-lg border transition-colors ${
                  mode === 'live'
                    ? 'border-blue-700 bg-blue-50/60 dark:border-blue-500 dark:bg-blue-950/30'
                    : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50'
                }`}
              >
                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Live Python Backend API
                </div>
                <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Routes solve, extraction, verification, and release calls to Member 4’s FastAPI / Express service.
                </div>
              </button>
            </div>
          </div>

          {/* URL input */}
          <div>
            <label
              htmlFor="backend-url-input"
              className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1.5"
            >
              Backend Base URL (or set <code className="font-mono">VITE_API_BASE_URL</code> in <code className="font-mono">.env</code>)
            </label>
            <div className="flex gap-2">
              <div className="relative flex-1">
                <Server className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  id="backend-url-input"
                  type="url"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="http://localhost:8000"
                  className="w-full pl-9 pr-3 py-2 text-sm font-mono rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                />
              </div>
              <button
                type="button"
                onClick={handleTest}
                disabled={testing}
                className="px-4 py-2 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap"
              >
                {testing ? 'Checking…' : 'Test Connection'}
              </button>
            </div>
            {testResult && (
              <p
                className={`mt-2 text-xs font-medium ${
                  testResult.ok
                    ? 'text-emerald-700 dark:text-emerald-400'
                    : 'text-red-700 dark:text-red-400'
                }`}
              >
                {testResult.message}
              </p>
            )}
          </div>

          {/* Expected backend endpoints */}
          <div>
            <div className="text-xs text-slate-500 dark:text-slate-400 mb-2">
            API prefix: <code className="font-mono">/api/v1</code> · Mode: <strong>{mode}</strong>
          </div>
          <div className="text-xs font-semibold text-slate-600 dark:text-slate-300 mb-2">
              Expected Backend Contract Endpoints (<code className="font-mono">src/services/api.ts</code>)
            </div>
            <div className="border border-slate-200 dark:border-slate-800 rounded-lg divide-y divide-slate-100 dark:divide-slate-800 overflow-hidden">
              {CONTRACT_ENDPOINTS.map((ep) => (
                <div
                  key={ep.path}
                  className="flex items-center justify-between gap-4 px-3.5 py-2 text-xs bg-slate-50/50 dark:bg-slate-950/50"
                >
                  <div className="flex items-center gap-2.5 font-mono">
                    <span className="font-semibold text-blue-700 dark:text-blue-400 w-10">
                      {ep.method}
                    </span>
                    <span className="text-slate-900 dark:text-slate-100">{ep.path}</span>
                  </div>
                  <span className="text-slate-500 dark:text-slate-400 text-right truncate">
                    {ep.desc}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 px-6 py-4 border-t border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-200/60 dark:hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleApply}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white"
          >
            <Check className="w-3.5 h-3.5" />
            Apply Configuration
          </button>
        </div>
      </div>
    </div>
  );
};
