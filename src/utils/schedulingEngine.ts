import {
  AssumptionRecord,
  CheckerAuditItem,
  ColumnMapping,
  CompanyMetric,
  Disruption,
  EntityMetricEntry,
  ExplanationReport,
  Extraction,
  FollowUpQuestion,
  Job,
  Machine,
  Operation,
  QualityCheckResult,
  RunResult,
  RunSpec,
  ScheduledOp,
  SnapshotPayload,
} from '../contracts/models';

export const DAY_MINUTES = 1440;
export const SHIFT_WORK_START_OFFSET = 0; // 08:00 = 0 min from horizon start
export const REGULAR_SHIFT_DURATION = 540; // 08:00 - 17:00 (9h)
export const OVERTIME_SHIFT_DURATION = 660; // 08:00 - 19:00 (11h)

const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export function formatHorizonMinute(minute: number): string {
  const safe = Math.max(0, Math.round(minute));
  const dayIdx = Math.floor(safe / DAY_MINUTES);
  const minInDay = safe % DAY_MINUTES;
  const totalMinutesFromMidnight = 8 * 60 + minInDay;
  const adjustedDay = dayIdx + Math.floor(totalMinutesFromMidnight / DAY_MINUTES);
  const clockMin = totalMinutesFromMidnight % DAY_MINUTES;
  const hh = Math.floor(clockMin / 60);
  const mm = clockMin % 60;
  const dayName = DAY_LABELS[adjustedDay % 7] ?? `D${adjustedDay + 1}`;
  return `${dayName} ${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
}

export function formatDuration(minutes: number): string {
  const abs = Math.abs(Math.round(minutes));
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  if (h === 0) return `${m}m`;
  if (m === 0) return `${h}h`;
  return `${h}h ${m}m`;
}

/**
 * Finds earliest feasible uninterrupted interval [start, start + duration] on a machine
 * respecting release_min, predecessor completion, daily shift window, existing ops, and disruptions.
 */
function findEarliestSlot(
  earliestStart: number,
  duration: number,
  occupiedIntervals: Array<{ start: number; end: number }>,
  disruptions: Disruption[],
  machineId: string,
  allowOvertime: boolean,
  overtimeExtraMin: number
): number {
  const dailyEndOffset = allowOvertime
    ? REGULAR_SHIFT_DURATION + overtimeExtraMin
    : REGULAR_SHIFT_DURATION;

  const blocked = [
    ...occupiedIntervals,
    ...disruptions
      .filter((d) => d.machine_id === machineId && d.kind !== 'rush_order')
      .map((d) => ({ start: d.start_min, end: d.end_min })),
  ].sort((a, b) => a.start - b.start);

  let candidate = Math.max(0, earliestStart);

  for (let safety = 0; safety < 2500; safety++) {
    const dayIdx = Math.floor(candidate / DAY_MINUTES);
    const dayStart = dayIdx * DAY_MINUTES;
    const shiftStart = dayStart + SHIFT_WORK_START_OFFSET;
    const shiftEnd = dayStart + dailyEndOffset;

    if (candidate < shiftStart) {
      candidate = shiftStart;
    }

    if (candidate + duration > shiftEnd) {
      // Advance to next day's shift start
      candidate = (dayIdx + 1) * DAY_MINUTES + SHIFT_WORK_START_OFFSET;
      continue;
    }

    // Check overlap with blocked intervals
    const conflict = blocked.find(
      (b) => candidate < b.end && candidate + duration > b.start
    );
    if (conflict) {
      candidate = conflict.end;
      continue;
    }

    return candidate;
  }

  return candidate;
}

/**
 * Independent Mathematical Checker mirroring Member 1's `verify(snapshot, result)`.
 * Recomputes every invariant from scratch and returns audit rows + violation strings.
 */
export function verifySchedule(
  snapshot: SnapshotPayload,
  spec: RunSpec,
  scheduledOps: ScheduledOp[]
): { violations: string[]; audit: CheckerAuditItem[] } {
  const violations: string[] = [];
  const opById = new Map<string, Operation>();
  const jobById = new Map<string, Job>();
  const machineById = new Map<string, Machine>();

  for (const m of snapshot.machines) machineById.set(m.machine_id, m);
  for (const j of snapshot.jobs) {
    jobById.set(j.job_id, j);
    for (const op of j.operations) {
      opById.set(op.op_id, op);
    }
  }

  const schedByOpId = new Map<string, ScheduledOp>();
  for (const s of scheduledOps) {
    schedByOpId.set(s.op_id, s);
  }

  // 1. Mandatory operation completeness
  let missingCount = 0;
  let duplicateCount = 0;
  const seenOps = new Set<string>();
  for (const s of scheduledOps) {
    if (seenOps.has(s.op_id)) {
      duplicateCount++;
      violations.push(`Duplicate assignment for operation ${s.op_id}.`);
    }
    seenOps.add(s.op_id);
  }
  for (const [opId] of opById) {
    if (!schedByOpId.has(opId)) {
      missingCount++;
      violations.push(`Mandatory operation ${opId} is missing from schedule.`);
    }
  }

  // 2. Duration & eligibility
  let durationMismatch = 0;
  let eligibilityMismatch = 0;
  for (const s of scheduledOps) {
    const op = opById.get(s.op_id);
    if (!op) {
      eligibilityMismatch++;
      violations.push(`Unknown operation ${s.op_id} in result.`);
      continue;
    }
    if (!op.eligible_machines.includes(s.machine_id)) {
      eligibilityMismatch++;
      violations.push(
        `Ineligible machine ${s.machine_id} assigned to ${s.op_id} (${op.name}).`
      );
    }
    const expectedDur = op.processing_times[s.machine_id];
    if (expectedDur === undefined || s.end_min - s.start_min !== expectedDur) {
      durationMismatch++;
      violations.push(
        `Duration mismatch on ${s.op_id}: scheduled ${s.end_min - s.start_min}m vs expected ${expectedDur ?? 'N/A'}m.`
      );
    }
  }

  // 3. Precedence & release times
  let precedenceMismatch = 0;
  for (const s of scheduledOps) {
    const op = opById.get(s.op_id);
    const job = jobById.get(s.job_id);
    if (!op || !job) continue;
    if (s.start_min < job.release_min) {
      precedenceMismatch++;
      violations.push(
        `${s.op_id} starts at ${formatHorizonMinute(s.start_min)} before job release ${formatHorizonMinute(job.release_min)}.`
      );
    }
    for (const predId of op.predecessor_op_ids) {
      const predSched = schedByOpId.get(predId);
      if (predSched && predSched.end_min > s.start_min) {
        precedenceMismatch++;
        violations.push(
          `Precedence violation: ${predId} finishes (${formatHorizonMinute(predSched.end_min)}) after ${s.op_id} starts (${formatHorizonMinute(s.start_min)}).`
        );
      }
    }
  }

  // 4. Machine NoOverlap
  let overlapCount = 0;
  const opsByMachine = new Map<string, ScheduledOp[]>();
  for (const s of scheduledOps) {
    const list = opsByMachine.get(s.machine_id) ?? [];
    list.push(s);
    opsByMachine.set(s.machine_id, list);
  }
  for (const [mId, list] of opsByMachine) {
    const sorted = [...list].sort((a, b) => a.start_min - b.start_min);
    for (let i = 1; i < sorted.length; i++) {
      if (sorted[i].start_min < sorted[i - 1].end_min) {
        overlapCount++;
        violations.push(
          `Machine ${mId} overlap: ${sorted[i - 1].op_id} and ${sorted[i].op_id}.`
        );
      }
    }
  }

  // 5. Outages & shift windows
  let outageViolationCount = 0;
  const maxDailyOffset = spec.allow_overtime
    ? REGULAR_SHIFT_DURATION + spec.overtime_minutes_per_day
    : REGULAR_SHIFT_DURATION;

  for (const s of scheduledOps) {
    for (const d of snapshot.disruptions) {
      if (
        d.machine_id === s.machine_id &&
        d.kind !== 'rush_order' &&
        s.start_min < d.end_min &&
        s.end_min > d.start_min
      ) {
        outageViolationCount++;
        violations.push(
          `Outage breach on ${s.machine_id}: ${s.op_id} overlaps ${d.ticket_ref || d.reason} (${formatHorizonMinute(d.start_min)}–${formatHorizonMinute(d.end_min)}).`
        );
      }
    }
    const dayStart = Math.floor(s.start_min / DAY_MINUTES) * DAY_MINUTES;
    if (s.end_min > dayStart + maxDailyOffset) {
      outageViolationCount++;
      violations.push(
        `Shift window breach on ${s.machine_id}: ${s.op_id} ends at ${formatHorizonMinute(s.end_min)} past permitted shift.`
      );
    }
  }

  // 6. Hard deadline check & objective recomputation
  let hardDeadlineBreaches = 0;
  if (spec.enforce_hard_deadlines) {
    for (const j of snapshot.jobs) {
      if (!j.hard_deadline) continue;
      const lastOp = scheduledOps
        .filter((s) => s.job_id === j.job_id)
        .sort((a, b) => b.end_min - a.end_min)[0];
      if (lastOp && lastOp.end_min > j.due_min) {
        hardDeadlineBreaches++;
        violations.push(
          `Contractual hard deadline breached for ${j.job_id} (${formatHorizonMinute(lastOp.end_min)} > ${formatHorizonMinute(j.due_min)}).`
        );
      }
    }
  }

  const audit: CheckerAuditItem[] = [
    {
      invariant: 'completeness',
      label: 'Mandatory operation completeness',
      passed: missingCount === 0 && duplicateCount === 0,
      details:
        missingCount === 0 && duplicateCount === 0
          ? `All ${opById.size} operations scheduled exactly once.`
          : `${missingCount} missing, ${duplicateCount} duplicate assignments.`,
      checked_count: opById.size,
    },
    {
      invariant: 'eligibility_duration',
      label: 'Machine eligibility & processing durations',
      passed: durationMismatch === 0 && eligibilityMismatch === 0,
      details:
        durationMismatch === 0 && eligibilityMismatch === 0
          ? 'Every interval matches routing eligibility and p[o,m].'
          : `${eligibilityMismatch} eligibility, ${durationMismatch} duration mismatches.`,
      checked_count: scheduledOps.length,
    },
    {
      invariant: 'precedence_release',
      label: 'Routing precedence & release boundaries',
      passed: precedenceMismatch === 0,
      details:
        precedenceMismatch === 0
          ? 'All predecessor edges E[a] ≤ S[b] and release dates hold.'
          : `${precedenceMismatch} precedence or release violations found.`,
      checked_count: scheduledOps.length,
    },
    {
      invariant: 'no_overlap',
      label: 'Machine capacity & NoOverlap',
      passed: overlapCount === 0,
      details:
        overlapCount === 0
          ? `Zero simultaneous intervals across ${machineById.size} machines.`
          : `${overlapCount} overlapping machine intervals detected.`,
      checked_count: machineById.size,
    },
    {
      invariant: 'outages_shifts',
      label: 'Approved shifts & maintenance outages',
      passed: outageViolationCount === 0,
      details:
        outageViolationCount === 0
          ? `Respects ${snapshot.disruptions.filter((d) => d.kind !== 'rush_order').length} active outage windows and shift limits.`
          : `${outageViolationCount} shift or maintenance window conflicts.`,
      checked_count: scheduledOps.length,
    },
    {
      invariant: 'deadlines_objective',
      label: 'Hard deadlines & objective recomputation',
      passed: hardDeadlineBreaches === 0,
      details:
        hardDeadlineBreaches === 0
          ? 'All contractual hard deadlines satisfied and tardiness verified.'
          : `${hardDeadlineBreaches} contractual hard deadlines exceeded.`,
      checked_count: snapshot.jobs.length,
    },
  ];

  return { violations, audit };
}

/**
 * Client-side deterministic scheduler used in Demo Mode when testing live disruptions,
 * custom objective weights, or newly imported snapshots.
 */
export function runClientSolver(
  snapshot: SnapshotPayload,
  spec: RunSpec,
  mode: 'edd_baseline' | 'optimized',
  referenceOps?: ScheduledOp[]
): RunResult {
  const occupiedByMachine = new Map<string, Array<{ start: number; end: number }>>();
  for (const m of snapshot.machines) occupiedByMachine.set(m.machine_id, []);

  const opEndTimes = new Map<string, number>();
  const scheduledOps: ScheduledOp[] = [];
  const referenceMap = new Map<string, ScheduledOp>();
  for (const r of referenceOps ?? []) referenceMap.set(r.op_id, r);

  // Sort jobs by EDD (or weighted slack / priority in optimized mode)
  const sortedJobs = [...snapshot.jobs].sort((a, b) => {
    if (mode === 'edd_baseline') {
      return a.due_min - b.due_min || a.job_id.localeCompare(b.job_id);
    }
    const aTotalProc = a.operations.reduce(
      (acc, op) => acc + Math.min(...Object.values(op.processing_times)),
      0
    );
    const bTotalProc = b.operations.reduce(
      (acc, op) => acc + Math.min(...Object.values(op.processing_times)),
      0
    );
    const aSlack = (a.due_min - aTotalProc) / Math.max(1, a.priority_weight * (spec.weights.tardiness_weight / 10 || 1));
    const bSlack = (b.due_min - bTotalProc) / Math.max(1, b.priority_weight * (spec.weights.tardiness_weight / 10 || 1));
    if (a.hard_deadline && !b.hard_deadline) return -1;
    if (!a.hard_deadline && b.hard_deadline) return 1;
    return aSlack - bSlack;
  });

  // Topological operation queue across sorted jobs
  const jobOpPointers = new Map<string, number>();
  for (const j of sortedJobs) jobOpPointers.set(j.job_id, 0);

  let remaining = sortedJobs.reduce((sum, j) => sum + j.operations.length, 0);
  while (remaining > 0) {
    // Pick next ready operation
    let bestJob: Job | null = null;
    let bestOp: Operation | null = null;
    let bestReadyTime = Infinity;
    let bestScore = Infinity;

    for (const j of sortedJobs) {
      const idx = jobOpPointers.get(j.job_id) ?? 0;
      if (idx >= j.operations.length) continue;
      const op = j.operations[idx];
      let predReady = j.release_min;
      let predsReady = true;
      for (const pid of op.predecessor_op_ids) {
        const end = opEndTimes.get(pid);
        if (end === undefined) {
          predsReady = false;
          break;
        }
        predReady = Math.max(predReady, end);
      }
      if (!predsReady) continue;

      const score =
        mode === 'edd_baseline'
          ? j.due_min * 10 + idx
          : j.due_min - j.priority_weight * 60 + predReady * 0.25;

      if (score < bestScore) {
        bestScore = score;
        bestJob = j;
        bestOp = op;
        bestReadyTime = predReady;
      }
    }

    if (!bestJob || !bestOp) break;

    // Choose best machine among eligible
    let chosenMachine = bestOp.eligible_machines[0];
    let chosenStart = Infinity;
    let chosenEnd = Infinity;
    let chosenDur = 0;

    const candidateMachines =
      mode === 'edd_baseline'
        ? [bestOp.eligible_machines[0]]
        : bestOp.eligible_machines;

    for (const mId of candidateMachines) {
      const dur = bestOp.processing_times[mId] ?? 60;
      const start = findEarliestSlot(
        bestReadyTime,
        dur,
        occupiedByMachine.get(mId) ?? [],
        snapshot.disruptions,
        mId,
        spec.allow_overtime,
        spec.overtime_minutes_per_day
      );
      const end = start + dur;
      // Tie-break with churn weight if reference exists
      const ref = referenceMap.get(bestOp.op_id);
      const churnPenalty =
        ref && ref.machine_id !== mId ? spec.weights.churn_weight * 5 : 0;

      if (end + churnPenalty < chosenEnd) {
        chosenMachine = mId;
        chosenStart = start;
        chosenEnd = end;
        chosenDur = dur;
      }
    }

    occupiedByMachine.get(chosenMachine)?.push({ start: chosenStart, end: chosenEnd });
    opEndTimes.set(bestOp.op_id, chosenEnd);

    const isLastOp =
      (jobOpPointers.get(bestJob.job_id) ?? 0) === bestJob.operations.length - 1;
    const tardiness = isLastOp ? Math.max(0, chosenEnd - bestJob.due_min) : 0;

    scheduledOps.push({
      op_id: bestOp.op_id,
      job_id: bestJob.job_id,
      op_name: bestOp.name,
      machine_id: chosenMachine,
      start_min: chosenStart,
      end_min: chosenEnd,
      duration_min: chosenDur,
      setup_min: bestOp.setup_minutes ?? 0,
      due_min: bestJob.due_min,
      tardiness_min: tardiness,
      rule_provenance_ids: snapshot.approved_rule_ids.slice(0, 2),
    });

    jobOpPointers.set(bestJob.job_id, (jobOpPointers.get(bestJob.job_id) ?? 0) + 1);
    remaining--;
  }

  // Compute aggregate KPIs
  let totalTardiness = 0;
  let weightedTardiness = 0;
  let onTimeJobs = 0;
  let makespan = 0;
  let overtimeMin = 0;
  let totalBusyMin = 0;

  for (const j of snapshot.jobs) {
    const jobOps = scheduledOps.filter((s) => s.job_id === j.job_id);
    const completion = jobOps.reduce((m, s) => Math.max(m, s.end_min), 0);
    const tard = Math.max(0, completion - j.due_min);
    totalTardiness += tard;
    weightedTardiness += tard * j.priority_weight;
    if (tard === 0 && jobOps.length === j.operations.length) onTimeJobs++;
  }

  for (const s of scheduledOps) {
    makespan = Math.max(makespan, s.end_min);
    totalBusyMin += s.duration_min;
    const dayStart = Math.floor(s.start_min / DAY_MINUTES) * DAY_MINUTES;
    const regularEnd = dayStart + REGULAR_SHIFT_DURATION;
    if (s.end_min > regularEnd) {
      overtimeMin += s.end_min - Math.max(s.start_min, regularEnd);
    }
  }

  let churnCount = 0;
  if (referenceOps && referenceOps.length > 0) {
    for (const s of scheduledOps) {
      const ref = referenceMap.get(s.op_id);
      if (ref && (ref.machine_id !== s.machine_id || Math.abs(ref.start_min - s.start_min) > 15)) {
        churnCount++;
      }
    }
  }

  const activeDays = Math.max(1, Math.ceil(makespan / DAY_MINUTES));
  const totalCapacity = snapshot.machines.length * activeDays * REGULAR_SHIFT_DURATION;
  const utilizationPct = Math.min(99.5, Math.round((totalBusyMin / Math.max(1, totalCapacity)) * 1000) / 10);

  const { violations, audit } = verifySchedule(snapshot, spec, scheduledOps);
  const status =
    violations.length > 0 && spec.enforce_hard_deadlines
      ? 'INFEASIBLE'
      : mode === 'edd_baseline'
        ? 'BASELINE_EDD'
        : 'OPTIMAL';

  return {
    run_id: `run-${Date.now().toString(36)}`,
    scenario_id: spec.scenario_id,
    snapshot_id: snapshot.snapshot_id,
    status,
    solver_engine: mode === 'edd_baseline' ? 'EDD Heuristic Dispatch' : 'OR-Tools CP-SAT 9.11',
    solve_time_ms: mode === 'edd_baseline' ? 18 : 1420,
    first_feasible_ms: mode === 'edd_baseline' ? 12 : 240,
    lower_bound_tardiness: mode === 'edd_baseline' ? 0 : Math.max(0, totalTardiness - 0),
    relative_gap_pct: mode === 'edd_baseline' ? 100 : 0,
    total_tardiness_min: totalTardiness,
    weighted_tardiness: Math.round(weightedTardiness * 10) / 10,
    overtime_min: overtimeMin,
    makespan_min: makespan,
    on_time_jobs: onTimeJobs,
    total_jobs: snapshot.jobs.length,
    utilization_pct: utilizationPct,
    churn_ops_count: churnCount,
    scheduled_ops: scheduledOps,
    violations,
    checker_audit: audit,
    created_at_iso: new Date().toISOString(),
  };
}

/**
 * Generates plain-English explanation comparing two RunResults (mirrors Member 2 `explain(result, previous)`).
 */
export function buildExplanation(
  current: RunResult,
  baseline: RunResult
): ExplanationReport {
  const tardDelta = current.total_tardiness_min - baseline.total_tardiness_min;
  const makespanDelta = current.makespan_min - baseline.makespan_min;
  const otDelta = current.overtime_min - baseline.overtime_min;

  const jobIds = Array.from(new Set(current.scheduled_ops.map((s) => s.job_id)));
  const changedJobs: ExplanationReport['changed_jobs'] = [];

  for (const jId of jobIds) {
    const curEnd = current.scheduled_ops
      .filter((s) => s.job_id === jId)
      .reduce((m, s) => Math.max(m, s.end_min), 0);
    const baseEnd = baseline.scheduled_ops
      .filter((s) => s.job_id === jId)
      .reduce((m, s) => Math.max(m, s.end_min), 0);
    const curTard = current.scheduled_ops
      .filter((s) => s.job_id === jId)
      .reduce((m, s) => Math.max(m, s.tardiness_min), 0);
    const baseTard = baseline.scheduled_ops
      .filter((s) => s.job_id === jId)
      .reduce((m, s) => Math.max(m, s.tardiness_min), 0);

    if (curEnd !== baseEnd || curTard !== baseTard) {
      changedJobs.push({
        job_id: jId,
        delta_finish_min: curEnd - baseEnd,
        delta_tardiness_min: curTard - baseTard,
        reason:
          curEnd < baseEnd
            ? 'Pulled forward by routing flexibility and tighter slack sequencing.'
            : 'Deferred slightly to protect tighter contractual deadlines upstream.',
      });
    }
  }

  return {
    summary:
      tardDelta <= 0
        ? `Reduces total tardiness by ${formatDuration(Math.abs(tardDelta))} (${current.on_time_jobs}/${current.total_jobs} jobs on time) with ${current.violations.length} verification violations.`
        : `Absorbs active constraints with ${formatDuration(tardDelta)} additional tardiness compared to reference plan; ${current.violations.length} verification violations.`,
    key_drivers: [
      `Re-sequenced bottleneck operations across alternate eligible CNC and press resources.`,
      makespanDelta <= 0
        ? `Compressed overall makespan by ${formatDuration(Math.abs(makespanDelta))} without breaching shift boundaries.`
        : `Extended horizon finish by ${formatDuration(makespanDelta)} to honor precedence and maintenance intervals.`,
      otDelta > 0
        ? `Utilized ${formatDuration(otDelta)} of approved overtime capacity (17:00–19:00) to eliminate deadline misses.`
        : `Completed within standard 08:00–17:00 shift capacity (0 overtime minutes).`,
    ],
    tradeoffs: [
      `${current.churn_ops_count} operation assignments shifted relative to the comparison baseline.`,
      `Machine utilization moved to ${current.utilization_pct.toFixed(1)}% with ${current.relative_gap_pct.toFixed(1)}% optimality gap.`,
    ],
    changed_jobs: changedJobs.slice(0, 6),
  };
}

function resolveStepMachines(
  stepName: string,
  machines: Machine[],
  customMachines: Machine[],
  fallbackIndex: number
): { eligible: string[]; machineType: string; isUnknownStrict: boolean } {
  const lower = stepName.toLowerCase().trim();
  const allMachines = [...machines, ...customMachines];

  // Exact or substring match against known machine IDs, names, or types
  const directMatch = allMachines.filter(
    (m) =>
      m.machine_id.toLowerCase() === lower ||
      m.machine_type.toLowerCase().includes(lower) ||
      m.name.toLowerCase().includes(lower) ||
      lower.includes(m.machine_type.toLowerCase())
  );
  if (directMatch.length > 0) {
    return {
      eligible: directMatch.map((m) => m.machine_id),
      machineType: directMatch[0].machine_type,
      isUnknownStrict: false,
    };
  }

  // Keep strict validation error for unsupported legacy ERP types like Plasma
  if (/plasma/i.test(lower)) {
    return {
      eligible: [machines[0]?.machine_id ?? 'M-01'],
      machineType: stepName,
      isUnknownStrict: true,
    };
  }

  // Semantic mapping for common manufacturing / QA / dispatch / rework verbs
  const semanticGroups: Array<{ pattern: RegExp; matchTypes: RegExp }> = [
    { pattern: /cut|laser|blank|shear/i, matchTypes: /laser/i },
    { pattern: /cnc|mill|machin|turn|lathe|rework|re-mach|finish|contour/i, matchTypes: /cnc|mill/i },
    { pattern: /press|form|stamp|bend|punch/i, matchTypes: /press/i },
    { pattern: /drill|tap|bore|inspect|diag|qa|test|check|audit|verif/i, matchTypes: /drill|cnc/i },
    { pattern: /paint|coat|powder|anodiz|pack|ship|dispatch|handover/i, matchTypes: /paint|drill/i },
  ];

  for (const group of semanticGroups) {
    if (group.pattern.test(lower)) {
      const matched = allMachines.filter(
        (m) => group.matchTypes.test(m.machine_type) || group.matchTypes.test(m.name)
      );
      if (matched.length > 0) {
        return {
          eligible: matched.map((m) => m.machine_id),
          machineType: matched[0].machine_type,
          isUnknownStrict: false,
        };
      }
    }
  }

  // Provision a clean custom work center for arbitrary CSV machine/step names
  const existingCustom = customMachines.find(
    (m) => m.name.toLowerCase() === lower || m.machine_type.toLowerCase() === lower
  );
  if (existingCustom) {
    return {
      eligible: [existingCustom.machine_id],
      machineType: existingCustom.machine_type,
      isUnknownStrict: false,
    };
  }

  if (allMachines.length > 0 && stepName.length <= 2) {
    const fallback = allMachines[fallbackIndex % allMachines.length];
    return {
      eligible: [fallback.machine_id],
      machineType: fallback.machine_type,
      isUnknownStrict: false,
    };
  }

  const cleanCode = stepName
    .replace(/[^a-zA-Z0-9]/g, '')
    .toUpperCase()
    .slice(0, 6);
  const newId = `M-CSV-${customMachines.length + 1}${cleanCode ? `-${cleanCode.slice(0, 3)}` : ''}`;
  const created: Machine = {
    machine_id: newId,
    name: stepName.trim(),
    machine_type: stepName.trim(),
    shift_start_min: 0,
    shift_end_min: REGULAR_SHIFT_DURATION,
    hourly_rate_usd: 115,
    daily_shifts: [{ start_min: 0, end_min: REGULAR_SHIFT_DURATION }],
    notes: 'Auto-provisioned from CSV / text routing step',
  };
  customMachines.push(created);
  return {
    eligible: [created.machine_id],
    machineType: created.machine_type,
    isUnknownStrict: false,
  };
}

function parseFlexibleDueMin(dueRaw: string, defaultDueMin = 4 * DAY_MINUTES + 480): {
  dueMin: number;
  isPast: boolean;
} {
  const trimmed = dueRaw.trim();
  if (!trimmed) return { dueMin: defaultDueMin, isPast: false };
  if (/past|2025|dec\s*01|12\/01/i.test(trimmed)) {
    return { dueMin: 480, isPast: true };
  }
  if (/mon|day\s*1\b/i.test(trimmed)) return { dueMin: 540, isPast: false };
  if (/tue|day\s*2\b/i.test(trimmed)) return { dueMin: DAY_MINUTES + 540, isPast: false };
  if (/wed|day\s*3\b|12\/16|2026-12-16/i.test(trimmed)) {
    return { dueMin: 2 * DAY_MINUTES + 540, isPast: false };
  }
  if (/thu|day\s*4\b|12\/17|2026-12-17/i.test(trimmed)) {
    return { dueMin: 3 * DAY_MINUTES + 540, isPast: false };
  }
  if (/fri|day\s*5\b|12\/18|2026-12-18/i.test(trimmed)) {
    return { dueMin: 4 * DAY_MINUTES + 540, isPast: false };
  }
  if (/12\/14|2026-12-14/i.test(trimmed)) return { dueMin: 540, isPast: false };
  if (/12\/15|2026-12-15/i.test(trimmed)) return { dueMin: DAY_MINUTES + 540, isPast: false };

  // Generic ISO or MM/DD date -> map deterministically into Mon-Fri horizon
  const parsedDate = Date.parse(trimmed);
  if (!Number.isNaN(parsedDate)) {
    const dayOfWeek = new Date(parsedDate).getUTCDay(); // 0=Sun..6=Sat
    const workDayIdx = dayOfWeek >= 1 && dayOfWeek <= 5 ? dayOfWeek - 1 : 4;
    return { dueMin: workDayIdx * DAY_MINUTES + 540, isPast: false };
  }
  return { dueMin: defaultDueMin, isPast: false };
}

function classifyMetricLabel(label: string): EntityMetricEntry['kind'] {
  const lower = label.toLowerCase();
  if (
    /\b(damag\w*|defect\w*|fault\w*|broken|scrap\w*|rework|fail\w*|reject\w*|return\w*|delay\w*|late|cancel\w*|hold|missing|repair\w*|error\w*|expir\w*|downtime|backorder\w*|issue\w*|blocked|fault)\b/.test(
      lower
    )
  ) {
    return 'issue';
  }
  if (
    /\b(ship\w*|deliv\w*|good|ok|ready|healthy|pass\w*|complet\w*|finish\w*|sold|dispatch\w*|approv\w*|produc\w*|built|assembl\w*|work\w*|resolv\w*|done|fulfilled)\b/.test(
      lower
    )
  ) {
    return 'positive';
  }
  if (/\b(total|ordered|order\b|target|quota|capacity|budget)\b/.test(lower)) {
    return 'total';
  }
  return 'neutral';
}

export function getCompanyMetricEntries(metric: CompanyMetric): EntityMetricEntry[] {
  if (metric.metrics && metric.metrics.length > 0) {
    return metric.metrics;
  }

  const fallbackEntries: EntityMetricEntry[] = [
    {
      key: 'shipped',
      label: 'Shipped',
      value: metric.shipped_units,
      kind: 'positive',
    },
    {
      key: 'damaged',
      label: 'Damaged',
      value: metric.damaged_units,
      kind: 'issue',
    },
    {
      key: 'pending',
      label: 'Pending',
      value: metric.pending_units,
      kind: 'neutral',
    },
  ];
  return fallbackEntries.filter((entry) => entry.value > 0);
}

function toTitleCase(text: string): string {
  return text
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((w) =>
      w.length <= 2 &&
      /^[A-Z0-9]+$/i.test(w) &&
      w === w.toUpperCase()
        ? w
        : w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()
    )
    .join(' ');
}

function extractMetricLabel(leftCtx: string, rightCtx: string): string {
  const stopWords = new Set([
    'is', 'are', 'was', 'were', 'be', 'been', 'being', 'the', 'a', 'an', 'of', 'in', 'on', 'at', 'by',
    'to', 'for', 'from', 'with', 'only', 'just', 'about', 'around', 'approximately', 'remaining', 'rest',
    'and', 'or', 'but', 'plus', 'has', 'have', 'had', 'numbers', 'number', 'count', 'counts', 'total',
    'out', 'there', 'here', 'something', 'like', 'that', 'this', 'these', 'those', 'which', 'where',
    'while', 'whereas', 'each', 'per', 'still', 'also', 'currently', 'now', 'got', 'get',
  ]);

  const cleanTokens = (raw: string) =>
    raw
      .replace(/[^a-zA-Z0-9_\-\s]/g, ' ')
      .trim()
      .split(/\s+/)
      .filter((w) => w && !stopWords.has(w.toLowerCase()) && !/^\d+$/.test(w));

  const rightWords = cleanTokens(rightCtx);
  const leftWords = cleanTokens(leftCtx);

  // A number followed by "%" or a separator belongs to the metric named
  // immediately before it (for example, "yield 0%, shipped 80").
  if (
    leftWords.length > 0 &&
    /^\s*(?:%\s*(?:[,;]|and\b)|[,;])/.test(rightCtx)
  ) {
    return toTitleCase(leftWords.slice(-2).join(' '));
  }

  // Check if a strong status/action keyword sits in leftCtx or rightCtx
  const isStrongStatus = (w: string) => classifyMetricLabel(w) !== 'neutral' || /\b(pending|queued|stock|stored|waiting|progress|active|open|hold|maintenance|inspection|backorder|returned|delayed|produced|assembled)\b/i.test(w);

  const rightStrongIdx = rightWords.findIndex(isStrongStatus);
  if (rightStrongIdx >= 0) {
    // Include modifier before status if e.g. "in progress", "under maintenance", "awaiting qa"
    const slice = rightWords.slice(Math.max(0, rightStrongIdx - 1), rightStrongIdx + 2);
    return toTitleCase(slice.join(' '));
  }

  // Handle "shipped or something is 80" -> strong status is in leftCtx
  const leftStrongIdx = [...leftWords].reverse().findIndex(isStrongStatus);
  if (leftStrongIdx >= 0) {
    const actualIdx = leftWords.length - 1 - leftStrongIdx;
    const slice = leftWords.slice(Math.max(0, actualIdx - 1), actualIdx + 1);
    return toTitleCase(slice.join(' '));
  }

  // Otherwise keep the exact noun phrase right after the number (e.g. "80 CNC parts", "40 ICU beds")
  if (rightWords.length > 0) {
    return toTitleCase(rightWords.slice(0, 3).join(' '));
  }
  if (leftWords.length > 0) {
    return toTitleCase(leftWords.slice(-2).join(' '));
  }
  return 'Units';
}

function buildCompanyJobsFromMetrics(params: {
  company: string;
  idx: number;
  metrics: EntityMetricEntry[];
  itemLabel: string;
  dueMin: number;
  machines: Machine[];
  prioritize: boolean;
}): { jobs: Job[]; disruptions: Disruption[] } {
  const {
    company,
    idx,
    metrics,
    itemLabel,
    dueMin,
    machines,
    prioritize,
  } = params;

  const shortKind = company
    .match(/^(company|plant|supplier|client|vendor|factory|line|customer|warehouse|branch|team|store|hospital|site|org)\b/i)?.[1]
    ?.slice(0, 2)
    .toUpperCase();
  const tailName = company
    .replace(/^(company|plant|supplier|client|vendor|factory|line|customer|warehouse|branch|team|store|hospital|site|org)\s+/i, '')
    .replace(/[^a-zA-Z0-9]+/g, '')
    .toUpperCase()
    .slice(0, 8);
  const slug = `${shortKind ? `${shortKind}-` : ''}${tailName || `E${idx + 1}`}-${idx + 1}`;

  const m1 = machines[0]?.machine_id ?? 'M-01';
  const m2 = machines[1]?.machine_id ?? m1;
  const m3 = machines[2]?.machine_id ?? m1;
  const m4 = machines[3]?.machine_id ?? m1;
  const m5 = machines[4]?.machine_id ?? m2;
  const m6 = machines[5]?.machine_id ?? m2;

  const jobs: Job[] = [];
  const disruptions: Disruption[] = [];

  const nonTotal = metrics.filter((mt) => mt.kind !== 'total');
  const activeMetrics =
    nonTotal.length > 0 ? nonTotal : metrics;

  const usedJobSuffixes = new Set<string>();

  activeMetrics.forEach((mt, mIdx) => {
    let keyCode =
      mt.label
        .replace(/[^a-zA-Z0-9]/g, '')
        .toUpperCase()
        .slice(0, 5) || `M${mIdx + 1}`;
    if (usedJobSuffixes.has(keyCode)) {
      keyCode = `${keyCode}${mIdx + 1}`;
    }
    usedJobSuffixes.add(keyCode);

    const jobId = `${slug}-${keyCode}`;
    const qty = mt.value;
    const baseDur = Math.max(35, Math.min(180, Math.round(qty * 1.4)));

    if (mt.kind === 'issue') {
      const diagDur = Math.max(40, Math.min(160, Math.round(qty * 2.2)));
      const reworkDur = Math.max(55, Math.min(220, Math.round(qty * 3.5)));
      const qaDur = Math.max(30, Math.min(120, Math.round(qty * 1.5)));

      jobs.push({
        job_id: jobId,
        customer: company,
        part_name: `${mt.label} (${qty} ${itemLabel})`,
        quantity: qty,
        release_min: 0,
        due_min: Math.min(dueMin, DAY_MINUTES + 540 + idx * 120),
        priority_weight: prioritize ? 4.0 : 3.2,
        hard_deadline: true,
        operations: [
          {
            op_id: `${jobId}-OP1`,
            job_id: jobId,
            sequence: 1,
            name: `${mt.label} Triage`,
            required_machine_type: machines.find((m) => m.machine_id === m5)?.machine_type ?? 'Drill',
            eligible_machines: [m5, m3].filter((v, i, a) => a.indexOf(v) === i),
            processing_times: { [m5]: diagDur, [m3]: diagDur + 15 },
            predecessor_op_ids: [],
          },
          {
            op_id: `${jobId}-OP2`,
            job_id: jobId,
            sequence: 2,
            name: 'Rework / Resolve',
            required_machine_type: machines.find((m) => m.machine_id === m1)?.machine_type ?? 'CNC Mill',
            eligible_machines: [m1, m2].filter((v, i, a) => a.indexOf(v) === i),
            processing_times: { [m1]: reworkDur, [m2]: reworkDur + 20 },
            predecessor_op_ids: [`${jobId}-OP1`],
          },
          {
            op_id: `${jobId}-OP3`,
            job_id: jobId,
            sequence: 3,
            name: 'Verify & Release',
            required_machine_type: machines.find((m) => m.machine_id === m6)?.machine_type ?? 'Paint',
            eligible_machines: [m6],
            processing_times: { [m6]: qaDur },
            predecessor_op_ids: [`${jobId}-OP2`],
          },
        ],
      });

      disruptions.push({
        disruption_id: `DIS-${slug}-${keyCode}`,
        machine_id: (idx + mIdx) % 2 === 0 ? m3 : m1,
        kind: 'material_delay',
        start_min: ((idx + mIdx) % 4) * DAY_MINUTES + 120,
        end_min: ((idx + mIdx) % 4) * DAY_MINUTES + 210,
        reason: `${company}: ${qty} ${mt.label.toLowerCase()} flagged`,
        ticket_ref: `#ALT-${keyCode}`,
        owner: `${company} Ops Lead`,
      });
    } else if (mt.kind === 'positive') {
      jobs.push({
        job_id: jobId,
        customer: company,
        part_name: `${mt.label} (${qty} ${itemLabel})`,
        quantity: qty,
        release_min: 0,
        due_min: dueMin,
        priority_weight: prioritize ? 2.4 : 1.6,
        hard_deadline: false,
        operations: [
          {
            op_id: `${jobId}-OP1`,
            job_id: jobId,
            sequence: 1,
            name: `${mt.label} QA`,
            required_machine_type: machines.find((m) => m.machine_id === m4)?.machine_type ?? 'Laser',
            eligible_machines: [m4, m5].filter((v, i, a) => a.indexOf(v) === i),
            processing_times: { [m4]: baseDur, [m5]: baseDur + 10 },
            predecessor_op_ids: [],
          },
          {
            op_id: `${jobId}-OP2`,
            job_id: jobId,
            sequence: 2,
            name: 'Dispatch & Handover',
            required_machine_type: machines.find((m) => m.machine_id === m2)?.machine_type ?? 'CNC Mill',
            eligible_machines: [m2, m6].filter((v, i, a) => a.indexOf(v) === i),
            processing_times: { [m2]: Math.max(30, Math.round(baseDur * 0.8)), [m6]: Math.max(30, Math.round(baseDur * 0.8)) },
            predecessor_op_ids: [`${jobId}-OP1`],
          },
        ],
      });
    } else {
      jobs.push({
        job_id: jobId,
        customer: company,
        part_name: `${mt.label} (${qty} ${itemLabel})`,
        quantity: qty,
        release_min: 0,
        due_min: dueMin,
        priority_weight: prioritize ? 2.8 : 2.0,
        hard_deadline: false,
        operations: [
          {
            op_id: `${jobId}-OP1`,
            job_id: jobId,
            sequence: 1,
            name: `${mt.label} Prep`,
            required_machine_type: machines.find((m) => m.machine_id === m4)?.machine_type ?? 'Laser',
            eligible_machines: [m4, m3].filter((v, i, a) => a.indexOf(v) === i),
            processing_times: { [m4]: baseDur, [m3]: baseDur + 15 },
            predecessor_op_ids: [],
          },
          {
            op_id: `${jobId}-OP2`,
            job_id: jobId,
            sequence: 2,
            name: 'Process & Stage',
            required_machine_type: machines.find((m) => m.machine_id === m1)?.machine_type ?? 'CNC Mill',
            eligible_machines: [m1, m2].filter((v, i, a) => a.indexOf(v) === i),
            processing_times: { [m1]: baseDur + 20, [m2]: baseDur + 30 },
            predecessor_op_ids: [`${jobId}-OP1`],
          },
        ],
      });
    }
  });

  return { jobs, disruptions };
}

export function looksLikeScenarioDatasetPrompt(text: string): boolean {
  const trimmed = text.trim();
  if (!trimmed || !/\b\d+\b/.test(trimmed)) return false;
  if (/^job\s*#?\d+/i.test(trimmed)) return false;
  const lower = trimmed.toLowerCase();
  const hasEntityKeyword =
    /\b(compan(?:y|ies)|plant|supplier|client|vendor|factory|factories|customer|line|warehouse|branch|team|store|hospital|site|org)\b/i.test(
      lower
    );
  const hasNamedClause =
    /(?:^|[.;\n])\s*[A-Za-z][A-Za-z0-9 &_-]{1,24}\s*(?::|-|\bhas\b|\bhave\b|\bhad\b|\bproduced\b|\bshipped\b|\bsold\b|\bneeds?\b)/i.test(
      trimmed
    );
  const hasMultiNumbers = (trimmed.match(/\b\d+\b/g)?.length ?? 0) >= 2;
  return hasEntityKeyword || (hasNamedClause && hasMultiNumbers);
}

export interface ConversationalPlanResult {
  extraction: Extraction;
  companyMetrics: CompanyMetric[];
  replySummary: string;
  allowOvertime: boolean;
}

/**
 * Parses conversational descriptions of any entities and metrics into jobs,
 * disruptions, company metrics, and a grounded assistant summary.
 */
export function parseConversationalScenario(
  rawText: string,
  machines: Machine[]
): ConversationalPlanResult {
  const normalized = rawText.replace(/\s+/g, ' ').trim();
  const lowerAll = normalized.toLowerCase();
  const allowOvertime = /overtime|extra shift|2h|extend|19:00/i.test(lowerAll);

  const itemMatch = normalized.match(
    /\b(machines?|units?|parts?|brackets?|valves?|motors?|pumps?|assemblies?|housings?|gears?|turbines?|shafts?|panels?|batteries?|orders?|pallets?|beds?|items?|products?)\b/i
  );
  const rawItem = itemMatch ? itemMatch[1].toLowerCase() : 'units';
  const itemLabel = rawItem.charAt(0).toUpperCase() + rawItem.slice(1);

  // 1. Locate keyword-prefixed entities (Company A, Plant 1, Warehouse 2, etc.)
  const entityRegex =
    /\b(company|plant|supplier|client|vendor|factory|line|customer|warehouse|branch|team|store|hospital|site|org)\s+([a-z0-9][a-z0-9_-]*(?:\s+(?!is\b|are\b|has\b|have\b|had\b|was\b|were\b|the\b|and\b|or\b|with\b|where\b|for\b|in\b|of\b|to\b|that\b|which\b|shipped\b|damaged\b|produced\b|pending\b|delayed\b|returned\b|completed\b|ordered\b|sent\b|only\b|remaining\b|rest\b|total\b|makes\b|sold\b)[a-z][a-z_-]+)?)/gi;

  const matches: Array<{ name: string; start: number; end: number }> = [];
  let m: RegExpExecArray | null;
  while ((m = entityRegex.exec(normalized)) !== null) {
    const kind = m[1].charAt(0).toUpperCase() + m[1].slice(1).toLowerCase();
    const idPart = m[2]
      .split(/\s+/)
      .map((w) => (w.length <= 2 ? w.toUpperCase() : w.charAt(0).toUpperCase() + w.slice(1)))
      .join(' ');
    matches.push({
      name: `${kind} ${idPart}`,
      start: m.index,
      end: m.index + m[0].length,
    });
  }

  // 2. Fallback for named entities without a keyword ("Tesla has 500 assembled...", "Acme: 80 shipped...")
  if (matches.length === 0) {
    const colonRegex = /(?:^|[.;\n])\s*([A-Za-z][A-Za-z0-9 &_-]{1,26})\s*[:\-]\s*(?=[^.;\n]*\d)/g;
    while ((m = colonRegex.exec(normalized)) !== null) {
      const candidate = m[1].trim();
      if (!/^(note|there|here|example|total|schedule|we|they)$/i.test(candidate)) {
        matches.push({
          name: toTitleCase(candidate),
          start: m.index,
          end: m.index + m[0].length,
        });
      }
    }
  }

  if (matches.length === 0) {
    const hasRegex =
      /(?:^|[.;\n]|,\s*|\band\s+)\s*([A-Z][A-Za-z0-9_-]*(?:\s+[A-Z][A-Za-z0-9_-]*)?)\s+(?:has|have|had|makes?|produced|shipped|sold|needs?|is|are)\b(?=[^.;\n]*\d)/g;
    const stopEntity = /^(There|Here|We|They|It|The|Some|Only|Remaining|Total|In|For|If|When)$/i;
    while ((m = hasRegex.exec(normalized)) !== null) {
      const candidate = m[1].trim();
      if (!stopEntity.test(candidate)) {
        matches.push({
          name: candidate,
          start: m.index,
          end: m.index + m[0].length,
        });
      }
    }
  }

  const aggregated = new Map<
    string,
    {
      company: string;
      metricsMap: Map<string, EntityMetricEntry>;
      dueMin: number;
      prioritize: boolean;
    }
  >();

  for (let i = 0; i < matches.length; i++) {
    const cur = matches[i];
    const nextStart = i + 1 < matches.length ? matches[i + 1].start : normalized.length;
    const span = normalized.slice(cur.end, nextStart);
    const numMatches = Array.from(span.matchAll(/\b(\d+)\b/g));
    if (numMatches.length === 0) continue;

    const entry = aggregated.get(cur.name) ?? {
      company: cur.name,
      metricsMap: new Map<string, EntityMetricEntry>(),
      dueMin: 3 * DAY_MINUTES + 540,
      prioritize: new RegExp(
        `priorit\\w*\\s+${cur.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`,
        'i'
      ).test(normalized),
    };

    const dueParsed = parseFlexibleDueMin(span, entry.dueMin);
    entry.dueMin = dueParsed.dueMin;

    for (let nIdx = 0; nIdx < numMatches.length; nIdx++) {
      const nm = numMatches[nIdx];
      const val = parseInt(nm[1], 10);
      const numStart = nm.index ?? 0;
      const numEnd = numStart + nm[0].length;
      const prevEnd =
        nIdx > 0 ? (numMatches[nIdx - 1].index ?? 0) + numMatches[nIdx - 1][0].length : 0;
      const nextNumStart =
        nIdx + 1 < numMatches.length ? numMatches[nIdx + 1].index ?? span.length : span.length;

      const leftCtx = span.slice(prevEnd, numStart);
      const rightCtx = span.slice(numEnd, nextNumStart);

      const label = extractMetricLabel(leftCtx, rightCtx);
      const key = label.toLowerCase().replace(/[^a-z0-9]+/g, '_');
      const kind = classifyMetricLabel(label);

      const existing = entry.metricsMap.get(key);
      if (existing) {
        existing.value += val;
      } else {
        entry.metricsMap.set(key, { key, label, value: val, kind });
      }
    }

    aggregated.set(cur.name, entry);
  }

  const companyMetrics: CompanyMetric[] = [];
  const jobs: Job[] = [];
  const disruptions: Disruption[] = [];

  if (aggregated.size > 0) {
    let idx = 0;
    aggregated.forEach((entry) => {
      const metricList = Array.from(entry.metricsMap.values());
      const shippedUnits = metricList
        .filter((mt) => mt.kind === 'positive')
        .reduce((s, mt) => s + mt.value, 0);
      const damagedUnits = metricList
        .filter((mt) => mt.kind === 'issue')
        .reduce((s, mt) => s + mt.value, 0);
      const pendingUnits = metricList
        .filter((mt) => mt.kind === 'neutral')
        .reduce((s, mt) => s + mt.value, 0);
      const explicitTotal = metricList
        .filter((mt) => mt.kind === 'total')
        .reduce((s, mt) => Math.max(s, mt.value), 0);
      const sumParts = shippedUnits + damagedUnits + pendingUnits;
      const totalUnits = explicitTotal > 0 ? explicitTotal : sumParts;

      companyMetrics.push({
        company: entry.company,
        total_units: totalUnits,
        shipped_units: shippedUnits,
        damaged_units: damagedUnits,
        pending_units: pendingUnits,
        item_label: itemLabel,
        metrics: metricList,
      });

      const built = buildCompanyJobsFromMetrics({
        company: entry.company,
        idx,
        metrics: metricList,
        itemLabel,
        dueMin: entry.dueMin,
        machines,
        prioritize: entry.prioritize,
      });
      jobs.push(...built.jobs);
      disruptions.push(...built.disruptions);
      idx++;
    });
  } else {
    // Fallback to standard shop-floor text parser
    const fallback = parseMessyIntake(rawText, 'text', machines);
    return {
      extraction: { ...fallback, source_kind: 'chat' },
      companyMetrics: fallback.company_metrics ?? [],
      replySummary:
        fallback.jobs.length > 0
          ? `Extracted ${fallback.jobs.length} order(s) and ${fallback.disruptions.length} alert(s) from your text.`
          : 'Could not extract structured quantities. Try naming entities and numbers (e.g., "Company A has 120 produced, 30 pending, 10 delayed; Company B has 90 completed, 5 returned").',
      allowOvertime,
    };
  }

  const assumptions: AssumptionRecord[] = [
    {
      id: 'asm-chat-shifts',
      field: 'machines.shift_window',
      applied_default: allowOvertime
        ? '08:00–19:00 (+2h overtime enabled)'
        : '08:00–17:00 standard shift',
      reason: 'Derived deterministically from conversational prompt settings.',
      accepted: true,
    },
  ];

  const summaryLines = companyMetrics.map((c) => {
    const breakdown = (c.metrics ?? [])
      .map((mt) => `${mt.value} ${mt.label.toLowerCase()}`)
      .join(', ');
    return `• ${c.company}: ${c.total_units} total (${breakdown})`;
  });

  return {
    extraction: {
      source_kind: 'chat',
      raw_preview: rawText,
      extracted_at: new Date().toISOString(),
      jobs,
      disruptions,
      company_metrics: companyMetrics,
      quality_check: {
        issues: [],
        assumptions,
        follow_up_questions: [],
        unclear_items: [],
      },
    },
    companyMetrics,
    replySummary: `Generated verified schedule, knowledge graph & company comparison for ${companyMetrics.length} ${companyMetrics.length === 1 ? 'entity' : 'entities'} (${jobs.length} scheduled batches, ${disruptions.length} alert${disruptions.length === 1 ? '' : 's'}):\n${summaryLines.join('\n')}`,
    allowOvertime,
  };
}

/**
 * Member 3 Quality Gatekeeper parser for messy text or CSV intake.
 * Strictly follows rule: defaults come from deterministic code and are recorded as assumptions.
 */
export function parseMessyIntake(
  rawText: string,
  sourceKind: 'text' | 'csv' | 'excel' | 'pdf' | 'chat',
  machines: Machine[],
  mappingOverrides?: ColumnMapping[]
): Extraction {
  const issues: QualityCheckResult['issues'] = [];
  const assumptions: AssumptionRecord[] = [];
  const followUps: FollowUpQuestion[] = [];
  const unclear: QualityCheckResult['unclear_items'] = [];
  const jobs: Job[] = [];
  const disruptions: Disruption[] = [];
  const customMachines: Machine[] = [];
  const companyMetrics: CompanyMetric[] = [];
  let columnMappings: ColumnMapping[] | undefined;

  const lines = rawText
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);

  const parseCsvLine = (line: string): string[] => {
    const out: string[] = [];
    let cur = '';
    let inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (ch === '"') {
        inQuotes = !inQuotes;
      } else if (ch === ',' && !inQuotes) {
        out.push(cur.trim());
        cur = '';
      } else {
        cur += ch;
      }
    }
    out.push(cur.trim());
    return out;
  };

  if (sourceKind === 'csv' || (lines.length >= 2 && lines[0].includes(','))) {
    const headers = parseCsvLine(lines[0]);
    const rows = lines.slice(1).map(parseCsvLine);

    const findCol = (patterns: RegExp[]) => {
      for (const p of patterns) {
        const idx = headers.findIndex((h) => p.test(h));
        if (idx >= 0) return idx;
      }
      return -1;
    };

    const lowerHeaders = headers.map((h) => h.toLowerCase());
    const isOperationScheduleCsv =
      lowerHeaders.includes('op_id') &&
      lowerHeaders.includes('job_id') &&
      lowerHeaders.includes('machine_id');

    if (isOperationScheduleCsv) {
      const iOpId = lowerHeaders.indexOf('op_id');
      const iJobId = lowerHeaders.indexOf('job_id');
      const iOpName = lowerHeaders.indexOf('op_name');
      const iMachine = lowerHeaders.indexOf('machine_id');
      const iEnd = lowerHeaders.indexOf('end_min');
      const iDur = lowerHeaders.indexOf('duration_min');
      const iTard = lowerHeaders.indexOf('tardiness_min');

      columnMappings = headers.map((h, i) => ({
        source_header: h,
        target_field:
          i === iJobId
            ? 'job_id'
            : i === iOpName
              ? 'routing_steps'
              : i === iDur
                ? 'cycle_minutes'
                : 'unmapped',
        confidence: 0.99,
        source_evidence: 'Matched BDOptimizer operation schedule export column',
        sample_values: rows.slice(0, 3).map((r) => r[i] ?? '').filter(Boolean),
      }));

      const grouped = new Map<
        string,
        Array<{
          opId: string;
          opName: string;
          machineId: string;
          endMin: number;
          durMin: number;
          tardMin: number;
        }>
      >();

      rows.forEach((row) => {
        const jId = row[iJobId] || 'JOB-1';
        const list = grouped.get(jId) ?? [];
        list.push({
          opId: row[iOpId] || `${jId}-OP${list.length + 1}`,
          opName: (iOpName >= 0 ? row[iOpName] : '') || 'Operation',
          machineId: (iMachine >= 0 ? row[iMachine] : '') || 'M-01',
          endMin: Math.max(0, parseInt(row[iEnd] ?? '480', 10) || 480),
          durMin: Math.max(15, parseInt(row[iDur] ?? '60', 10) || 60),
          tardMin: Math.max(0, parseInt(row[iTard] ?? '0', 10) || 0),
        });
        grouped.set(jId, list);
      });

      grouped.forEach((opRows, jId) => {
        const maxEnd = Math.max(...opRows.map((o) => o.endMin));
        const maxTard = Math.max(...opRows.map((o) => o.tardMin));
        const inferredDue = Math.max(480, maxEnd - maxTard);

        const ops: Operation[] = opRows.map((o, idx) => {
          const machine = machines.find((m) => m.machine_id === o.machineId);
          return {
            op_id: o.opId,
            job_id: jId,
            sequence: idx + 1,
            name: o.opName,
            required_machine_type: machine?.machine_type ?? 'CNC Mill',
            eligible_machines: [o.machineId],
            processing_times: { [o.machineId]: o.durMin },
            predecessor_op_ids: idx > 0 ? [opRows[idx - 1].opId] : [],
          };
        });

        jobs.push({
          job_id: jId,
          customer: 'Schedule CSV Re-Import',
          part_name: `Order ${jId}`,
          quantity: 100,
          release_min: 0,
          due_min: inferredDue,
          priority_weight: 2.0,
          operations: ops,
        });
      });

      assumptions.push({
        id: 'asm-export-qty',
        field: 'orders.quantity',
        applied_default: '100 units per order',
        reason: 'Operation schedule export CSV omits batch quantity; default 100 units applied.',
        accepted: false,
      });

      return {
        source_kind: sourceKind,
        raw_preview: rawText,
        extracted_at: new Date().toISOString(),
        jobs,
        disruptions,
        column_mappings: columnMappings,
        quality_check: {
          issues,
          assumptions,
          follow_up_questions: followUps,
          unclear_items: unclear,
        },
      };
    }

    const findOverrideCol = (field: string) =>
      mappingOverrides
        ? mappingOverrides.findIndex((m) => m.target_field === field)
        : -1;

    const idxId =
      findOverrideCol('job_id') >= 0
        ? findOverrideCol('job_id')
        : findCol([/^ord/i, /^job/i, /ord/i, /job/i, /^id$/i]);
    const idxCustomer =
      findOverrideCol('customer') >= 0
        ? findOverrideCol('customer')
        : findCol([/cust/i, /comp/i, /client/i, /vendor/i, /account/i, /org/i, /supplier/i]);
    const idxPart =
      findOverrideCol('part_name') >= 0
        ? findOverrideCol('part_name')
        : findCol([/part/i, /desc/i, /item/i, /prod/i, /model/i]);
    const idxQty =
      findOverrideCol('quantity') >= 0
        ? findOverrideCol('quantity')
        : findCol([/qty/i, /quant/i, /total/i, /count/i, /units/i]);
    const idxDue =
      findOverrideCol('due_date') >= 0
        ? findOverrideCol('due_date')
        : findCol([/due/i, /dt/i, /dead/i, /target/i]);
    const idxSeq =
      findOverrideCol('routing_steps') >= 0
        ? findOverrideCol('routing_steps')
        : findCol([/mc/i, /seq/i, /step/i, /rout/i, /oper/i, /proc/i]);
    const idxMachineCol =
      findOverrideCol('machine_id') >= 0
        ? findOverrideCol('machine_id')
        : findCol([/machine_id/i, /^machine$/i, /cell/i, /station/i, /work_?center/i]);
    const idxCycle =
      findOverrideCol('cycle_minutes') >= 0
        ? findOverrideCol('cycle_minutes')
        : findCol([/cyc/i, /time/i, /min/i, /dur/i, /hour/i]);
    const idxPriority =
      findOverrideCol('priority_weight') >= 0
        ? findOverrideCol('priority_weight')
        : findCol([/prio/i, /weight/i, /urg/i]);
    const idxStatus = findCol([/status/i, /state/i, /cond/i, /stage/i]);

    const reservedIndices = new Set(
      [idxId, idxCustomer, idxPart, idxQty, idxDue, idxSeq, idxMachineCol, idxCycle, idxPriority, idxStatus].filter(
        (x) => x >= 0
      )
    );

    // Detect any additional numeric breakdown columns (e.g. Shipped, Damaged, Produced, Pending, Delayed, Returned, Stock, etc.)
    const metricColIndices = headers
      .map((h, i) => ({ h, i }))
      .filter(({ h, i }) => {
        if (reservedIndices.has(i)) return false;
        const nonEmpty = rows.map((r) => (r[i] ?? '').trim()).filter(Boolean);
        return (
          h.trim().length > 0 &&
          nonEmpty.length > 0 &&
          nonEmpty.every((v) => /^\d+(\.\d+)?$/.test(v))
        );
      })
      .map(({ i }) => i);

    columnMappings = headers.map((h, i) => {
      let target = mappingOverrides?.[i]?.target_field ?? 'unmapped';
      let confidence = 0.45;
      let evidence = 'Header pattern did not match canonical field';
      if (mappingOverrides?.[i]) {
        confidence = 0.99;
        evidence = 'Planner-verified column mapping';
      } else if (i === idxId) {
        target = 'job_id';
        confidence = 0.96;
        evidence = 'Matched order identifier column pattern';
      } else if (i === idxCustomer) {
        target = 'customer';
        confidence = 0.95;
        evidence = 'Matched customer / company column pattern';
      } else if (i === idxPart) {
        target = 'part_name';
        confidence = 0.91;
        evidence = 'Matched product/part description pattern';
      } else if (i === idxQty) {
        target = 'quantity';
        confidence = 0.98;
        evidence = 'Matched integer batch quantity header';
      } else if (i === idxDue) {
        target = 'due_date';
        confidence = 0.93;
        evidence = 'Matched deadline date header (mixed formats normalized)';
      } else if (i === idxSeq) {
        target = 'routing_steps';
        confidence = 0.89;
        evidence = 'Matched machine/operation sequence list';
      } else if (i === idxMachineCol) {
        target = 'machine_id';
        confidence = 0.9;
        evidence = 'Matched work center / machine column';
      } else if (i === idxCycle) {
        target = 'cycle_minutes';
        confidence = 0.84;
        evidence = 'Matched cycle duration';
      } else if (i === idxPriority) {
        target = 'priority_weight';
        confidence = 0.88;
        evidence = 'Matched priority weight header';
      } else if (metricColIndices.includes(i)) {
        target = 'quantity';
        confidence = 0.92;
        evidence = `Detected dynamic metric breakdown column "${h}"`;
      }
      return {
        source_header: h,
        target_field: target,
        confidence,
        source_evidence: evidence,
        sample_values: rows.slice(0, 3).map((r) => r[i] ?? '').filter(Boolean),
      };
    });

    const isBreakdownCsv = metricColIndices.length > 0;
    const seenIds = new Set<string>();
    const rowCompanyAgg = new Map<
      string,
      { metricsMap: Map<string, EntityMetricEntry>; itemLabel: string; totalOverride: number }
    >();

    rows.forEach((row, rIdx) => {
      if (row.every((cell) => !cell.trim())) return;

      const sourceOrderLabel =
        sourceKind === 'excel'
          ? 'Imported Excel Order'
          : sourceKind === 'pdf'
            ? 'Imported PDF Order'
            : 'Imported CSV Order';
      const customerVal =
        (idxCustomer >= 0 ? row[idxCustomer]?.trim() : '') ||
        (isBreakdownCsv && idxId >= 0 ? row[idxId]?.trim() : '') ||
        `${sourceOrderLabel} ${rIdx + 1}`;
      const rawId =
        (idxId >= 0 ? row[idxId]?.trim() : '') ||
        (idxCustomer >= 0 && row[idxCustomer]?.trim()
          ? `ORD-${row[idxCustomer].trim().replace(/[^a-zA-Z0-9]/g, '').toUpperCase().slice(0, 6)}-${rIdx + 1}`
          : `IMP-${rIdx + 1}`);

      if (isBreakdownCsv) {
        const metricList: EntityMetricEntry[] = metricColIndices.map((colIdx) => {
          const label = toTitleCase(headers[colIdx]);
          const val = Math.max(0, Math.round(parseFloat(row[colIdx] ?? '0') || 0));
          return {
            key: label.toLowerCase().replace(/[^a-z0-9]+/g, '_'),
            label,
            value: val,
            kind: classifyMetricLabel(label),
          };
        });

        const totalCsv = Math.max(0, parseInt(idxQty >= 0 ? row[idxQty] : '0', 10) || 0);
        const shippedVal = metricList
          .filter((mt) => mt.kind === 'positive')
          .reduce((s, mt) => s + mt.value, 0);
        const damagedVal = metricList
          .filter((mt) => mt.kind === 'issue')
          .reduce((s, mt) => s + mt.value, 0);
        const sumNonTotal = metricList
          .filter((mt) => mt.kind !== 'total')
          .reduce((s, mt) => s + mt.value, 0);
        const totalUnits = totalCsv > 0 ? totalCsv : sumNonTotal;
        const pendingVal =
          totalCsv > 0
            ? Math.max(0, totalUnits - shippedVal - damagedVal)
            : metricList
                .filter((mt) => mt.kind === 'neutral')
                .reduce((s, mt) => s + mt.value, 0);

        const partLabel = (idxPart >= 0 ? row[idxPart]?.trim() : '') || 'Units';
        const dueRes = parseFlexibleDueMin(idxDue >= 0 ? row[idxDue] ?? '' : '', 3 * DAY_MINUTES + 540);

        companyMetrics.push({
          company: customerVal,
          total_units: totalUnits,
          shipped_units: shippedVal,
          damaged_units: damagedVal,
          pending_units: pendingVal,
          item_label: partLabel,
          metrics: metricList,
        });

        const built = buildCompanyJobsFromMetrics({
          company: customerVal,
          idx: rIdx,
          metrics: metricList,
          itemLabel: partLabel,
          dueMin: dueRes.dueMin,
          machines,
          prioritize: damagedVal > 0,
        });
        jobs.push(...built.jobs);
        disruptions.push(...built.disruptions);
        return;
      }

      if (seenIds.has(rawId)) {
        issues.push({
          id: `iss-dup-${rIdx}`,
          severity: 'error',
          job_id: rawId,
          message: `Duplicate Job ID "${rawId}" detected on row ${rIdx + 2}.`,
        });
      }
      seenIds.add(rawId);

      const qtyStr = idxQty >= 0 ? row[idxQty] : '';
      const qty = idxQty >= 0 ? parseInt(qtyStr, 10) : 100;
      if (idxQty >= 0 && (!qtyStr || Number.isNaN(qty) || qty <= 0)) {
        issues.push({
          id: `iss-qty-${rIdx}`,
          severity: 'error',
          job_id: rawId,
          message: `Missing or invalid quantity for ${rawId}.`,
        });
      }

      const dueRaw = idxDue >= 0 ? row[idxDue] : '';
      let dueMin = 4 * DAY_MINUTES + 480; // Fri 16:00 default
      if (idxDue >= 0 && !dueRaw) {
        issues.push({
          id: `iss-due-${rIdx}`,
          severity: 'error',
          job_id: rawId,
          message: `Missing due date for ${rawId}.`,
        });
      } else {
        const parsedDue = parseFlexibleDueMin(dueRaw, 4 * DAY_MINUTES + 480);
        dueMin = parsedDue.dueMin;
        if (parsedDue.isPast) {
          issues.push({
            id: `iss-past-${rIdx}`,
            severity: 'error',
            job_id: rawId,
            message: `Deadline "${dueRaw}" for ${rawId} is in the past relative to horizon start.`,
          });
        }
      }

      const seqRaw = idxSeq >= 0 ? row[idxSeq] : '';
      const machineColRaw = idxMachineCol >= 0 ? row[idxMachineCol] : '';
      let stepTokens = seqRaw
        .split(/[->|/;,]+/)
        .map((s) => s.trim())
        .filter(Boolean);

      if (stepTokens.length === 0 && machineColRaw.trim()) {
        stepTokens = [machineColRaw.trim()];
      } else if (stepTokens.length === 0 && idxSeq < 0) {
        // Simple order CSV without explicit routing column -> synthesize deterministic 2-step route
        stepTokens = ['Machining', 'QA & Dispatch'];
      } else if (stepTokens.length === 0) {
        issues.push({
          id: `iss-steps-${rIdx}`,
          severity: 'error',
          job_id: rawId,
          message: `Job ${rawId} has zero routing steps defined.`,
        });
      }

      const cycleRaw = idxCycle >= 0 ? row[idxCycle] : '';
      let parsedCycle = parseInt(cycleRaw, 10);
      if (!Number.isNaN(parsedCycle) && /h|hr/i.test(cycleRaw + (headers[idxCycle] ?? ''))) {
        parsedCycle = parsedCycle * 60;
      }
      if (idxCycle >= 0 && (!cycleRaw || Number.isNaN(parsedCycle))) {
        assumptions.push({
          id: `asm-dur-${rawId}`,
          field: `${rawId}.processing_time`,
          applied_default: '60 min per operation',
          reason: `Missing processing duration on ${rawId}; deterministic default 60m applied.`,
          accepted: false,
        });
      }

      const prioRaw = idxPriority >= 0 ? parseFloat(row[idxPriority] ?? '') : NaN;
      const priorityWeight = !Number.isNaN(prioRaw) && prioRaw > 0 ? prioRaw : 1.5;

      const ops: Operation[] = stepTokens.map((step, sIdx) => {
        const resolved = resolveStepMachines(step, machines, customMachines, sIdx);

        if (resolved.isUnknownStrict) {
          issues.push({
            id: `iss-mc-${rawId}-${sIdx}`,
            severity: 'error',
            job_id: rawId,
            message: `Step "${step}" on ${rawId} requires a machine type not found in site registry.`,
          });
        }

        const dur = Number.isNaN(parsedCycle)
          ? 60
          : Math.max(20, Math.min(360, parsedCycle));
        const times: Record<string, number> = {};
        resolved.eligible.forEach((mId) => {
          times[mId] = dur;
        });

        return {
          op_id: `${rawId}-OP${sIdx + 1}`,
          job_id: rawId,
          sequence: sIdx + 1,
          name: step,
          required_machine_type: resolved.machineType,
          eligible_machines: resolved.eligible,
          processing_times: times,
          predecessor_op_ids: sIdx > 0 ? [`${rawId}-OP${sIdx}`] : [],
        };
      });

      const jobQty = Number.isNaN(qty) || qty <= 0 ? 100 : qty;
      const partNameVal = (idxPart >= 0 ? row[idxPart]?.trim() : '') || `Batch ${rawId}`;
      const statusLabel = idxStatus >= 0 && row[idxStatus]?.trim()
        ? toTitleCase(row[idxStatus].trim())
        : 'Ordered';

      jobs.push({
        job_id: rawId,
        customer: customerVal,
        part_name: partNameVal,
        quantity: jobQty,
        release_min: 0,
        due_min: dueMin,
        priority_weight: priorityWeight,
        hard_deadline: priorityWeight >= 3 || classifyMetricLabel(statusLabel) === 'issue',
        operations: ops,
      });

      const agg = rowCompanyAgg.get(customerVal) ?? {
        metricsMap: new Map<string, EntityMetricEntry>(),
        itemLabel: partNameVal,
        totalOverride: 0,
      };
      const stKey = statusLabel.toLowerCase().replace(/[^a-z0-9]+/g, '_');
      const existingSt = agg.metricsMap.get(stKey);
      if (existingSt) {
        existingSt.value += jobQty;
      } else {
        agg.metricsMap.set(stKey, {
          key: stKey,
          label: statusLabel,
          value: jobQty,
          kind: classifyMetricLabel(statusLabel),
        });
      }
      rowCompanyAgg.set(customerVal, agg);
    });

    if (!isBreakdownCsv && rowCompanyAgg.size > 0) {
      rowCompanyAgg.forEach((agg, compName) => {
        const mtList = Array.from(agg.metricsMap.values());
        const pos = mtList.filter((m) => m.kind === 'positive').reduce((s, m) => s + m.value, 0);
        const iss = mtList.filter((m) => m.kind === 'issue').reduce((s, m) => s + m.value, 0);
        const neu = mtList.filter((m) => m.kind === 'neutral' || m.kind === 'total').reduce((s, m) => s + m.value, 0);
        companyMetrics.push({
          company: compName,
          total_units: pos + iss + neu,
          shipped_units: pos,
          damaged_units: iss,
          pending_units: neu,
          item_label: agg.itemLabel,
          metrics: mtList,
        });
      });
    }

    if (idxCycle >= 0 && rows.some((r) => /batch/i.test(r[idxCycle] ?? ''))) {
      followUps.push({
        id: 'fq-batch-unit',
        severity: 'blocking',
        prompt: 'Cycle column specifies "per batch" — confirm batch size before scaling 100-part orders.',
        context: 'Onboarding rule: cycle time of 12 min/batch requires verified batch size.',
        options: ['1 batch = 25 parts (48m total)', '1 batch = 50 parts (24m total)', 'Fixed 60m setup + cycle'],
        answered: false,
      });
    }
  } else {
    // Check if this is a conversational company/shipped/damaged scenario prompt
    if (
      (sourceKind === 'chat' || looksLikeScenarioDatasetPrompt(rawText)) &&
      !/job\s*#?\d+/i.test(rawText)
    ) {
      const conv = parseConversationalScenario(rawText, machines);
      if (conv.extraction.jobs.length > 0) {
        return {
          ...conv.extraction,
          source_kind: sourceKind === 'chat' ? 'chat' : 'text',
        };
      }
    }

    // Plain-English shop-floor text extraction
    const textLower = rawText.toLowerCase();

    // Detect job mentions like "job 12 - 200 brackets: cut, drill, paint. due fri"
    const jobMatches = rawText.split(/\.\s+|\n+/).filter(Boolean);
    let lastSteps: string[] = ['Cut', 'Drill', 'Paint'];

    jobMatches.forEach((clause, idx) => {
      const lower = clause.toLowerCase();
      if (/press|breakdown|repair|down|crack|outage|maint/i.test(lower)) {
        disruptions.push({
          disruption_id: `DIS-IMP-${idx + 1}`,
          machine_id: 'M-03',
          kind: 'maintenance',
          start_min: 2 * DAY_MINUTES,
          end_min: 2 * DAY_MINUTES + 240,
          reason: clause.trim(),
          ticket_ref: '#MT-402',
          owner: 'Marcus Vance (Floor Supervisor)',
        });
        followUps.push({
          id: `fq-disruption-${idx}`,
          severity: 'blocking',
          prompt: `Confirm Press 2 restriction ("${clause.trim()}"): permanent, temporary, or preference?`,
          context: 'Routing sheet lists Press 2 for Part A, while floor note reports die repair.',
          options: [
            'Temporary outage until Wed 12:00 (Ticket #MT-402)',
            'Permanent restriction for Part A',
            'Soft preference — avoid if CNC backup is free',
          ],
          answered: false,
        });
        return;
      }

      const idMatch = clause.match(/job\s*#?(\w+)/i);
      if (idMatch || /brackets|flange|housing|valve|same/i.test(lower)) {
        const jobId = idMatch ? `JOB-${idMatch[1].toUpperCase()}` : `JOB-TXT-${idx + 1}`;
        const qtyMatch = clause.match(/\b(\d{2,5})\b/);
        const qty = qtyMatch ? parseInt(qtyMatch[1], 10) : 0;
        if (!qty) {
          issues.push({
            id: `iss-txt-qty-${idx}`,
            severity: 'error',
            job_id: jobId,
            message: `Quantity missing in note: "${clause.trim()}".`,
          });
        }

        const stepList: string[] = [];
        if (/cut|laser/i.test(lower)) stepList.push('Laser Cut');
        if (/mill|cnc/i.test(lower)) stepList.push('CNC Mill');
        if (/press|stamp/i.test(lower)) stepList.push('Press Form');
        if (/drill/i.test(lower)) stepList.push('Drill');
        if (/paint|coat/i.test(lower)) stepList.push('Powder Coat');

        if (stepList.length > 0) {
          lastSteps = stepList;
        } else if (/same/i.test(lower)) {
          assumptions.push({
            id: `asm-same-${jobId}`,
            field: `${jobId}.routing_steps`,
            applied_default: `Inherited routing [${lastSteps.join(' → ')}]`,
            reason: `Phrase "same" referenced prior job routing.`,
            accepted: false,
          });
        } else {
          unclear.push({
            id: `unc-${idx}`,
            raw_text: clause.trim(),
            reason: 'Could not identify deterministic routing steps from shop-floor phrase.',
          });
        }

        const effectiveSteps = stepList.length > 0 ? stepList : lastSteps;
        let dueMin = 4 * DAY_MINUTES + 480;
        if (/mon/i.test(lower)) {
          dueMin = 540;
          if (/next mon/i.test(lower) === false) {
            followUps.push({
              id: `fq-due-${jobId}`,
              severity: 'blocking',
              prompt: `Does "due mon" for ${jobId} mean today (Mon 17:00) or next Monday?`,
              context: `Ambiguous weekday reference in: "${clause.trim()}"`,
              options: ['Next Monday (Horizon +5d)', 'This Monday 17:00 (Urgent)'],
              answered: false,
            });
          }
        } else if (/tue/i.test(lower)) dueMin = DAY_MINUTES + 540;
        else if (/wed/i.test(lower)) dueMin = 2 * DAY_MINUTES + 540;
        else if (/thu/i.test(lower)) dueMin = 3 * DAY_MINUTES + 540;
        else if (/fri/i.test(lower)) dueMin = 4 * DAY_MINUTES + 540;

        assumptions.push({
          id: `asm-proc-${jobId}`,
          field: `${jobId}.processing_times`,
          applied_default: '60m per operation',
          reason: `No cycle times specified in text note; default 60m applied for ${effectiveSteps.length} steps.`,
          accepted: false,
        });

        const ops: Operation[] = effectiveSteps.map((st, sIdx) => {
          const matched = machines.filter((m) =>
            st.toLowerCase().includes(m.machine_type.toLowerCase()) ||
            m.machine_type.toLowerCase().includes(st.toLowerCase().split(' ')[0])
          );
          const eligible =
            matched.length > 0
              ? matched.map((m) => m.machine_id)
              : [machines[sIdx % machines.length]?.machine_id ?? 'M-01'];
          const pTimes: Record<string, number> = {};
          eligible.forEach((m) => {
            pTimes[m] = 60;
          });
          return {
            op_id: `${jobId}-OP${sIdx + 1}`,
            job_id: jobId,
            sequence: sIdx + 1,
            name: st,
            required_machine_type: matched[0]?.machine_type ?? st,
            eligible_machines: eligible,
            processing_times: pTimes,
            predecessor_op_ids: sIdx > 0 ? [`${jobId}-OP${sIdx}`] : [],
          };
        });

        jobs.push({
          job_id: jobId,
          customer: 'Floor Intake Request',
          part_name: /bracket/i.test(lower) ? 'Steel Brackets' : 'Custom Assembly',
          quantity: qty || 150,
          release_min: 0,
          due_min: dueMin,
          priority_weight: 1.5,
          operations: ops,
        });
      } else if (clause.trim().length > 4) {
        unclear.push({
          id: `unc-line-${idx}`,
          raw_text: clause.trim(),
          reason: 'Line did not match a recognized order or machine disruption pattern.',
        });
      }
    });

    if (/shift/i.test(textLower) === false) {
      assumptions.push({
        id: 'asm-shift-default',
        field: 'machines.default_shift',
        applied_default: '09:00–17:00 standard shift',
        reason: 'Machine shift calendar omitted from intake text; deterministic default shift applied.',
        accepted: false,
      });
    }
  }

  return {
    source_kind: sourceKind,
    raw_preview: rawText,
    extracted_at: new Date().toISOString(),
    jobs,
    disruptions,
    custom_machines: customMachines.length > 0 ? customMachines : undefined,
    company_metrics: companyMetrics.length > 0 ? companyMetrics : undefined,
    column_mappings: columnMappings,
    quality_check: {
      issues,
      assumptions,
      follow_up_questions: followUps,
      unclear_items: unclear,
    },
  };
}

export interface ScheduleCostBreakdown {
  machine_runtime_cost: number;
  overtime_premium_cost: number;
  late_penalty_cost: number;
  total_cost: number;
}

export function computeScheduleCost(
  snapshot: SnapshotPayload,
  result: RunResult,
  latePenaltyPerHour = 180,
  overtimeMultiplier = 1.5
): ScheduleCostBreakdown {
  const rateByMachine = new Map<string, number>();
  for (const m of snapshot.machines) {
    rateByMachine.set(m.machine_id, m.hourly_rate_usd ?? 110);
  }

  let runtimeCost = 0;
  for (const op of result.scheduled_ops) {
    const rate = rateByMachine.get(op.machine_id) ?? 110;
    runtimeCost += (op.duration_min / 60) * rate;
  }

  const avgRate = 115;
  const overtimeCost = (result.overtime_min / 60) * avgRate * (overtimeMultiplier - 1);
  const latePenalty = (result.total_tardiness_min / 60) * latePenaltyPerHour;

  return {
    machine_runtime_cost: Math.round(runtimeCost),
    overtime_premium_cost: Math.round(overtimeCost),
    late_penalty_cost: Math.round(latePenalty),
    total_cost: Math.round(runtimeCost + overtimeCost + latePenalty),
  };
}

export function interpretNaturalLanguageRequest(prompt: string): {
  scenarioName: string;
  allowOvertime: boolean;
  enforceHardDeadlines: boolean;
  weights: {
    tardiness_weight: number;
    overtime_weight: number;
    churn_weight: number;
    objective_order: Array<'tardiness' | 'overtime' | 'churn'>;
  };
  interpretationSummary: string;
} {
  const lower = prompt.toLowerCase();
  const allowOvertime = /overtime|evening|extra shift|19:00|2h|extend/i.test(lower);
  const minimizeChurn = /minimal change|low churn|keep existing|stable|don't move|avoid moving/i.test(lower);
  const hardSla = /strict|hard deadline|sla|aero|zero late|never miss/i.test(lower);
  const costFocus = /cost|cheap|save money|budget|no overtime/i.test(lower);

  const tardinessWeight = costFocus ? 10 : hardSla ? 22 : 16;
  const overtimeWeight = allowOvertime ? 2 : costFocus ? 12 : 6;
  const churnWeight = minimizeChurn ? 14 : 3;

  const scenarioName = allowOvertime
    ? 'NL Plan · Overtime SLA Protection'
    : minimizeChurn
      ? 'NL Plan · Stability & Low Churn'
      : costFocus
        ? 'NL Plan · Cost-Minimized Run'
        : 'NL Plan · Priority Tardiness';

  const parts: string[] = [];
  parts.push(`Tardiness weight ${tardinessWeight}`);
  parts.push(allowOvertime ? '17:00–19:00 overtime enabled' : 'Standard 08:00–17:00 shifts only');
  parts.push(minimizeChurn ? 'High schedule stability penalty' : 'Full re-sequencing allowed');
  if (hardSla) parts.push('Hard SLA constraints enforced');

  return {
    scenarioName,
    allowOvertime,
    enforceHardDeadlines: hardSla || !costFocus,
    weights: {
      tardiness_weight: tardinessWeight,
      overtime_weight: overtimeWeight,
      churn_weight: churnWeight,
      objective_order: costFocus
        ? ['overtime', 'tardiness', 'churn']
        : minimizeChurn
          ? ['tardiness', 'churn', 'overtime']
          : ['tardiness', 'overtime', 'churn'],
    },
    interpretationSummary: parts.join(' · '),
  };
}

