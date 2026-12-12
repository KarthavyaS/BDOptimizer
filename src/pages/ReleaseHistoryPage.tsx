import React, { useState } from 'react';
import {
  CheckCircle2,
  Download,
  FileJson,
  Lock,
  Send,
  UserRound,
} from 'lucide-react';
import {
  OperatingRule,
  ReleaseRecord,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import { formatDuration } from '../utils/schedulingEngine';

interface ReleaseHistoryViewProps {
  snapshot: SnapshotPayload;
  scenarios: Scenario[];
  activeScenario: Scenario;
  rules: OperatingRule[];
  releases: ReleaseRecord[];
  onPublishRelease: (scenario: Scenario, notes: string) => Promise<void>;
  onNavigateToRules: () => void;
  approverName: string;
  approverRole: string;
  isPublishing: boolean;
}

export const ReleaseHistoryView: React.FC<ReleaseHistoryViewProps> = ({
  snapshot,
  scenarios,
  activeScenario,
  rules,
  releases,
  onPublishRelease,
  onNavigateToRules,
  approverName,
  approverRole,
  isPublishing,
}) => {
  const [selectedScenarioId, setSelectedScenarioId] = useState(
    activeScenario.scenario_id
  );
  const [releaseNotes, setReleaseNotes] = useState(
    'Verified weekly machining schedule approved for shop-floor dispatch.'
  );

  const candidate =
    scenarios.find((s) => s.scenario_id === selectedScenarioId) ?? activeScenario;
  const currentVersion = releases[0]?.schedule_version ?? 14;

  const conflictCount = rules.filter((r) => r.status === 'conflict').length;
  const zeroViolations = candidate.result.violations.length === 0;
  const canPublish = zeroViolations && conflictCount === 0;

  const handleExportJson = () => {
    const blob = new Blob(
      [
        JSON.stringify(
          {
            snapshot_id: snapshot.snapshot_id,
            scenario_id: candidate.scenario_id,
            run_id: candidate.result.run_id,
            scheduled_ops: candidate.result.scheduled_ops,
          },
          null,
          2
        ),
      ],
      { type: 'application/json' }
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `strataplan-${candidate.scenario_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleExportCsv = () => {
    const header = 'op_id,job_id,op_name,machine_id,start_min,end_min,duration_min,tardiness_min\n';
    const rows = candidate.result.scheduled_ops
      .map(
        (o) =>
          `${o.op_id},${o.job_id},"${o.op_name}",${o.machine_id},${o.start_min},${o.end_min},${o.duration_min},${o.tardiness_min}`
      )
      .join('\n');
    const blob = new Blob([header + rows], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `strataplan-${candidate.scenario_id}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      {/* Pre-Release Qualification & Sign-Off */}
      <section
        aria-label="Pre-Release Approval Gate"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 space-y-5"
      >
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <h2 className="font-display text-base font-semibold text-slate-900 dark:text-slate-100">
              Publish Verified Production Release
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Publication requires zero independent checker violations, resolved rule conflicts, and authorized planner sign-off.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleExportCsv}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Export CSV</span>
            </button>
            <button
              type="button"
              onClick={handleExportJson}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
            >
              <FileJson className="w-3.5 h-3.5" />
              <span>Export JSON</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 border-t border-slate-100 dark:border-slate-800 pt-5">
          {/* Scenario & Notes */}
          <div className="lg:col-span-2 space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="release-scenario-select"
                  className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
                >
                  Scenario Candidate to Release
                </label>
                <select
                  id="release-scenario-select"
                  value={candidate.scenario_id}
                  onChange={(e) => setSelectedScenarioId(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-semibold text-slate-900 dark:text-slate-100"
                >
                  {scenarios.map((s) => (
                    <option key={s.scenario_id} value={s.scenario_id}>
                      {s.name} ({formatDuration(s.result.total_tardiness_min)} tardiness)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div className="text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Concurrency Version Check
                </div>
                <div className="h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 flex items-center justify-between text-xs font-mono">
                  <span className="text-slate-500">Expected v{currentVersion}</span>
                  <span className="text-slate-900 dark:text-slate-100 font-semibold">
                    Next v{currentVersion + 1}
                  </span>
                </div>
              </div>
            </div>

            <div>
              <label
                htmlFor="release-notes-input"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Release & Shift Handoff Notes
              </label>
              <textarea
                id="release-notes-input"
                rows={3}
                value={releaseNotes}
                onChange={(e) => setReleaseNotes(e.target.value)}
                className="w-full p-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </div>
          </div>

          {/* Gate Checklist & Approver Sign-Off */}
          <div className="space-y-4 border-t lg:border-t-0 lg:border-l border-slate-100 dark:border-slate-800 pt-4 lg:pt-0 lg:pl-6">
            <div className="text-xs font-semibold text-slate-800 dark:text-slate-200">
              Release Readiness Gates
            </div>

            <div className="space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">
                  Independent Checker
                </span>
                <span
                  className={`font-semibold ${
                    zeroViolations
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-red-700 dark:text-red-400'
                  }`}
                >
                  {zeroViolations ? '0 Violations' : `${candidate.result.violations.length} Violations`}
                </span>
              </div>

              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">
                  Active Rule Conflicts
                </span>
                <span
                  className={`font-semibold ${
                    conflictCount === 0
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-amber-700 dark:text-amber-400'
                  }`}
                >
                  {conflictCount === 0 ? 'None' : `${conflictCount} Open (Rules tab)`}
                </span>
              </div>

            </div>

            <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center gap-3">
              <div className="flex -space-x-2" aria-hidden="true">
                <div className="w-8 h-8 rounded-full bg-slate-100 dark:bg-slate-800 ring-2 ring-white dark:ring-slate-900 flex items-center justify-center text-slate-600 dark:text-slate-300">
                  <UserRound className="w-4 h-4" />
                </div>
                <div className="w-8 h-8 rounded-full bg-slate-100 dark:bg-slate-800 ring-2 ring-white dark:ring-slate-900 flex items-center justify-center text-slate-600 dark:text-slate-300">
                  <UserRound className="w-4 h-4" />
                </div>
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400">
                Sign-off by <span className="font-semibold text-slate-700 dark:text-slate-300">{approverName}</span>
                {' · '}{approverRole}
              </div>
            </div>

            <button
              type="button"
              disabled={(!canPublish && conflictCount === 0) || isPublishing}
              onClick={() =>
                conflictCount > 0
                  ? onNavigateToRules()
                  : onPublishRelease(candidate, releaseNotes)
              }
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white disabled:opacity-40 transition-colors"
            >
              {canPublish ? (
                <Send className="w-3.5 h-3.5" />
              ) : (
                <Lock className="w-3.5 h-3.5" />
              )}
              <span>
                {isPublishing
                  ? 'Publishingâ€¦'
                  : conflictCount > 0
                    ? 'Resolve Conflicts in Rules'
                    : canPublish
                      ? `Publish Release v${currentVersion + 1}`
                      : 'Resolve Conflicts to Publish'}
              </span>
            </button>
          </div>
        </div>
      </section>

      {/* Immutable Audit Trail */}
      <section
        aria-label="Release Audit Trail"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
          <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
            Published Schedule Audit History
          </h2>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
                <th className="py-2.5 px-5 font-semibold">Release</th>
                <th className="py-2.5 px-4 font-semibold">Scenario & Snapshot</th>
                <th className="py-2.5 px-4 font-semibold">Approver</th>
                <th className="py-2.5 px-4 font-semibold text-right">Tardiness</th>
                <th className="py-2.5 px-4 font-semibold text-right">On-Time</th>
                <th className="py-2.5 px-5 font-semibold">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
              {releases.map((rel, idx) => (
                <tr key={rel.release_id} className="h-12">
                  <td className="px-5 font-mono font-semibold text-slate-900 dark:text-slate-100 whitespace-nowrap">
                    {rel.release_id} Â· v{rel.schedule_version}
                    {idx === 0 && (
                      <span className="ml-2 inline-flex items-center gap-1 font-sans text-[11px] text-emerald-700 dark:text-emerald-400">
                        <CheckCircle2 className="w-3 h-3" />
                        Active
                      </span>
                    )}
                  </td>
                  <td className="px-4">
                    <div className="font-medium text-slate-900 dark:text-slate-100">
                      {rel.scenario_name}
                    </div>
                    <div className="font-mono text-[11px] text-slate-500">
                      {rel.snapshot_id.slice(0, 14)}â€¦ Â· {rel.run_id}
                    </div>
                  </td>
                  <td className="px-4 whitespace-nowrap">
                    <div className="font-medium text-slate-900 dark:text-slate-100">
                      {rel.approved_by}
                    </div>
                    <div className="text-[11px] text-slate-500">{rel.approver_role}</div>
                  </td>
                  <td className="px-4 text-right font-mono tabular-nums text-slate-800 dark:text-slate-200">
                    {formatDuration(rel.total_tardiness_min)}
                  </td>
                  <td className="px-4 text-right font-mono tabular-nums text-slate-800 dark:text-slate-200">
                    {rel.on_time_pct}%
                  </td>
                  <td className="px-5 text-slate-600 dark:text-slate-400 max-w-xs truncate">
                    {rel.notes}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};

export default ReleaseHistoryView;

