import React, { useMemo, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  GitCompareArrows,
  Play,
  SlidersHorizontal,
} from 'lucide-react';
import {
  BusinessProfile,
  ObjectiveWeights,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import {
  buildExplanation,
  computeScheduleCost,
  formatDuration,
  formatHorizonMinute,
  getCompanyMetricEntries,
} from '../utils/schedulingEngine';

interface ScenarioComparisonProps {
  snapshot: SnapshotPayload;
  scenarios: Scenario[];
  businessProfile: BusinessProfile;
  currencySymbol: string;
  onCreateScenario: (params: {
    name: string;
    allowOvertime: boolean;
    enforceHardDeadlines: boolean;
    weights: ObjectiveWeights;
  }) => Promise<void>;
  onActivateScenario: (scenarioId: string) => void;
  isSolving: boolean;
}

export const ScenarioComparison: React.FC<ScenarioComparisonProps> = ({
  snapshot,
  scenarios,
  businessProfile,
  currencySymbol,
  onCreateScenario,
  onActivateScenario,
  isSolving,
}) => {
  const [leftId, setLeftId] = useState<string>(
    scenarios.find((s) => s.is_baseline)?.scenario_id ?? scenarios[0]?.scenario_id ?? ''
  );
  const [rightId, setRightId] = useState<string>(
    scenarios.find((s) => !s.is_baseline)?.scenario_id ?? scenarios[0]?.scenario_id ?? ''
  );
  const [showBuilder, setShowBuilder] = useState(false);

  // Builder form state
  const [newName, setNewName] = useState('Custom Trade-Off · Low Churn');
  const [allowOvertime, setAllowOvertime] = useState(false);
  const [enforceHard, setEnforceHard] = useState(true);
  const [tardinessWeight, setTardinessWeight] = useState(15);
  const [overtimeWeight, setOvertimeWeight] = useState(6);
  const [churnWeight, setChurnWeight] = useState(8);

  const leftScenario = scenarios.find((s) => s.scenario_id === leftId) ?? scenarios[0];
  const rightScenario = scenarios.find((s) => s.scenario_id === rightId) ?? scenarios[0];

  const companyMetricColumns = useMemo(() => {
    const columns = new Map<string, { key: string; label: string }>();
    snapshot.company_metrics?.forEach((metric) => {
      getCompanyMetricEntries(metric)
        .filter((entry) => entry.kind !== 'total')
        .forEach((entry) => {
          columns.set(entry.key, { key: entry.key, label: entry.label });
        });
    });
    return Array.from(columns.values());
  }, [snapshot.company_metrics]);

  const explanation = useMemo(() => {
    if (!leftScenario || !rightScenario) return null;
    return buildExplanation(rightScenario.result, leftScenario.result);
  }, [leftScenario, rightScenario]);

  // Compute operation-level diffs between left (reference) and right (candidate)
  const opDiffs = useMemo(() => {
    if (!leftScenario || !rightScenario) return [];
    const leftMap = new Map(leftScenario.result.scheduled_ops.map((o) => [o.op_id, o]));
    return rightScenario.result.scheduled_ops
      .map((rOp) => {
        const lOp = leftMap.get(rOp.op_id);
        if (!lOp) return null;
        const startDelta = rOp.start_min - lOp.start_min;
        const machineChanged = rOp.machine_id !== lOp.machine_id;
        if (startDelta === 0 && !machineChanged) return null;
        return {
          op_id: rOp.op_id,
          job_id: rOp.job_id,
          op_name: rOp.op_name,
          from_machine: lOp.machine_id,
          to_machine: rOp.machine_id,
          machineChanged,
          from_start: lOp.start_min,
          to_start: rOp.start_min,
          startDelta,
          tardinessDelta: rOp.tardiness_min - lOp.tardiness_min,
        };
      })
      .filter((d): d is NonNullable<typeof d> => d !== null);
  }, [leftScenario, rightScenario]);

  const maxTardiness = Math.max(
    60,
    ...scenarios.map((s) => s.result.total_tardiness_min)
  );
  const maxOvertime = Math.max(
    60,
    ...scenarios.map((s) => s.result.overtime_min)
  );

  const handleBuilderSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onCreateScenario({
      name: newName.trim() || 'Custom Scenario',
      allowOvertime,
      enforceHardDeadlines: enforceHard,
      weights: {
        tardiness_weight: tardinessWeight,
        overtime_weight: overtimeWeight,
        churn_weight: churnWeight,
        objective_order: ['tardiness', 'overtime', 'churn'],
      },
    });
    setShowBuilder(false);
  };

  if (!leftScenario || !rightScenario) return null;

  const tardDelta =
    rightScenario.result.total_tardiness_min - leftScenario.result.total_tardiness_min;
  const otDelta = rightScenario.result.overtime_min - leftScenario.result.overtime_min;
  const makespanDelta =
    rightScenario.result.makespan_min - leftScenario.result.makespan_min;

  const leftCost = computeScheduleCost(
    snapshot,
    leftScenario.result,
    businessProfile.late_penalty_per_hour_usd,
    businessProfile.overtime_multiplier
  );
  const rightCost = computeScheduleCost(
    snapshot,
    rightScenario.result,
    businessProfile.late_penalty_per_hour_usd,
    businessProfile.overtime_multiplier
  );
  const costDelta = rightCost.total_cost - leftCost.total_cost;

  return (
    <div className="space-y-6">
      {/* Header Controls */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <label
              htmlFor="left-scenario-select"
              className="block text-[11px] font-medium text-slate-500 dark:text-slate-400 mb-1"
            >
              Reference Plan (A)
            </label>
            <select
              id="left-scenario-select"
              value={leftScenario.scenario_id}
              onChange={(e) => setLeftId(e.target.value)}
              className="h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-semibold text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              {scenarios.map((s) => (
                <option key={s.scenario_id} value={s.scenario_id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>

          <GitCompareArrows className="w-4 h-4 text-slate-400 mt-4 hidden sm:block" />

          <div>
            <label
              htmlFor="right-scenario-select"
              className="block text-[11px] font-medium text-slate-500 dark:text-slate-400 mb-1"
            >
              Candidate Plan (B)
            </label>
            <select
              id="right-scenario-select"
              value={rightScenario.scenario_id}
              onChange={(e) => setRightId(e.target.value)}
              className="h-9 px-3 rounded-lg border border-blue-300 dark:border-blue-700 bg-blue-50/40 dark:bg-blue-950/30 text-xs font-semibold text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
            >
              {scenarios.map((s) => (
                <option key={s.scenario_id} value={s.scenario_id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="text-xs font-mono text-slate-500 dark:text-slate-400 mr-2">
            Snapshot {snapshot.snapshot_id.slice(0, 12)}…
          </div>
          <button
            type="button"
            onClick={() => setShowBuilder((v) => !v)}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs font-semibold text-slate-800 dark:text-slate-100 hover:bg-slate-50 dark:hover:bg-slate-700 transition-colors whitespace-nowrap"
          >
            <SlidersHorizontal className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
            <span>{showBuilder ? 'Hide Objective Builder' : 'New Scenario Trade-Off'}</span>
          </button>

          <button
            type="button"
            onClick={() => onActivateScenario(rightScenario.scenario_id)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white transition-colors whitespace-nowrap"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>Inspect B on Gantt</span>
          </button>
        </div>
      </div>

      {snapshot.company_metrics && snapshot.company_metrics.length > 0 && (
        <section
          aria-label="Company Comparison"
          className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
        >
          <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              Company Comparison · Extracted Data
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Every company and metric captured from the uploaded CSV or Prompt Studio text.
            </p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
                  <th className="py-2.5 px-5 font-semibold">Company</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Total</th>
                  {companyMetricColumns.map((column) => (
                    <th
                      key={column.key}
                      className="py-2.5 px-4 font-semibold text-right whitespace-nowrap"
                    >
                      {column.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                {snapshot.company_metrics.map((company) => {
                  const entries = getCompanyMetricEntries(company);
                  const entryByKey = new Map(entries.map((entry) => [entry.key, entry]));
                  return (
                    <tr key={company.company} className="h-11">
                      <td className="px-5">
                        <div className="font-semibold text-slate-900 dark:text-slate-100">
                          {company.company}
                        </div>
                        <div className="text-[11px] text-slate-500 dark:text-slate-400">
                          {company.item_label ?? 'units'}
                        </div>
                      </td>
                      <td className="px-4 text-right font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                        {company.total_units}
                      </td>
                      {companyMetricColumns.map((column) => {
                        const entry = entryByKey.get(column.key);
                        return (
                          <td
                            key={column.key}
                            className={`px-4 text-right font-mono tabular-nums ${
                              entry?.kind === 'issue'
                                ? 'text-red-700 dark:text-red-400 font-semibold'
                                : entry?.kind === 'positive'
                                  ? 'text-emerald-700 dark:text-emerald-400'
                                  : 'text-slate-700 dark:text-slate-300'
                            }`}
                          >
                            {entry?.value ?? '—'}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Collapsible Objective Priority Builder */}
      {showBuilder && (
        <form
          onSubmit={handleBuilderSubmit}
          className="bg-white dark:bg-slate-900 border border-blue-200 dark:border-blue-900 rounded-xl p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <div>
              <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                Create New Scenario on Current Snapshot
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Adjust objective hierarchy weights and shift policy, then solve and verify.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="md:col-span-2">
              <label
                htmlFor="scenario-name-input"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1"
              >
                Scenario Name
              </label>
              <input
                id="scenario-name-input"
                type="text"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </div>

            <label className="flex items-center gap-2.5 pt-5 text-xs font-medium text-slate-700 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={allowOvertime}
                onChange={(e) => setAllowOvertime(e.target.checked)}
                className="rounded border-slate-300 text-blue-700 focus:ring-blue-600"
              />
              <span>Allow Overtime (17:00–19:00)</span>
            </label>

            <label className="flex items-center gap-2.5 pt-5 text-xs font-medium text-slate-700 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={enforceHard}
                onChange={(e) => setEnforceHard(e.target.checked)}
                className="rounded border-slate-300 text-blue-700 focus:ring-blue-600"
              />
              <span>Enforce Hard SLA Deadlines</span>
            </label>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-1">
            <div>
              <div className="flex justify-between text-xs mb-1">
                <span className="text-slate-600 dark:text-slate-300">1. Tardiness Weight</span>
                <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                  {tardinessWeight}
                </span>
              </div>
              <input
                type="range"
                min={1}
                max={30}
                value={tardinessWeight}
                onChange={(e) => setTardinessWeight(Number(e.target.value))}
                className="w-full accent-blue-700"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs mb-1">
                <span className="text-slate-600 dark:text-slate-300">2. Overtime Weight</span>
                <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                  {overtimeWeight}
                </span>
              </div>
              <input
                type="range"
                min={1}
                max={20}
                value={overtimeWeight}
                onChange={(e) => setOvertimeWeight(Number(e.target.value))}
                className="w-full accent-blue-700"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs mb-1">
                <span className="text-slate-600 dark:text-slate-300">3. Churn Penalty Weight</span>
                <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                  {churnWeight}
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={20}
                value={churnWeight}
                onChange={(e) => setChurnWeight(Number(e.target.value))}
                className="w-full accent-blue-700"
              />
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100 dark:border-slate-800">
            <button
              type="button"
              onClick={() => setShowBuilder(false)}
              className="px-3.5 py-2 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSolving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{isSolving ? 'Solving…' : 'Solve & Compare'}</span>
            </button>
          </div>
        </form>
      )}

      {/* Side-by-Side Comparison Matrix + Portfolio Visual Bars */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="xl:col-span-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              Trade-Off Matrix · Plan A vs Plan B
            </h2>
          </div>

          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
                <th className="py-2.5 px-5 font-semibold">Metric</th>
                <th className="py-2.5 px-4 font-semibold text-right">{leftScenario.name}</th>
                <th className="py-2.5 px-4 font-semibold text-right text-blue-800 dark:text-blue-300">
                  {rightScenario.name}
                </th>
                <th className="py-2.5 px-5 font-semibold text-right">Delta (B − A)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  Total Tardiness
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {formatDuration(leftScenario.result.total_tardiness_min)}
                </td>
                <td className="px-4 text-right font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                  {formatDuration(rightScenario.result.total_tardiness_min)}
                </td>
                <td
                  className={`px-5 text-right font-mono tabular-nums font-semibold ${
                    tardDelta <= 0
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-red-700 dark:text-red-400'
                  }`}
                >
                  {tardDelta > 0 ? `+${formatDuration(tardDelta)}` : tardDelta < 0 ? `-${formatDuration(Math.abs(tardDelta))}` : '0m'}
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  Weighted Tardiness Score
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {leftScenario.result.weighted_tardiness}
                </td>
                <td className="px-4 text-right font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                  {rightScenario.result.weighted_tardiness}
                </td>
                <td className="px-5 text-right font-mono tabular-nums text-slate-600 dark:text-slate-300">
                  {(
                    rightScenario.result.weighted_tardiness -
                    leftScenario.result.weighted_tardiness
                  ).toFixed(1)}
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  Approved Overtime Used
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {formatDuration(leftScenario.result.overtime_min)}
                </td>
                <td className="px-4 text-right font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                  {formatDuration(rightScenario.result.overtime_min)}
                </td>
                <td
                  className={`px-5 text-right font-mono tabular-nums ${
                    otDelta > 0
                      ? 'text-amber-700 dark:text-amber-400'
                      : 'text-emerald-700 dark:text-emerald-400'
                  }`}
                >
                  {otDelta > 0 ? `+${formatDuration(otDelta)}` : otDelta < 0 ? `-${formatDuration(Math.abs(otDelta))}` : '0m'}
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  Horizon Makespan
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {formatHorizonMinute(leftScenario.result.makespan_min)}
                </td>
                <td className="px-4 text-right font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                  {formatHorizonMinute(rightScenario.result.makespan_min)}
                </td>
                <td className="px-5 text-right font-mono tabular-nums text-slate-600 dark:text-slate-300">
                  {makespanDelta > 0 ? `+${formatDuration(makespanDelta)}` : makespanDelta < 0 ? `-${formatDuration(Math.abs(makespanDelta))}` : '0m'}
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  Estimated Total Cost (Runtime + OT + Penalty)
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {currencySymbol}{leftCost.total_cost.toLocaleString()}
                </td>
                <td className="px-4 text-right font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                  {currencySymbol}{rightCost.total_cost.toLocaleString()}
                </td>
                <td
                  className={`px-5 text-right font-mono tabular-nums font-semibold ${
                    costDelta <= 0
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-amber-700 dark:text-amber-400'
                  }`}
                >
                  {costDelta > 0
                    ? `+${currencySymbol}${costDelta.toLocaleString()}`
                    : costDelta < 0
                      ? `-${currencySymbol}${Math.abs(costDelta).toLocaleString()}`
                      : `${currencySymbol}0`}
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-500 dark:text-slate-400">
                  Late Delivery Penalty Breakdown
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-500 dark:text-slate-400">
                  {currencySymbol}{leftCost.late_penalty_cost.toLocaleString()}
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-500 dark:text-slate-400">
                  {currencySymbol}{rightCost.late_penalty_cost.toLocaleString()}
                </td>
                <td className="px-5 text-right font-mono tabular-nums text-slate-500 dark:text-slate-400">
                  {currencySymbol}{(rightCost.late_penalty_cost - leftCost.late_penalty_cost).toLocaleString()}
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  On-Time Orders
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {leftScenario.result.on_time_jobs} / {leftScenario.result.total_jobs}
                </td>
                <td className="px-4 text-right font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                  {rightScenario.result.on_time_jobs} / {rightScenario.result.total_jobs}
                </td>
                <td className="px-5 text-right font-mono tabular-nums text-slate-600 dark:text-slate-300">
                  {rightScenario.result.on_time_jobs - leftScenario.result.on_time_jobs >= 0
                    ? `+${rightScenario.result.on_time_jobs - leftScenario.result.on_time_jobs}`
                    : rightScenario.result.on_time_jobs - leftScenario.result.on_time_jobs}
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  Solver Proof & Relative Gap
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-600 dark:text-slate-300">
                  {leftScenario.result.status} · {leftScenario.result.relative_gap_pct.toFixed(1)}%
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {rightScenario.result.status} · {rightScenario.result.relative_gap_pct.toFixed(1)}%
                </td>
                <td className="px-5 text-right font-mono tabular-nums text-slate-500">
                  {rightScenario.result.solve_time_ms}ms
                </td>
              </tr>

              <tr className="h-10">
                <td className="px-5 font-medium text-slate-700 dark:text-slate-300">
                  Checker Verification
                </td>
                <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                  {leftScenario.result.violations.length} violations
                </td>
                <td className="px-4 text-right font-mono tabular-nums font-semibold text-emerald-700 dark:text-emerald-400">
                  {rightScenario.result.violations.length} violations
                </td>
                <td className="px-5 text-right text-slate-500">
                  {rightScenario.result.violations.length === 0 ? 'Publishable' : 'Blocked'}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* All-Scenario Visual Trade-Off Comparison */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 flex flex-col justify-between">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              Scenario Frontier Comparison
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Tardiness vs. Overtime trade-off across all solved runs.
            </p>

            <div className="mt-5 space-y-4">
              {scenarios.map((sc) => {
                const tardPct = Math.round(
                  (sc.result.total_tardiness_min / maxTardiness) * 100
                );
                const otPct = Math.round(
                  (sc.result.overtime_min / maxOvertime) * 100
                );
                const isSelected = sc.scenario_id === rightScenario.scenario_id;
                return (
                  <div
                    key={sc.scenario_id}
                    className={`p-3 rounded-lg border transition-colors ${
                      isSelected
                        ? 'border-blue-300 dark:border-blue-800 bg-blue-50/40 dark:bg-blue-950/20'
                        : 'border-slate-100 dark:border-slate-800'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs mb-2">
                      <span className="font-semibold text-slate-800 dark:text-slate-200 truncate">
                        {sc.name}
                      </span>
                      <span className="font-mono tabular-nums text-[11px] text-slate-500 dark:text-slate-400">
                        {sc.result.utilization_pct.toFixed(0)}% util
                      </span>
                    </div>

                    <div className="space-y-1.5">
                      <div className="flex items-center gap-2 text-[11px]">
                        <span className="w-16 text-slate-500 dark:text-slate-400">Tardiness</span>
                        <div className="flex-1 h-2 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
                          <div
                            style={{ width: `${Math.max(sc.result.total_tardiness_min > 0 ? 6 : 0, tardPct)}%` }}
                            className="h-full bg-blue-700 dark:bg-blue-500 rounded-full"
                          />
                        </div>
                        <span className="w-12 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                          {formatDuration(sc.result.total_tardiness_min)}
                        </span>
                      </div>

                      <div className="flex items-center gap-2 text-[11px]">
                        <span className="w-16 text-slate-500 dark:text-slate-400">Overtime</span>
                        <div className="flex-1 h-2 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
                          <div
                            style={{ width: `${Math.max(sc.result.overtime_min > 0 ? 6 : 0, otPct)}%` }}
                            className="h-full bg-amber-600 dark:bg-amber-500 rounded-full"
                          />
                        </div>
                        <span className="w-12 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                          {formatDuration(sc.result.overtime_min)}
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
            Gap definition: (incumbent − lower bound) / max(1, |incumbent|)
          </div>
        </div>
      </div>

      {/* Plain-English Explanation + Operation Movement Diff */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {explanation && (
          <section
            aria-label="Plain-English Scenario Explanation"
            className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4"
          >
            <div>
              <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                Explanation Summary
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Verified explanation comparing Plan B against Plan A.
              </p>
            </div>

            <p className="text-sm text-slate-800 dark:text-slate-200 leading-relaxed">
              {explanation.summary}
            </p>

            <div className="border-t border-slate-100 dark:border-slate-800 pt-3">
              <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                Primary Drivers
              </div>
              <ul className="space-y-1.5 text-xs text-slate-600 dark:text-slate-400">
                {explanation.key_drivers.map((drv, i) => (
                  <li key={i} className="leading-relaxed">
                    {i + 1}. {drv}
                  </li>
                ))}
              </ul>
            </div>

            <div className="border-t border-slate-100 dark:border-slate-800 pt-3">
              <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                Trade-Off Notes
              </div>
              <ul className="space-y-1 text-xs text-slate-600 dark:text-slate-400">
                {explanation.tradeoffs.map((tf, i) => (
                  <li key={i}>· {tf}</li>
                ))}
              </ul>
            </div>
          </section>
        )}

        <section
          aria-label="Operation-Level Schedule Changes"
          className="xl:col-span-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
        >
          <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <div>
              <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                Operation Assignments Changed ({opDiffs.length})
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Every start-time shift and machine reallocation between Plan A and Plan B.
              </p>
            </div>
          </div>

          <div className="overflow-x-auto max-h-80 overflow-y-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="sticky top-0 bg-slate-50 dark:bg-slate-950 border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
                <tr>
                  <th className="py-2.5 px-5 font-semibold">Operation</th>
                  <th className="py-2.5 px-4 font-semibold">Machine</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Plan A Start</th>
                  <th className="py-2.5 px-4 font-semibold text-right">Plan B Start</th>
                  <th className="py-2.5 px-5 font-semibold text-right">Time Shift</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                {opDiffs.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-slate-500">
                      Plan A and Plan B share identical operation timings and machine assignments.
                    </td>
                  </tr>
                ) : (
                  opDiffs.map((d) => (
                    <tr
                      key={d.op_id}
                      className="h-10 hover:bg-slate-50/80 dark:hover:bg-slate-800/40"
                    >
                      <td className="px-5 whitespace-nowrap">
                        <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                          {d.op_id}
                        </span>
                        <span className="text-slate-400 mx-1.5">·</span>
                        <span className="text-slate-600 dark:text-slate-300">{d.op_name}</span>
                      </td>
                      <td className="px-4 font-mono whitespace-nowrap">
                        {d.machineChanged ? (
                          <span className="inline-flex items-center gap-1 text-blue-700 dark:text-blue-400 font-semibold">
                            <span>{d.from_machine}</span>
                            <ArrowRight className="w-3 h-3" />
                            <span>{d.to_machine}</span>
                          </span>
                        ) : (
                          <span className="text-slate-600 dark:text-slate-400">
                            {d.to_machine}
                          </span>
                        )}
                      </td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-500 dark:text-slate-400 whitespace-nowrap">
                        {formatHorizonMinute(d.from_start)}
                      </td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-900 dark:text-slate-100 whitespace-nowrap">
                        {formatHorizonMinute(d.to_start)}
                      </td>
                      <td
                        className={`px-5 text-right font-mono tabular-nums font-semibold whitespace-nowrap ${
                          d.startDelta < 0
                            ? 'text-emerald-700 dark:text-emerald-400'
                            : d.startDelta > 0
                              ? 'text-amber-700 dark:text-amber-400'
                              : 'text-slate-500'
                        }`}
                      >
                        {d.startDelta < 0
                          ? `-${formatDuration(Math.abs(d.startDelta))}`
                          : d.startDelta > 0
                            ? `+${formatDuration(d.startDelta)}`
                            : 'Reassigned'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
};
