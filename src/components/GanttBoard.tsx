import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Clock,
  Eye,
  GitBranch,
  Info,
  Layers,
  X,
} from 'lucide-react';
import {
  Disruption,
  Job,
  Machine,
  OperatingRule,
  RunResult,
  ScheduledOp,
} from '../contracts/models';
import {
  DAY_MINUTES,
  formatDuration,
  formatHorizonMinute,
  REGULAR_SHIFT_DURATION,
} from '../utils/schedulingEngine';

interface GanttBoardProps {
  machines: Machine[];
  jobs: Job[];
  disruptions: Disruption[];
  result: RunResult;
  baselineResult?: RunResult;
  rules: OperatingRule[];
  allowOvertime: boolean;
  onSelectJobFilter?: (jobId: string | null) => void;
}

const DISPLAY_DAY_SPAN = 660; // 08:00 to 19:00 (11 hours visible per workday)
const DAY_NAMES = ['Mon Dec 14', 'Tue Dec 15', 'Wed Dec 16', 'Thu Dec 17', 'Fri Dec 18'];
const ROW_HEIGHT = 68;
const LEFT_COL_WIDTH = 216;

const JOB_PALETTE = [
  { bg: 'bg-blue-50 dark:bg-blue-950/60', border: 'border-blue-300 dark:border-blue-700', text: 'text-blue-950 dark:text-blue-100', sub: 'text-blue-700 dark:text-blue-300' },
  { bg: 'bg-teal-50 dark:bg-teal-950/60', border: 'border-teal-300 dark:border-teal-700', text: 'text-teal-950 dark:text-teal-100', sub: 'text-teal-700 dark:text-teal-300' },
  { bg: 'bg-indigo-50 dark:bg-indigo-950/60', border: 'border-indigo-300 dark:border-indigo-700', text: 'text-indigo-950 dark:text-indigo-100', sub: 'text-indigo-700 dark:text-indigo-300' },
  { bg: 'bg-sky-50 dark:bg-sky-950/60', border: 'border-sky-300 dark:border-sky-700', text: 'text-sky-950 dark:text-sky-100', sub: 'text-sky-700 dark:text-sky-300' },
  { bg: 'bg-slate-100 dark:bg-slate-800/80', border: 'border-slate-300 dark:border-slate-600', text: 'text-slate-900 dark:text-slate-100', sub: 'text-slate-600 dark:text-slate-300' },
  { bg: 'bg-cyan-50 dark:bg-cyan-950/60', border: 'border-cyan-300 dark:border-cyan-700', text: 'text-cyan-950 dark:text-cyan-100', sub: 'text-cyan-700 dark:text-cyan-300' },
];

function toDisplayMin(horizonMin: number): number {
  const safe = Math.max(0, horizonMin);
  const dayIdx = Math.floor(safe / DAY_MINUTES);
  const offset = safe % DAY_MINUTES;
  return dayIdx * DISPLAY_DAY_SPAN + Math.min(DISPLAY_DAY_SPAN, offset);
}

function getJobColor(jobId: string) {
  let sum = 0;
  for (let i = 0; i < jobId.length; i++) sum += jobId.charCodeAt(i);
  return JOB_PALETTE[sum % JOB_PALETTE.length];
}

export const GanttBoard: React.FC<GanttBoardProps> = ({
  machines,
  jobs,
  disruptions,
  result,
  baselineResult,
  rules,
  allowOvertime,
}) => {
  const [visibleDays, setVisibleDays] = useState<2 | 3 | 5>(5);
  const [showBaselineOverlay, setShowBaselineOverlay] = useState(false);
  const [showPrecedence, setShowPrecedence] = useState(true);
  const [jobFilter, setJobFilter] = useState<string>('ALL');
  const [selectedOp, setSelectedOp] = useState<ScheduledOp | null>(null);
  const [hoveredOpId, setHoveredOpId] = useState<string | null>(null);

  const totalDisplayMinutes = visibleDays * DISPLAY_DAY_SPAN;
  const chartPixelWidth = visibleDays === 2 ? 920 : visibleDays === 3 ? 1080 : 1280;
  const pxPerMin = chartPixelWidth / totalDisplayMinutes;

  const jobMap = useMemo(() => {
    const m = new Map<string, Job>();
    jobs.forEach((j) => m.set(j.job_id, j));
    return m;
  }, [jobs]);

  const machineIndexMap = useMemo(() => {
    const m = new Map<string, number>();
    machines.forEach((mc, idx) => m.set(mc.machine_id, idx));
    return m;
  }, [machines]);

  const selectedJobId = selectedOp?.job_id ?? (jobFilter !== 'ALL' ? jobFilter : null);

  // Machine utilization over active horizon
  const machineUtil = useMemo(() => {
    const busy = new Map<string, number>();
    machines.forEach((m) => busy.set(m.machine_id, 0));
    result.scheduled_ops.forEach((op) => {
      busy.set(op.machine_id, (busy.get(op.machine_id) ?? 0) + op.duration_min);
    });
    const activeDays = Math.max(1, Math.ceil(result.makespan_min / DAY_MINUTES));
    const denom = activeDays * REGULAR_SHIFT_DURATION;
    const pct = new Map<string, number>();
    machines.forEach((m) => {
      pct.set(m.machine_id, Math.min(100, Math.round(((busy.get(m.machine_id) ?? 0) / denom) * 100)));
    });
    return pct;
  }, [machines, result]);

  // Precedence connector paths for selected job
  const precedenceEdges = useMemo(() => {
    if (!showPrecedence || !selectedJobId) return [];
    const job = jobMap.get(selectedJobId);
    if (!job) return [];
    const opSched = new Map<string, ScheduledOp>();
    result.scheduled_ops
      .filter((s) => s.job_id === selectedJobId)
      .forEach((s) => opSched.set(s.op_id, s));

    const edges: Array<{
      id: string;
      x1: number;
      y1: number;
      x2: number;
      y2: number;
    }> = [];

    for (const op of job.operations) {
      const target = opSched.get(op.op_id);
      if (!target) continue;
      for (const predId of op.predecessor_op_ids) {
        const source = opSched.get(predId);
        if (!source) continue;
        const srcRow = machineIndexMap.get(source.machine_id);
        const dstRow = machineIndexMap.get(target.machine_id);
        if (srcRow === undefined || dstRow === undefined) continue;

        const x1 = toDisplayMin(source.end_min) * pxPerMin;
        const y1 = srcRow * ROW_HEIGHT + ROW_HEIGHT / 2;
        const x2 = toDisplayMin(target.start_min) * pxPerMin;
        const y2 = dstRow * ROW_HEIGHT + ROW_HEIGHT / 2;

        if (x1 <= chartPixelWidth && x2 >= 0) {
          edges.push({ id: `${predId}->${op.op_id}`, x1, y1, x2, y2 });
        }
      }
    }
    return edges;
  }, [showPrecedence, selectedJobId, jobMap, result.scheduled_ops, machineIndexMap, pxPerMin, chartPixelWidth]);

  const selectedJob = selectedOp ? jobMap.get(selectedOp.job_id) : undefined;
  const selectedOperationDef = selectedJob?.operations.find((o) => o.op_id === selectedOp?.op_id);
  const selectedJobCompletion = useMemo(() => {
    if (!selectedOp) return 0;
    return result.scheduled_ops
      .filter((s) => s.job_id === selectedOp.job_id)
      .reduce((m, s) => Math.max(m, s.end_min), 0);
  }, [selectedOp, result.scheduled_ops]);

  const activeDueX = useMemo(() => {
    if (!selectedJobId) return null;
    const job = jobMap.get(selectedJobId);
    if (!job) return null;
    const x = toDisplayMin(job.due_min) * pxPerMin;
    if (x < 0 || x > chartPixelWidth) return null;
    return { x, label: formatHorizonMinute(job.due_min), jobId: job.job_id };
  }, [selectedJobId, jobMap, pxPerMin, chartPixelWidth]);

  return (
    <section
      aria-label="Production Schedule Gantt Board"
      className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
    >
      {/* Toolbar */}
      <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
            Machine Timeline & Operation Routing
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Click any operation block to trace routing precedence, due-date slack, and rule provenance.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Job filter */}
          <select
            aria-label="Filter by Job"
            value={jobFilter}
            onChange={(e) => {
              setJobFilter(e.target.value);
              if (e.target.value !== 'ALL') {
                const firstOp = result.scheduled_ops.find((s) => s.job_id === e.target.value);
                if (firstOp) setSelectedOp(firstOp);
              }
            }}
            className="h-8 px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-medium text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-600"
          >
            <option value="ALL">All Jobs ({jobs.length})</option>
            {jobs.map((j) => (
              <option key={j.job_id} value={j.job_id}>
                {j.job_id} · {j.part_name}
              </option>
            ))}
          </select>

          {/* Precedence toggle */}
          <button
            type="button"
            onClick={() => setShowPrecedence((v) => !v)}
            className={`h-8 inline-flex items-center gap-1.5 px-3 rounded-lg border text-xs font-medium transition-colors whitespace-nowrap ${
              showPrecedence
                ? 'border-blue-700 bg-blue-50 text-blue-800 dark:border-blue-500 dark:bg-blue-950/50 dark:text-blue-300'
                : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800'
            }`}
          >
            <GitBranch className="w-3.5 h-3.5" />
            <span>Precedence Links</span>
          </button>

          {/* Overlay Baseline EDD toggle */}
          {baselineResult && (
            <button
              type="button"
              onClick={() => setShowBaselineOverlay((v) => !v)}
              className={`h-8 inline-flex items-center gap-1.5 px-3 rounded-lg border text-xs font-medium transition-colors whitespace-nowrap ${
                showBaselineOverlay
                  ? 'border-amber-600 bg-amber-50 text-amber-900 dark:border-amber-500 dark:bg-amber-950/40 dark:text-amber-200'
                  : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>Overlay Baseline (EDD)</span>
            </button>
          )}

          {/* Horizon Zoom segmented control */}
          <div className="inline-flex items-center p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
            {([2, 3, 5] as const).map((days) => (
              <button
                key={days}
                type="button"
                onClick={() => setVisibleDays(days)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                  visibleDays === days
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                {days}D
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Main split: Scrollable Gantt + Optional Inspector Drawer */}
      <div className="flex flex-col xl:flex-row">
        <div className="flex-1 overflow-x-auto">
          <div style={{ minWidth: LEFT_COL_WIDTH + chartPixelWidth }}>
            {/* Timeline Day & Hour Header */}
            <div className="flex border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/60">
              <div
                style={{ width: LEFT_COL_WIDTH }}
                className="shrink-0 sticky left-0 z-20 bg-slate-50 dark:bg-slate-950 border-r border-slate-200 dark:border-slate-800 px-4 py-2.5 flex items-center justify-between"
              >
                <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">
                  Work Center
                </span>
                <span className="text-xs font-mono text-slate-400">Util</span>
              </div>

              <div className="relative flex" style={{ width: chartPixelWidth }}>
                {Array.from({ length: visibleDays }).map((_, dayIdx) => {
                  const dayWidth = DISPLAY_DAY_SPAN * pxPerMin;
                  const regWidth = REGULAR_SHIFT_DURATION * pxPerMin;
                  return (
                    <div
                      key={dayIdx}
                      style={{ width: dayWidth }}
                      className="border-r border-slate-200 dark:border-slate-800 shrink-0"
                    >
                      <div className="px-3 py-1.5 border-b border-slate-200/70 dark:border-slate-800/70 flex items-center justify-between text-xs">
                        <span className="font-semibold text-slate-800 dark:text-slate-200">
                          {DAY_NAMES[dayIdx]}
                        </span>
                        <span className="font-mono text-[11px] text-slate-400">
                          08:00–17:00{allowOvertime ? ' (+2h OT)' : ''}
                        </span>
                      </div>
                      <div className="relative h-5 flex text-[10px] font-mono text-slate-400">
                        <span style={{ left: 4 }} className="absolute top-0.5">
                          08:00
                        </span>
                        <span
                          style={{ left: 180 * pxPerMin }}
                          className="absolute top-0.5 -translate-x-1/2"
                        >
                          11:00
                        </span>
                        <span
                          style={{ left: 360 * pxPerMin }}
                          className="absolute top-0.5 -translate-x-1/2"
                        >
                          14:00
                        </span>
                        <span
                          style={{ left: regWidth }}
                          className="absolute top-0.5 -translate-x-1/2 text-slate-500 dark:text-slate-400"
                        >
                          17:00
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Machine Rows + Overlay SVG */}
            <div className="relative">
              {machines.map((machine) => {
                const ops = result.scheduled_ops.filter(
                  (s) => s.machine_id === machine.machine_id
                );
                const baseOps =
                  showBaselineOverlay && baselineResult
                    ? baselineResult.scheduled_ops.filter(
                        (s) => s.machine_id === machine.machine_id
                      )
                    : [];
                const machineDisruptions = disruptions.filter(
                  (d) => d.machine_id === machine.machine_id && d.kind !== 'rush_order'
                );
                const util = machineUtil.get(machine.machine_id) ?? 0;

                return (
                  <div
                    key={machine.machine_id}
                    style={{ height: ROW_HEIGHT }}
                    className="flex border-b border-slate-100 dark:border-slate-800/80 last:border-b-0"
                  >
                    {/* Sticky Machine Label */}
                    <div
                      style={{ width: LEFT_COL_WIDTH }}
                      className="shrink-0 sticky left-0 z-10 bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800 px-4 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                          {machine.name}
                        </div>
                        <div className="text-[11px] font-mono text-slate-500 dark:text-slate-400 truncate">
                          {machine.machine_id} · {machine.machine_type}
                        </div>
                      </div>
                      <span className="font-mono text-xs tabular-nums font-medium text-slate-600 dark:text-slate-300 shrink-0">
                        {util}%
                      </span>
                    </div>

                    {/* Timeline Lane */}
                    <div
                      style={{ width: chartPixelWidth }}
                      className="relative h-full bg-white dark:bg-slate-900"
                    >
                      {/* Day gridlines & overtime window background */}
                      {Array.from({ length: visibleDays }).map((_, dayIdx) => {
                        const dayLeft = dayIdx * DISPLAY_DAY_SPAN * pxPerMin;
                        const regEndLeft =
                          (dayIdx * DISPLAY_DAY_SPAN + REGULAR_SHIFT_DURATION) * pxPerMin;
                        const otWidth =
                          (DISPLAY_DAY_SPAN - REGULAR_SHIFT_DURATION) * pxPerMin;
                        return (
                          <React.Fragment key={dayIdx}>
                            <div
                              style={{ left: dayLeft }}
                              className="absolute top-0 bottom-0 w-px bg-slate-200 dark:bg-slate-800"
                            />
                            <div
                              style={{ left: regEndLeft, width: otWidth }}
                              className={`absolute top-0 bottom-0 border-l border-dashed border-slate-200 dark:border-slate-800 ${
                                allowOvertime
                                  ? 'bg-amber-50/40 dark:bg-amber-950/15'
                                  : 'gantt-hatch-offshift'
                              }`}
                              title={
                                allowOvertime
                                  ? 'Approved Overtime Window (17:00–19:00)'
                                  : 'Off-shift (17:00–19:00)'
                              }
                            />
                          </React.Fragment>
                        );
                      })}

                      {/* Baseline Ghost Outlines */}
                      {baseOps.map((bOp) => {
                        const startX = toDisplayMin(bOp.start_min) * pxPerMin;
                        const endX = toDisplayMin(bOp.end_min) * pxPerMin;
                        if (startX > chartPixelWidth) return null;
                        const width = Math.max(12, Math.min(chartPixelWidth - startX, endX - startX));
                        return (
                          <div
                            key={`ghost-${bOp.op_id}`}
                            style={{ left: startX, width }}
                            className="absolute bottom-1.5 h-3.5 rounded-xs border border-dashed border-amber-500/80 bg-amber-100/40 dark:bg-amber-900/25 pointer-events-none"
                            title={`Baseline EDD: ${bOp.job_id} ${bOp.op_name} (${formatHorizonMinute(bOp.start_min)}–${formatHorizonMinute(bOp.end_min)})`}
                          />
                        );
                      })}

                      {/* Maintenance / Outage Intervals */}
                      {machineDisruptions.map((dis) => {
                        const startX = toDisplayMin(dis.start_min) * pxPerMin;
                        const endX = toDisplayMin(dis.end_min) * pxPerMin;
                        if (startX > chartPixelWidth || endX < 0) return null;
                        const width = Math.max(18, Math.min(chartPixelWidth - startX, endX - startX));
                        return (
                          <div
                            key={dis.disruption_id}
                            style={{ left: Math.max(0, startX), width }}
                            className="absolute top-2 bottom-2 rounded-md border border-red-300 dark:border-red-800 gantt-hatch-outage px-2 flex items-center gap-1.5 overflow-hidden"
                            title={`${dis.reason} (${formatHorizonMinute(dis.start_min)} – ${formatHorizonMinute(dis.end_min)})`}
                          >
                            <AlertTriangle className="w-3.5 h-3.5 text-red-700 dark:text-red-400 shrink-0" />
                            <span className="text-[11px] font-medium text-red-900 dark:text-red-200 truncate">
                              Outage {dis.ticket_ref ?? ''}
                            </span>
                          </div>
                        );
                      })}

                      {/* Scheduled Operations */}
                      {ops.map((op) => {
                        const startX = toDisplayMin(op.start_min) * pxPerMin;
                        const endX = toDisplayMin(op.end_min) * pxPerMin;
                        if (startX > chartPixelWidth || endX < 0) return null;

                        const width = Math.max(24, Math.min(chartPixelWidth - startX, endX - startX));
                        const palette = getJobColor(op.job_id);
                        const isSelected = selectedOp?.op_id === op.op_id;
                        const isJobHighlighted =
                          selectedJobId === op.job_id || hoveredOpId === op.op_id;
                        const isDimmed =
                          (jobFilter !== 'ALL' && jobFilter !== op.job_id) ||
                          (selectedJobId !== null && selectedJobId !== op.job_id);
                        const isLate = op.tardiness_min > 0;

                        return (
                          <button
                            key={op.op_id}
                            type="button"
                            onClick={() => setSelectedOp(op)}
                            onMouseEnter={() => setHoveredOpId(op.op_id)}
                            onMouseLeave={() => setHoveredOpId(null)}
                            style={{ left: Math.max(0, startX), width }}
                            className={`absolute top-2.5 ${
                              showBaselineOverlay ? 'bottom-6' : 'bottom-2.5'
                            } rounded-md border text-left px-2 py-1 flex flex-col justify-center transition-all duration-150 overflow-hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                              isLate
                                ? 'bg-red-50 dark:bg-red-950/70 border-red-400 dark:border-red-600 text-red-950 dark:text-red-100'
                                : `${palette.bg} ${palette.border} ${palette.text}`
                            } ${
                              isSelected
                                ? 'ring-2 ring-blue-700 dark:ring-blue-400 z-10'
                                : isJobHighlighted
                                  ? 'ring-1 ring-slate-900/40 dark:ring-white/40 z-10'
                                  : ''
                            } ${isDimmed ? 'opacity-30' : 'opacity-100'}`}
                            title={`${op.job_id} · ${op.op_name} (${formatHorizonMinute(op.start_min)} – ${formatHorizonMinute(op.end_min)}, ${formatDuration(op.duration_min)})`}
                          >
                            <div className="flex items-center justify-between gap-1 leading-tight">
                              <span className="font-mono text-[11px] font-semibold truncate">
                                {op.job_id}
                              </span>
                              {isLate && (
                                <span className="font-mono text-[10px] font-semibold text-red-700 dark:text-red-300 shrink-0">
                                  +{formatDuration(op.tardiness_min)}
                                </span>
                              )}
                            </div>
                            <div
                              className={`text-[11px] truncate leading-tight ${
                                isLate ? 'text-red-800 dark:text-red-200' : palette.sub
                              }`}
                            >
                              {op.op_name}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}

              {/* SVG Overlay for Precedence Connectors & Selected Job Due-Date Marker */}
              {(precedenceEdges.length > 0 || activeDueX) && (
                <svg
                  style={{ left: LEFT_COL_WIDTH, width: chartPixelWidth, height: machines.length * ROW_HEIGHT }}
                  className="absolute top-0 pointer-events-none z-10"
                >
                  <defs>
                    <marker
                      id="gantt-arrow"
                      viewBox="0 0 10 10"
                      refX="7"
                      refY="5"
                      markerWidth="5"
                      markerHeight="5"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 8 5 L 0 9 z" fill="#1D4ED8" />
                    </marker>
                  </defs>

                  {activeDueX && (
                    <g>
                      <line
                        x1={activeDueX.x}
                        y1={0}
                        x2={activeDueX.x}
                        y2={machines.length * ROW_HEIGHT}
                        stroke="#B45309"
                        strokeWidth="1.5"
                        strokeDasharray="4 4"
                      />
                      <text
                        x={Math.min(chartPixelWidth - 90, activeDueX.x + 6)}
                        y={14}
                        fill="#B45309"
                        fontSize="10"
                        fontFamily="JetBrains Mono, monospace"
                        fontWeight="600"
                      >
                        Due {activeDueX.label}
                      </text>
                    </g>
                  )}

                  {precedenceEdges.map((e) => {
                    const midX = (e.x1 + e.x2) / 2;
                    const path = `M ${e.x1} ${e.y1} C ${midX} ${e.y1}, ${midX} ${e.y2}, ${e.x2} ${e.y2}`;
                    return (
                      <path
                        key={e.id}
                        d={path}
                        fill="none"
                        stroke="#1D4ED8"
                        strokeWidth="1.75"
                        strokeOpacity="0.8"
                        markerEnd="url(#gantt-arrow)"
                      />
                    );
                  })}
                </svg>
              )}
            </div>
          </div>
        </div>

        {/* Operation & Provenance Inspector Panel */}
        {selectedOp && selectedJob && (
          <aside
            aria-label="Selected Operation Details"
            className="xl:w-80 shrink-0 border-t xl:border-t-0 xl:border-l border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-950/40 p-5 space-y-5"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="font-mono text-xs text-blue-700 dark:text-blue-400 font-semibold">
                  {selectedOp.op_id}
                </div>
                <h3 className="font-display text-base font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                  {selectedOp.op_name}
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  {selectedJob.part_name} · {selectedJob.customer}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedOp(null)}
                className="p-1 rounded-md text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                aria-label="Close operation inspector"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Timing ledger */}
            <div className="border-t border-slate-200 dark:border-slate-800 pt-4 space-y-2.5 text-xs">
              <div className="flex justify-between">
                <span className="text-slate-500 dark:text-slate-400">Assigned Machine</span>
                <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                  {selectedOp.machine_id}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500 dark:text-slate-400">Start S[o]</span>
                <span className="font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {formatHorizonMinute(selectedOp.start_min)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500 dark:text-slate-400">Finish E[o]</span>
                <span className="font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {formatHorizonMinute(selectedOp.end_min)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500 dark:text-slate-400">Processing p[o,m]</span>
                <span className="font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {formatDuration(selectedOp.duration_min)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500 dark:text-slate-400">Job Due Date</span>
                <span className="font-mono tabular-nums text-slate-900 dark:text-slate-100">
                  {formatHorizonMinute(selectedJob.due_min)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500 dark:text-slate-400">Job Completion C[j]</span>
                <span
                  className={`font-mono tabular-nums font-semibold ${
                    selectedJobCompletion > selectedJob.due_min
                      ? 'text-red-700 dark:text-red-400'
                      : 'text-emerald-700 dark:text-emerald-400'
                  }`}
                >
                  {formatHorizonMinute(selectedJobCompletion)}
                </span>
              </div>
            </div>

            {/* Eligible machine choices */}
            {selectedOperationDef && (
              <div className="border-t border-slate-200 dark:border-slate-800 pt-4">
                <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                  Eligible Machine Alternatives
                </div>
                <div className="space-y-1.5">
                  {selectedOperationDef.eligible_machines.map((mId) => {
                    const dur = selectedOperationDef.processing_times[mId];
                    const chosen = mId === selectedOp.machine_id;
                    return (
                      <div
                        key={mId}
                        className={`flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs ${
                          chosen
                            ? 'bg-blue-50 dark:bg-blue-950/50 text-blue-900 dark:text-blue-200 font-semibold'
                            : 'text-slate-600 dark:text-slate-400'
                        }`}
                      >
                        <span className="font-mono">{mId}</span>
                        <span className="font-mono tabular-nums">
                          {formatDuration(dur)} {chosen ? '· Assigned' : ''}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Rule & evidence provenance */}
            <div className="border-t border-slate-200 dark:border-slate-800 pt-4">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                <Info className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
                <span>Rule & Snapshot Provenance</span>
              </div>
              <div className="space-y-2">
                {rules
                  .filter((r) => selectedOp.rule_provenance_ids.includes(r.rule_id))
                  .map((r) => (
                    <div
                      key={r.rule_id}
                      className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed"
                    >
                      <span className="font-mono font-semibold text-slate-800 dark:text-slate-200">
                        {r.rule_id} v{r.version}
                      </span>{' '}
                      · {r.title}
                    </div>
                  ))}
                <div className="text-[11px] font-mono text-slate-400 truncate">
                  Snapshot: {result.snapshot_id.slice(0, 16)}…
                </div>
              </div>
            </div>
          </aside>
        )}
      </div>

      {/* Compact Legend Footer */}
      <div className="px-5 py-2.5 border-t border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500 dark:text-slate-400">
        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-slate-400" />
            Standard Shift: 08:00–17:00
          </span>
          <span className="inline-flex items-center gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5 text-red-600 dark:text-red-400" />
            Hatched Red: Maintenance / Outage Window
          </span>
          {showBaselineOverlay && (
            <span className="inline-flex items-center gap-1.5 text-amber-800 dark:text-amber-300">
              <Eye className="w-3.5 h-3.5" />
              Dashed Amber Bar: Baseline EDD Position
            </span>
          )}
        </div>
        <div className="font-mono text-[11px] tabular-nums">
          {result.scheduled_ops.length} operations · {result.solver_engine} ·{' '}
          {result.solve_time_ms}ms
        </div>
      </div>
    </section>
  );
};
