/**
 * Canonical Data Contracts matching backend `contracts/models.py` and `schema.sql`.
 * All time coordinates use integer minutes from `horizon_start` unless noted as ISO-8601.
 */

export type SolverStatus =
  | 'OPTIMAL'
  | 'FEASIBLE'
  | 'INFEASIBLE'
  | 'UNKNOWN'
  | 'VALIDATION_FAILED'
  | 'SOLVER_ERROR'
  | 'BASELINE_EDD';

export type RuleStatus =
  | 'approved'
  | 'pending_review'
  | 'conflict'
  | 'expired'
  | 'rejected';

export type NavSection =
  | 'overview'
  | 'comparison'
  | 'knowledge'
  | 'intake'
  | 'rules'
  | 'release';

export type UserRole = 'Planner' | 'Supervisor' | 'Approver';

export interface UserSession {
  user_id: string;
  name: string;
  email: string;
  role: UserRole;
  avatar_url: string;
  organization: string;
}

export interface UserPreferences {
  time_format: '24h' | '12h';
  currency: 'USD' | 'EUR';
  show_baseline_ghosts: boolean;
  default_horizon_days: 2 | 3 | 5;
}

export interface BusinessProfile {
  site_name: string;
  industry_type: string;
  planning_horizon_days: number;
  shift_window: string;
  most_costly_error: string;
  primary_kpi: 'min_tardiness' | 'min_cost' | 'balanced';
  late_penalty_per_hour_usd: number;
  overtime_multiplier: number;
}

export interface AssistantAction {
  id: string;
  label: string;
  action_type:
  | 'apply_overtime'
  | 'open_rules'
  | 'open_comparison'
  | 'open_knowledge'
  | 'open_overview'
  | 'open_intake'
  | 'run_nl_plan';
  payload?: string;
}

export interface AssistantMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  timestamp: string;
  evidence_refs?: string[];
  clarification_card?: {
    title: string;
    question: string;
    options: string[];
    resolved_answer?: string;
  };
  suggested_actions?: AssistantAction[];
}

export interface Machine {
  machine_id: string;
  name: string;
  machine_type: string;
  shift_start_min: number; // e.g. 540 for 09:00 daily, or horizon-relative shift windows
  shift_end_min: number;   // e.g. 1020 for 17:00
  hourly_rate_usd?: number;
  daily_shifts: Array<{ start_min: number; end_min: number }>;
  notes?: string;
}

export interface Operation {
  op_id: string;
  job_id: string;
  sequence: number;
  name: string;
  required_machine_type: string;
  eligible_machines: string[];
  processing_times: Record<string, number>; // machine_id -> duration in minutes
  predecessor_op_ids: string[];
  setup_family?: string;
  setup_minutes?: number;
}

export interface Job {
  job_id: string;
  customer: string;
  part_name: string;
  quantity: number;
  release_min: number; // earliest start in minutes from horizon start
  due_min: number;     // due time in minutes from horizon start
  priority_weight: number;
  hard_deadline?: boolean;
  operations: Operation[];
}

export interface Disruption {
  disruption_id: string;
  machine_id: string;
  kind: 'maintenance' | 'breakdown' | 'material_delay' | 'rush_order';
  start_min: number;
  end_min: number;
  reason: string;
  ticket_ref?: string;
  owner?: string;
}

export interface AssumptionRecord {
  id: string;
  field: string;
  applied_default: string;
  reason: string;
  accepted: boolean;
}

export interface FollowUpQuestion {
  id: string;
  severity: 'blocking' | 'advisory';
  prompt: string;
  context: string;
  options?: string[];
  answer?: string;
  answered: boolean;
}

export interface QualityCheckResult {
  issues: Array<{ id: string; severity: 'error' | 'warning'; message: string; job_id?: string }>;
  assumptions: AssumptionRecord[];
  follow_up_questions: FollowUpQuestion[];
  unclear_items: Array<{ id: string; raw_text: string; reason: string }>;
}

export interface ColumnMapping {
  source_header: string;
  target_field: string;
  confidence: number;
  source_evidence: string;
  sample_values: string[];
}

export interface EntityMetricEntry {
  key: string;
  label: string;
  value: number;
  kind: 'positive' | 'issue' | 'neutral' | 'total';
}

export interface CompanyMetric {
  company: string;
  total_units: number;
  shipped_units: number;
  damaged_units: number;
  pending_units: number;
  item_label?: string;
  metrics?: EntityMetricEntry[];
}

export interface Extraction {
  source_kind: 'text' | 'csv' | 'excel' | 'pdf' | 'chat';
  raw_preview: string;
  extracted_at: string;
  jobs: Job[];
  disruptions: Disruption[];
  custom_machines?: Machine[];
  company_metrics?: CompanyMetric[];
  column_mappings?: ColumnMapping[];
  quality_check: QualityCheckResult;
}

export interface SnapshotPayload {
  snapshot_id: string;
  site_name: string;
  horizon_start_iso: string;
  horizon_minutes: number;
  timezone: string;
  machines: Machine[];
  jobs: Job[];
  disruptions: Disruption[];
  assumptions: AssumptionRecord[];
  approved_rule_ids: string[];
  created_at_iso: string;
  source_kind?: 'demo' | 'csv' | 'excel' | 'pdf' | 'text' | 'chat';
  source_label?: string;
  company_metrics?: CompanyMetric[];
}

export interface ObjectiveWeights {
  tardiness_weight: number;
  overtime_weight: number;
  churn_weight: number;
  objective_order: Array<'tardiness' | 'overtime' | 'churn'>;
}

export interface RunSpec {
  snapshot_id: string;
  scenario_id: string;
  allow_overtime: boolean;
  overtime_minutes_per_day: number;
  enforce_hard_deadlines: boolean;
  weights: ObjectiveWeights;
  time_limit_sec: number;
  frozen_before_min?: number;
}

export interface ScheduledOp {
  op_id: string;
  job_id: string;
  op_name: string;
  machine_id: string;
  start_min: number;
  end_min: number;
  duration_min: number;
  setup_min: number;
  due_min: number;
  tardiness_min: number;
  rule_provenance_ids: string[];
}

export interface CheckerAuditItem {
  invariant: string;
  label: string;
  passed: boolean;
  details: string;
  checked_count: number;
}

export interface RunResult {
  run_id: string;
  scenario_id: string;
  snapshot_id: string;
  status: SolverStatus;
  solver_engine: string;
  solve_time_ms: number;
  first_feasible_ms: number;
  lower_bound_tardiness: number;
  relative_gap_pct: number;
  total_tardiness_min: number;
  weighted_tardiness: number;
  overtime_min: number;
  makespan_min: number;
  on_time_jobs: number;
  total_jobs: number;
  utilization_pct: number;
  churn_ops_count: number;
  scheduled_ops: ScheduledOp[];
  violations: string[];
  checker_audit: CheckerAuditItem[];
  created_at_iso: string;
}

export interface ExplanationReport {
  summary: string;
  key_drivers: string[];
  tradeoffs: string[];
  changed_jobs: Array<{
    job_id: string;
    delta_finish_min: number;
    delta_tardiness_min: number;
    reason: string;
  }>;
}

export interface Scenario {
  scenario_id: string;
  name: string;
  subtitle: string;
  snapshot_id: string;
  is_baseline?: boolean;
  is_released?: boolean;
  spec: RunSpec;
  result: RunResult;
  explanation?: ExplanationReport;
}

export interface OperatingRule {
  rule_id: string;
  title: string;
  rule_text: string;
  structured_interpretation: string;
  source_document: string;
  affected_resources: string[];
  owner_name: string;
  owner_role: string;
  effective_from: string;
  effective_to: string;
  version: number;
  status: RuleStatus;
  conflict_note?: string;
}

export interface ReleaseRecord {
  release_id: string;
  schedule_version: number;
  scenario_id: string;
  scenario_name: string;
  snapshot_id: string;
  run_id: string;
  approved_by: string;
  approver_role: string;
  released_at_iso: string;
  total_tardiness_min: number;
  on_time_pct: number;
  notes: string;
}

export interface BackendConfig {
  mode: 'demo' | 'live';
  baseUrl: string;
  apiKeyHeader?: string;
  lastHealthCheck?: {
    ok: boolean;
    message: string;
    checkedAt: string;
  };
}

/**
 * Deterministic canonical JSON serialization + SHA-256 hash matching:
 * hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
 */
function sortObjectKeys(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map(sortObjectKeys);
  }
  if (value !== null && typeof value === 'object') {
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      sorted[key] = sortObjectKeys((value as Record<string, unknown>)[key]);
    }
    return sorted;
  }
  return value;
}

export async function computeSnapshotHash(
  payload: Omit<SnapshotPayload, 'snapshot_id'>
): Promise<string> {
  const canonicalJson = JSON.stringify(sortObjectKeys(payload));
  if (typeof crypto !== 'undefined' && crypto.subtle) {
    const encoded = new TextEncoder().encode(canonicalJson);
    const digest = await crypto.subtle.digest('SHA-256', encoded);
    return Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
  }
  // Fallback FNV-based deterministic 64-hex digest if WebCrypto unavailable
  let h1 = 0x811c9dc5;
  let h2 = 0xdeadbeef;
  for (let i = 0; i < canonicalJson.length; i++) {
    const ch = canonicalJson.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 0x01000193);
    h2 = Math.imul(h2 ^ ch, 0x85ebca6b);
  }
  return (
    (h1 >>> 0).toString(16).padStart(8, '0') +
    (h2 >>> 0).toString(16).padStart(8, '0')
  ).repeat(4);
}
