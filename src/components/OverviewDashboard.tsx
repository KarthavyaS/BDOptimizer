import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  PlusCircle,
  RotateCcw,
  Search,
  Send,
  Wrench,
} from 'lucide-react';
import {
  BusinessProfile,
  OperatingRule,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import {
  formatDuration,
  formatHorizonMinute,
  getCompanyMetricEntries,
} from '../utils/schedulingEngine';
import { GanttBoard } from './GanttBoard';
import { OptimizationCharts } from './OptimizationCharts';

interface OverviewDashboardProps {
  snapshot: SnapshotPayload;
  scenarios: Scenario[];
  activeScenarioId: string;
  onSelectScenario: (id: string) => void;
  rules: OperatingRule[];
  onSimulateOutage: () => void;
  onSimulateRushJob: () => void;
  onResetSimulation: () => void;
  onNaturalLanguagePlan: (prompt: string) => Promise<void>;
  hasSimulatedChanges: boolean;
  isDark: boolean;
  isSolving: boolean;
  businessProfile: BusinessProfile;
}

export const OverviewDashboard: React.FC<OverviewDashboardProps> = ({
  snapshot,
  scenarios,
  activeScenarioId,
  onSelectScenario,
  rules,
  onSimulateOutage,
  onSimulateRushJob,
  onResetSimulation,
  onNaturalLanguagePlan,
  hasSimulatedChanges,
  isDark,
  isSolving,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'on_time' | 'late' | 'sla'>('all');
  const [nlPrompt, setNlPrompt] = useState('');

  const activeScenario =
    scenarios.find((s) => s.scenario_id === activeScenarioId) ?? scenarios[0];
  const baselineScenario = scenarios.find((s) => s.is_baseline);
  const result = activeScenario.result;
  const baselineResult = baselineScenario?.result;

  const tardinessDelta = baselineResult
    ? result.total_tardiness_min - baselineResult.total_tardiness_min
    : 0;

  // Build per-job completion ledger
  const jobRows = useMemo(() => {
    return snapshot.jobs.map((job) => {
      const ops = result.scheduled_ops
        .filter((s) => s.job_id === job.job_id)
        .sort((a, b) => a.start_min - b.start_min);
      const startMin = ops[0]?.start_min ?? 0;
      const endMin = ops.reduce((m, s) => Math.max(m, s.end_min), 0);
      const tardiness = Math.max(0, endMin - job.due_min);
      const slack = job.due_min - endMin;
      const machinesUsed = Array.from(new Set(ops.map((o) => o.machine_id))).join(' → ');
      return {
        job,
        startMin,
        endMin,
        tardiness,
        slack,
        machinesUsed,
        opCount: ops.length,
      };
    });
  }, [snapshot.jobs, result.scheduled_ops]);

  const filteredJobRows = useMemo(() => {
    return jobRows.filter((row) => {
      if (statusFilter === 'on_time' && row.tardiness > 0) return false;
      if (statusFilter === 'late' && row.tardiness === 0) return false;
      if (statusFilter === 'sla' && !row.job.hard_deadline) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        return (
          row.job.job_id.toLowerCase().includes(q) ||
          row.job.part_name.toLowerCase().includes(q) ||
          row.job.customer.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [jobRows, statusFilter, searchQuery]);

  const onTimePct = Math.round(
    (result.on_time_jobs / Math.max(1, result.total_jobs)) * 100
  );

  return (
    <div className="space-y-6">
      {/* Scenario Selector + Disruption What-If Controls */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-1.5 p-1 bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-lg">
          {scenarios.map((sc) => {
            const active = sc.scenario_id === activeScenario.scenario_id;
            return (
              <button
                key={sc.scenario_id}
                type="button"
                onClick={() => onSelectScenario(sc.scenario_id)}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                  active
                    ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                {sc.name}
                {sc.is_released ? ' · Released' : ''}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onSimulateOutage}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
          >
            <Wrench className="w-3.5 h-3.5 text-amber-700 dark:text-amber-400" />
            <span>Simulate CNC Breakdown</span>
          </button>

          <button
            type="button"
            onClick={onSimulateRushJob}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
          >
            <PlusCircle className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
            <span>Inject Rush Order</span>
          </button>

          {hasSimulatedChanges && (
            <button
              type="button"
              onClick={onResetSimulation}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Reset</span>
            </button>
          )}
        </div>
      </div>

      {/* Plain-English Optimization Request Bar */}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (!nlPrompt.trim() || isSolving) return;
          const p = nlPrompt.trim();
          setNlPrompt('');
          await onNaturalLanguagePlan(p);
        }}
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-3.5 flex flex-col md:flex-row md:items-center gap-3"
      >
        <div className="flex-1 flex items-center gap-2.5 min-w-0">
          <input
            type="text"
            value={nlPrompt}
            onChange={(e) => setNlPrompt(e.target.value)}
            placeholder='Describe a planning rule or scenario (e.g., "Company A has 80 shipped, 20 damaged; Company B has 90 shipped, 10 damaged")…'
            aria-label="Natural language planning instruction"
            className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-950 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() =>
              setNlPrompt('Allow 2h evening overtime and protect strict SLA deadlines')
            }
            className="px-2.5 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-[11px] text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap"
          >
            +2h Overtime SLA
          </button>
          <button
            type="button"
            onClick={() =>
              setNlPrompt('Keep existing assignments stable with minimal schedule churn')
            }
            className="px-2.5 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-[11px] text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap"
          >
            Minimal Churn
          </button>
          <button
            type="submit"
            disabled={isSolving || !nlPrompt.trim()}
            className="inline-flex items-center gap-1.5 h-9 px-3.5 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-xs font-semibold text-white disabled:opacity-40 whitespace-nowrap"
          >
            <Send className="w-3.5 h-3.5" />
            <span>{isSolving ? 'Optimizing…' : 'Plan Request'}</span>
          </button>
        </div>
      </form>

      {/* Entity / Company metric strip (when loaded from CSV or Prompt Studio) */}
      {snapshot.company_metrics && snapshot.company_metrics.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
          {snapshot.company_metrics.map((cm) => (
            <div
              key={cm.company}
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4 flex items-center justify-between gap-3"
            >
              <div>
                <div className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                  {cm.company}
                </div>
                <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                  {cm.total_units} total {cm.item_label ?? 'units'}
                </div>
              </div>
              <div className="text-right font-mono text-xs tabular-nums space-y-0.5">
                {getCompanyMetricEntries(cm)
                  .filter((metric) => metric.kind !== 'total')
                  .map((metric) => (
                    <div
                      key={metric.key}
                      className={
                        metric.kind === 'issue'
                          ? 'text-red-700 dark:text-red-400 font-semibold'
                          : metric.kind === 'positive'
                            ? 'text-emerald-700 dark:text-emerald-400 font-semibold'
                            : 'text-slate-600 dark:text-slate-300'
                      }
                    >
                      {metric.value} {metric.label}
                    </div>
                  ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 4-Column KPI Strip (single elevation, tabular numerals, zero pills) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Total Tardiness
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-2">
            <span className="font-mono text-2xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
              {formatDuration(result.total_tardiness_min)}
            </span>
            {baselineResult && activeScenario.scenario_id !== baselineScenario?.scenario_id && (
              <span
                className={`font-mono text-xs tabular-nums font-medium ${
                  tardinessDelta <= 0
                    ? 'text-emerald-700 dark:text-emerald-400'
                    : 'text-amber-700 dark:text-amber-400'
                }`}
              >
                {tardinessDelta <= 0 ? '' : '+'}
                {formatDuration(tardinessDelta)} vs EDD
              </span>
            )}
          </div>
          <div className="mt-1.5 text-xs text-slate-500 dark:text-slate-400 tabular-nums">
            Weighted score: {result.weighted_tardiness} · Gap {result.relative_gap_pct.toFixed(1)}%
          </div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
            On-Time Delivery
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-2">
            <span className="font-mono text-2xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
              {onTimePct}%
            </span>
            <span className="font-mono text-xs tabular-nums text-slate-600 dark:text-slate-300">
              {result.on_time_jobs} / {result.total_jobs} orders
            </span>
          </div>
          <div className="mt-1.5 text-xs text-slate-500 dark:text-slate-400">
            Hard SLA contracts satisfied
          </div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Makespan & Utilization
          </div>
          <div className="mt-2 flex items-baseline justify-between gap-2">
            <span className="font-mono text-2xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
              {formatHorizonMinute(result.makespan_min)}
            </span>
            <span className="font-mono text-xs tabular-nums text-slate-600 dark:text-slate-300">
              {result.utilization_pct.toFixed(1)}% util
            </span>
          </div>
          <div className="mt-1.5 text-xs text-slate-500 dark:text-slate-400 tabular-nums">
            Overtime used: {formatDuration(result.overtime_min)}
          </div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Independent Checker
          </div>
          <div className="mt-2 flex items-center gap-2">
            {result.violations.length === 0 ? (
              <>
                <CheckCircle2 className="w-5 h-5 text-emerald-700 dark:text-emerald-400 shrink-0" />
                <span className="font-display text-lg font-semibold text-emerald-800 dark:text-emerald-300">
                  Verified · 0 Violations
                </span>
              </>
            ) : (
              <>
                <AlertTriangle className="w-5 h-5 text-red-700 dark:text-red-400 shrink-0" />
                <span className="font-display text-lg font-semibold text-red-800 dark:text-red-300">
                  {result.violations.length} Violations
                </span>
              </>
            )}
          </div>
          <div className="mt-1.5 text-xs text-slate-500 dark:text-slate-400 tabular-nums">
            {snapshot.assumptions.length} active assumption{snapshot.assumptions.length === 1 ? '' : 's'} · {result.churn_ops_count} moved ops
          </div>
        </div>
      </div>

      {/* Dominant Visual Anchor: Interactive Gantt Schedule */}
      <GanttBoard
        machines={snapshot.machines}
        jobs={snapshot.jobs}
        disruptions={snapshot.disruptions}
        result={result}
        baselineResult={
          activeScenario.scenario_id === baselineScenario?.scenario_id
            ? undefined
            : baselineResult
        }
        rules={rules}
        allowOvertime={activeScenario.spec.allow_overtime}
      />

      {/* Resource Utilization Heatmap & Bottleneck Load (Apache ECharts) */}
      <OptimizationCharts
        machines={snapshot.machines}
        result={result}
        isDark={isDark}
      />

      {/* Order Completion Ledger */}
      <section
        aria-label="Production Order Completion Ledger"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              Order Completion & Delivery Ledger
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              {activeScenario.subtitle}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter orders or parts…"
                aria-label="Filter orders or parts"
                className="h-8 pl-8 pr-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </div>

            <div className="inline-flex items-center p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
              {(
                [
                  { id: 'all', label: 'All' },
                  { id: 'on_time', label: 'On Time' },
                  { id: 'late', label: 'Late' },
                  { id: 'sla', label: 'Hard SLA' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setStatusFilter(tab.id)}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                    statusFilter === tab.id
                      ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-xs font-semibold text-slate-500 dark:text-slate-400">
                <th className="py-2.5 px-5">Order</th>
                <th className="py-2.5 px-4">Part & Customer</th>
                <th className="py-2.5 px-4 text-right">Qty</th>
                <th className="py-2.5 px-4">Routing Path</th>
                <th className="py-2.5 px-4 text-right">Completion</th>
                <th className="py-2.5 px-4 text-right">Due Date</th>
                <th className="py-2.5 px-5 text-right">Slack / Tardiness</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80 text-xs">
              {filteredJobRows.length === 0 ? (
                <tr>
                  <td
                    colSpan={7}
                    className="py-8 text-center text-slate-500 dark:text-slate-400"
                  >
                    No production orders match the current filter.
                  </td>
                </tr>
              ) : (
                filteredJobRows.map(({ job, endMin, tardiness, slack, machinesUsed }) => (
                  <tr
                    key={job.job_id}
                    className="h-10 hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition-colors"
                  >
                    <td className="py-2.5 px-5 font-mono font-semibold text-slate-900 dark:text-slate-100 whitespace-nowrap">
                      {job.job_id}
                      {job.hard_deadline ? (
                        <span className="ml-2 text-[11px] font-sans font-medium text-blue-700 dark:text-blue-400">
                          SLA
                        </span>
                      ) : null}
                    </td>
                    <td className="py-2.5 px-4">
                      <span className="font-medium text-slate-900 dark:text-slate-100">
                        {job.part_name}
                      </span>
                      <span className="text-slate-400 mx-1.5">·</span>
                      <span className="text-slate-500 dark:text-slate-400">
                        {job.customer}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                      {job.quantity}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-slate-600 dark:text-slate-400 whitespace-nowrap">
                      {machinesUsed}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-slate-800 dark:text-slate-200 whitespace-nowrap">
                      {formatHorizonMinute(endMin)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-slate-600 dark:text-slate-400 whitespace-nowrap">
                      {formatHorizonMinute(job.due_min)}
                    </td>
                    <td className="py-2.5 px-5 text-right font-mono tabular-nums font-semibold whitespace-nowrap">
                      {tardiness > 0 ? (
                        <span className="text-red-700 dark:text-red-400">
                          Late +{formatDuration(tardiness)}
                        </span>
                      ) : (
                        <span className="text-emerald-700 dark:text-emerald-400">
                          {formatDuration(slack)} buffer
                        </span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
