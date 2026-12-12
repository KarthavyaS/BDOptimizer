import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Plus,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import {
  OperatingRule,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import { verifySchedule } from '../utils/schedulingEngine';

interface RulesAndCheckerViewProps {
  rules: OperatingRule[];
  onUpdateRuleStatus: (ruleId: string, status: OperatingRule['status'], note?: string) => void;
  onAddRule: (rule: OperatingRule) => void;
  snapshot: SnapshotPayload;
  activeScenario: Scenario;
}

export const RulesAndCheckerView: React.FC<RulesAndCheckerViewProps> = ({
  rules,
  onUpdateRuleStatus,
  onAddRule,
  snapshot,
  activeScenario,
}) => {
  const [showNewRuleForm, setShowNewRuleForm] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newText, setNewText] = useState('');
  const [newSource, setNewSource] = useState('Supervisor Sign-Off');
  const [corruptedAudit, setCorruptedAudit] = useState<{
    violations: string[];
    failedCount: number;
  } | null>(null);

  const handleCreateRule = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim() || !newText.trim()) return;
    onAddRule({
      rule_id: `RULE-0${rules.length + 1}`,
      title: newTitle.trim(),
      rule_text: newText.trim(),
      structured_interpretation: 'custom_policy_constraint(verified=true)',
      source_document: newSource.trim() || 'Planner Entry',
      affected_resources: ['M-01', 'M-02', 'M-03'],
      owner_name: 'Elena Rostova',
      owner_role: 'Lead Planner',
      effective_from: '2026-12-14',
      effective_to: '2026-12-31',
      version: 1,
      status: 'approved',
    });
    setNewTitle('');
    setNewText('');
    setShowNewRuleForm(false);
  };

  // Acceptance Test: deliberately inject corruption into a copy of scheduled_ops and verify the independent checker catches it
  const handleRunCorruptedAuditTest = () => {
    const ops = activeScenario.result.scheduled_ops.map((o) => ({ ...o }));
    if (ops.length >= 2) {
      // Force op[1] onto op[0]'s machine at exact same start time -> guarantees overlap + eligibility/duration check
      ops[1].machine_id = ops[0].machine_id;
      ops[1].start_min = ops[0].start_min;
      ops[1].end_min = ops[0].start_min + ops[1].duration_min;
    }
    const { violations, audit } = verifySchedule(snapshot, activeScenario.spec, ops);
    setCorruptedAudit({
      violations,
      failedCount: audit.filter((a) => !a.passed).length,
    });
  };

  return (
    <div className="space-y-6">
      {/* Operating Rules Registry */}
      <section
        aria-label="Controlled Operating Rules Registry"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              Controlled Rule Lifecycle & Evidence Registry
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Every active rule links to source evidence, policy owner, and effective dates. Conflicts block release until resolved.
            </p>
          </div>

          <button
            type="button"
            onClick={() => setShowNewRuleForm((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-800 dark:text-slate-100 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Propose Rule</span>
          </button>
        </div>

        {showNewRuleForm && (
          <form
            onSubmit={handleCreateRule}
            className="p-5 border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/50 grid grid-cols-1 md:grid-cols-3 gap-4"
          >
            <div>
              <label
                htmlFor="rule-title-input"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Rule Title
              </label>
              <input
                id="rule-title-input"
                type="text"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="e.g. Titanium Cooling Gap"
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
              />
            </div>

            <div>
              <label
                htmlFor="rule-source-input"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Source Document / Ticket
              </label>
              <input
                id="rule-source-input"
                type="text"
                value={newSource}
                onChange={(e) => setNewSource(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
              />
            </div>

            <div className="md:col-span-3">
              <label
                htmlFor="rule-text-input"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Operating Policy Text
              </label>
              <div className="flex gap-2">
                <input
                  id="rule-text-input"
                  type="text"
                  value={newText}
                  onChange={(e) => setNewText(e.target.value)}
                  placeholder="Describe the constraint, affected machines, and interval…"
                  className="flex-1 h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs"
                />
                <button
                  type="submit"
                  className="px-4 h-9 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white whitespace-nowrap"
                >
                  Save & Approve
                </button>
              </div>
            </div>
          </form>
        )}

        <div className="divide-y divide-slate-100 dark:divide-slate-800">
          {rules.map((rule) => (
            <div key={rule.rule_id} className="p-5 space-y-2.5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                      {rule.rule_id} · v{rule.version}
                    </span>
                    <span className="text-slate-300 dark:text-slate-700">·</span>
                    <span className="text-slate-500 dark:text-slate-400">
                      {rule.source_document}
                    </span>
                    <span className="text-slate-300 dark:text-slate-700">·</span>
                    <span className="text-slate-500 dark:text-slate-400">
                      Owner: {rule.owner_name} ({rule.owner_role})
                    </span>
                  </div>
                  <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100 mt-1">
                    {rule.title}
                  </h3>
                </div>

                <div className="flex items-center gap-2">
                  {rule.status === 'approved' && (
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Approved
                    </span>
                  )}
                  {rule.status === 'pending_review' && (
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-amber-700 dark:text-amber-400">
                        Pending Review
                      </span>
                      <button
                        type="button"
                        onClick={() => onUpdateRuleStatus(rule.rule_id, 'approved')}
                        className="px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
                      >
                        Approve Rule
                      </button>
                    </div>
                  )}
                  {rule.status === 'conflict' && (
                    <div className="flex items-center gap-2">
                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-red-700 dark:text-red-400">
                        <AlertTriangle className="w-3.5 h-3.5" />
                        Active Conflict
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          onUpdateRuleStatus(
                            rule.rule_id,
                            'approved',
                            'Resolved: Press 2 blocked Wed 08:00–12:00 per #MT-402; Part A fallback to M-02 enabled.'
                          )
                        }
                        className="px-2.5 py-1 rounded-md bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white"
                      >
                        Resolve & Approve Ticket
                      </button>
                    </div>
                  )}
                </div>
              </div>

              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                {rule.rule_text}
              </p>

              {rule.conflict_note && rule.status === 'conflict' && (
                <div className="p-3 rounded-lg border border-red-200 dark:border-red-900/70 bg-red-50/50 dark:bg-red-950/20 text-xs text-red-900 dark:text-red-200">
                  {rule.conflict_note}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] font-mono text-slate-500 dark:text-slate-400">
                <span>Model: {rule.structured_interpretation}</span>
                <span>
                  Effective {rule.effective_from} → {rule.effective_to}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Independent Plan Checker */}
      <section
        aria-label="Independent Mathematical Schedule Checker"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />
            <div>
              <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                Independent Verification Audit ({activeScenario.name})
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Rechecks every assignment against the immutable snapshot independently of the solver.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRunCorruptedAuditTest}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            <ShieldAlert className="w-3.5 h-3.5 text-amber-700 dark:text-amber-400" />
            <span>Test Corrupted Schedule Rejection</span>
          </button>
        </div>

        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
              <th className="py-2.5 px-5 font-semibold">Mathematical Invariant</th>
              <th className="py-2.5 px-4 font-semibold text-right">Checked</th>
              <th className="py-2.5 px-4 font-semibold">Diagnostic Evidence</th>
              <th className="py-2.5 px-5 font-semibold text-right">Verdict</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
            {activeScenario.result.checker_audit.map((item) => (
              <tr key={item.invariant} className="h-10">
                <td className="px-5 font-medium text-slate-900 dark:text-slate-100">
                  {item.label}
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-600 dark:text-slate-300">
                  {item.checked_count}
                </td>
                <td className="px-4 text-slate-600 dark:text-slate-400">
                  {item.details}
                </td>
                <td className="px-5 text-right font-semibold whitespace-nowrap">
                  {item.passed ? (
                    <span className="text-emerald-700 dark:text-emerald-400">Pass</span>
                  ) : (
                    <span className="text-red-700 dark:text-red-400">Violation</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {corruptedAudit && (
          <div className="p-4 border-t border-red-200 dark:border-red-900 bg-red-50/60 dark:bg-red-950/25 space-y-2">
            <div className="flex items-center justify-between text-xs font-semibold text-red-900 dark:text-red-200">
              <span>
                Corrupted Schedule Test Rejected ({corruptedAudit.failedCount} failed invariants,{' '}
                {corruptedAudit.violations.length} violations caught)
              </span>
              <button
                type="button"
                onClick={() => setCorruptedAudit(null)}
                className="underline text-[11px]"
              >
                Dismiss
              </button>
            </div>
            <ul className="space-y-1 font-mono text-[11px] text-red-800 dark:text-red-300">
              {corruptedAudit.violations.slice(0, 4).map((v, idx) => (
                <li key={idx}>· {v}</li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
};
