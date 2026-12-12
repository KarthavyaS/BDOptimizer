import {
  BackendConfig,
  computeSnapshotHash,
  ExplanationReport,
  Extraction,
  Machine,
  OperatingRule,
  ReleaseRecord,
  RunResult,
  RunSpec,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import {
  buildExplanation,
  parseMessyIntake,
  runClientSolver,
} from '../utils/schedulingEngine';

const API_PREFIX = '/api/v1';
const TOKEN_KEY = 'bdoptimizer_access_token';
const BUSINESS_KEY = 'bdoptimizer_business_id';

const DEFAULT_BASE_URL =
  (import.meta.env?.VITE_API_BASE_URL as string | undefined) || 'http://127.0.0.1:8000';

export const initialBackendConfig: BackendConfig = {
  mode: import.meta.env?.VITE_API_BASE_URL ? 'live' : 'demo',
  baseUrl: DEFAULT_BASE_URL,
};

export function getAccessToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAccessToken(token: string | null): void {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore
  }
}

export function clearAccessToken(): void {
  setAccessToken(null);
}

export function getSelectedBusinessId(): string | null {
  try {
    return sessionStorage.getItem(BUSINESS_KEY);
  } catch {
    return null;
  }
}

export function setSelectedBusinessId(id: string | null): void {
  try {
    if (id) sessionStorage.setItem(BUSINESS_KEY, id);
    else sessionStorage.removeItem(BUSINESS_KEY);
  } catch {
    // ignore
  }
}

function apiUrl(config: BackendConfig, path: string): string {
  const base = config.baseUrl.replace(/\/$/, '');
  if (path === '/health' || path.startsWith('/health?')) {
    return `${base}${path}`;
  }
  return `${base}${API_PREFIX}${path}`;
}

async function liveFetch<T>(
  config: BackendConfig,
  path: string,
  options?: RequestInit
): Promise<T> {
  const url = apiUrl(config, path);
  const token = getAccessToken() || config.apiKeyHeader;
  const headers: Record<string, string> = {
    ...(options?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  const response = await fetch(url, {
    ...options,
    headers: {
      ...headers,
      ...(options?.headers as Record<string, string> | undefined),
    },
  });
  if (response.status === 401) {
    clearAccessToken();
  }
  if (!response.ok) {
    const text = await response.text().catch(() => '');
    throw new Error(`Backend API ${response.status}: ${text || response.statusText}`);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const apiClient = {
  async checkHealth(config: BackendConfig): Promise<{ ok: boolean; message: string }> {
    if (config.mode === 'demo') {
      return { ok: true, message: 'Demo workspace active (local deterministic engine).' };
    }
    try {
      const res = await liveFetch<{ status?: string; version?: string }>(config, '/health');
      return {
        ok: true,
        message: `Connected (${res.status ?? 'ok'}${res.version ? ` · v${res.version}` : ''})`,
      };
    } catch (err) {
      return {
        ok: false,
        message: err instanceof Error ? err.message : 'Unable to reach backend endpoint.',
      };
    }
  },

  async login(config: BackendConfig, email: string, password: string): Promise<string> {
    const res = await liveFetch<{ access_token: string }>(config, '/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    setAccessToken(res.access_token);
    return res.access_token;
  },

  async register(config: BackendConfig, email: string, password: string, orgName: string): Promise<string> {
    const res = await liveFetch<{ access_token: string }>(config, '/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, org_name: orgName }),
    });
    setAccessToken(res.access_token);
    return res.access_token;
  },

  logout(): void {
    clearAccessToken();
    setSelectedBusinessId(null);
  },

  async listBusinesses(config: BackendConfig): Promise<Array<{ id: string; org_id: string; name: string; config: Record<string, unknown> }>> {
    if (config.mode === 'demo') return [];
    return liveFetch(config, '/businesses');
  },

  async createBusiness(config: BackendConfig, name: string, businessConfig: Record<string, unknown> = {}): Promise<{ id: string; org_id: string; name: string; config: Record<string, unknown> }> {
    if (config.mode === 'demo') {
      const id = `biz-${Date.now()}`;
      setSelectedBusinessId(id);
      return { id, org_id: 'demo', name, config: businessConfig };
    }
    const res = await liveFetch<{ id: string; org_id: string; name: string; config: Record<string, unknown> }>(config, '/businesses', {
      method: 'POST',
      body: JSON.stringify({ name, config: businessConfig }),
    });
    setSelectedBusinessId(res.id);
    return res;
  },

  async ensureBusiness(config: BackendConfig, preferredName = 'Default Business'): Promise<string | null> {
    if (config.mode !== 'live') return null;
    const selected = getSelectedBusinessId();
    if (selected) return selected;
    const list = await this.listBusinesses(config);
    if (list.length > 0) {
      setSelectedBusinessId(list[0].id);
      return list[0].id;
    }
    const created = await this.createBusiness(config, preferredName, {});
    return created.id;
  },

  async extractIntake(
    config: BackendConfig,
    rawText: string,
    sourceKind: 'text' | 'csv' | 'excel' | 'chat',
    machines: Machine[]
  ): Promise<Extraction> {
    if (config.mode === 'live') {
      const businessId = getSelectedBusinessId();
      const res = await liveFetch<Record<string, unknown>>(config, '/extract', {
        method: 'POST',
        body: JSON.stringify({
          raw_text: rawText,
          source_kind: sourceKind,
          today: new Date().toISOString().slice(0, 10),
          machines,
          business_id: businessId,
        }),
      });
      const extracted = res as unknown as Extraction;
      if (!extracted.jobs || extracted.jobs.length === 0) {
        return parseMessyIntake(rawText, sourceKind, machines);
      }
      return extracted;
    }
    await new Promise((r) => setTimeout(r, 220));
    return parseMessyIntake(rawText, sourceKind, machines);
  },

  async uploadImport(config: BackendConfig, businessId: string | null, file: File): Promise<{ id: string; business_id?: string | null; filename: string; status: string; row_count: number }> {
    if (config.mode !== 'live') {
      return { id: `imp-${Date.now()}`, business_id: businessId, filename: file.name, status: 'completed', row_count: 0 };
    }
    const form = new FormData();
    if (businessId) form.append('business_id', businessId);
    form.append('file', file);
    return liveFetch(config, '/imports', {
      method: 'POST',
      body: form,
    });
  },

  async buildSnapshot(
    config: BackendConfig,
    payloadWithoutId: Omit<SnapshotPayload, 'snapshot_id'>
  ): Promise<SnapshotPayload> {
    if (config.mode === 'live') {
      const snapshot_id = await computeSnapshotHash(payloadWithoutId);
      return { ...payloadWithoutId, snapshot_id };
    }
    const snapshot_id = await computeSnapshotHash(payloadWithoutId);
    return { ...payloadWithoutId, snapshot_id };
  },

  async runScenario(
    config: BackendConfig,
    snapshot: SnapshotPayload,
    spec: RunSpec,
    mode: 'edd_baseline' | 'optimized',
    referenceResult?: RunResult
  ): Promise<{ scenarioId: string; result: RunResult; explanation?: ExplanationReport }> {
    if (config.mode === 'live') {
      const businessId = getSelectedBusinessId() || undefined;
      const scenario = await liveFetch<{ id: string; name: string; plan: Record<string, unknown> }>(config, '/scenarios', {
        method: 'POST',
        body: JSON.stringify({
          business_id: businessId,
          name: spec.scenario_id,
          plan: { snapshot, spec, mode },
        }),
      });
      const run = await liveFetch<{ id: string; status: string; result?: Record<string, unknown> | null; error?: string | null }>(config, '/optimization/runs', {
        method: 'POST',
        body: JSON.stringify({
          business_id: businessId,
          scenario_id: scenario.id,
          input: { snapshot_id: snapshot.snapshot_id, spec, mode },
        }),
      });

      // Poll until terminal status.
      let polled = run;
      const started = Date.now();
      while (polled.status === 'queued' || polled.status === 'running') {
        if (Date.now() - started > 30000) break;
        await new Promise((r) => setTimeout(r, 300));
        polled = await liveFetch<{ id: string; status: string; result?: Record<string, unknown> | null; error?: string | null }>(config, `/optimization/runs/${run.id}`);
      }

      const result = convertBackendRun(polled, spec, snapshot, mode, referenceResult);
      const explanation = referenceResult ? buildExplanation(result, referenceResult) : undefined;
      return { scenarioId: scenario.id, result, explanation };
    }

    await new Promise((r) => setTimeout(r, 280));
    const result = runClientSolver(snapshot, spec, mode, referenceResult?.scheduled_ops);
    const explanation = referenceResult ? buildExplanation(result, referenceResult) : undefined;
    return { scenarioId: spec.scenario_id, result, explanation };
  },

  async explainComparison(
    config: BackendConfig,
    current: RunResult,
    previous: RunResult
  ): Promise<ExplanationReport> {
    if (config.mode === 'live') {
      return buildExplanation(current, previous);
    }
    return buildExplanation(current, previous);
  },

  async publishRelease(
    config: BackendConfig,
    payload: {
      scenario: Scenario;
      expected_schedule_version: number;
      approved_by: string;
      approver_role: string;
      notes: string;
    }
  ): Promise<ReleaseRecord> {
    const nextVersion = payload.expected_schedule_version + 1;
    const onTimePct = Math.round(
      (payload.scenario.result.on_time_jobs / Math.max(1, payload.scenario.result.total_jobs)) * 100
    );
    if (config.mode === 'live') {
      const businessId = getSelectedBusinessId();
      const res = await liveFetch<Record<string, unknown>>(config, '/releases', {
        method: 'POST',
        body: JSON.stringify({
          business_id: businessId,
          scenario_id: payload.scenario.scenario_id,
          run_id: payload.scenario.result.run_id,
          schedule_version: nextVersion,
          approver: payload.approved_by,
          approver_role: payload.approver_role,
          metrics: {
            total_tardiness_min: payload.scenario.result.total_tardiness_min,
            on_time_pct: onTimePct,
          },
          notes: payload.notes,
        }),
      });
      return {
        release_id: String(res.id ?? `REL-2026-${nextVersion}`),
        schedule_version: Number(res.schedule_version ?? nextVersion),
        scenario_id: String(res.scenario_id ?? payload.scenario.scenario_id),
        scenario_name: payload.scenario.name,
        snapshot_id: payload.scenario.snapshot_id,
        run_id: String(res.run_id ?? payload.scenario.result.run_id),
        approved_by: String(res.approver ?? payload.approved_by),
        approver_role: String(res.approver_role ?? payload.approver_role),
        released_at_iso: String(res.released_at ?? new Date().toISOString()),
        total_tardiness_min: payload.scenario.result.total_tardiness_min,
        on_time_pct: onTimePct,
        notes: payload.notes,
      };
    }
    await new Promise((r) => setTimeout(r, 200));
    return {
      release_id: `REL-2026-${nextVersion}`,
      schedule_version: nextVersion,
      scenario_id: payload.scenario.scenario_id,
      scenario_name: payload.scenario.name,
      snapshot_id: payload.scenario.snapshot_id,
      run_id: payload.scenario.result.run_id,
      approved_by: payload.approved_by,
      approver_role: payload.approver_role,
      released_at_iso: new Date().toISOString(),
      total_tardiness_min: payload.scenario.result.total_tardiness_min,
      on_time_pct: onTimePct,
      notes: payload.notes,
    };
  },

  async fetchRules(
    config: BackendConfig,
    fallbackRules: OperatingRule[]
  ): Promise<OperatingRule[]> {
    if (config.mode === 'live') {
      const businessId = getSelectedBusinessId();
      const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : '';
      const rows = await liveFetch<Array<Record<string, unknown>>>(config, `/rules${qs}`);
      return rows.map(mapBackendRule);
    }
    return fallbackRules;
  },

  async proposeRule(config: BackendConfig, payload: { business_id?: string | null; name: string; description?: string; condition?: Record<string, unknown>; action?: Record<string, unknown> }): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return {};
    return liveFetch(config, '/rules', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async approveRule(config: BackendConfig, ruleId: string): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return {};
    return liveFetch(config, `/rules/${ruleId}/approve`, { method: 'POST' });
  },

  async rejectRule(config: BackendConfig, ruleId: string): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return {};
    return liveFetch(config, `/rules/${ruleId}/reject`, { method: 'POST' });
  },

  async rollbackRule(config: BackendConfig, ruleId: string): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return {};
    return liveFetch(config, `/rules/${ruleId}/rollback`, { method: 'POST' });
  },

  async fetchRuleConflicts(config: BackendConfig, businessId?: string | null): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return { conflicts: [] };
    const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : '';
    return liveFetch(config, `/rules/conflicts${qs}`);
  },

  async fetchReleases(config: BackendConfig, businessId?: string | null): Promise<Array<Record<string, unknown>>> {
    if (config.mode !== 'live') return [];
    const qs = businessId ? `?business_id=${encodeURIComponent(businessId)}` : '';
    return liveFetch(config, `/releases${qs}`);
  },

  async fetchKnowledgeGraph(config: BackendConfig, businessId: string): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return {};
    return liveFetch(config, `/knowledge/graph?business_id=${encodeURIComponent(businessId)}`);
  },

  async fetchUsage(config: BackendConfig): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return {};
    return liveFetch(config, '/usage');
  },

  async fetchScenarios(config: BackendConfig): Promise<Array<{ id: string; name: string; plan: Record<string, unknown> }>> {
    if (config.mode !== 'live') return [];
    return liveFetch(config, '/scenarios');
  },

  async compareScenarios(config: BackendConfig, scenarioIds: string[]): Promise<Record<string, unknown>> {
    if (config.mode !== 'live') return {};
    return liveFetch(config, '/scenarios/compare', {
      method: 'POST',
      body: JSON.stringify({ scenario_ids: scenarioIds }),
    });
  },
};

function mapBackendRule(row: Record<string, unknown>): OperatingRule {
  return {
    rule_id: String(row.id ?? ''),
    title: String(row.name ?? ''),
    rule_text: String(row.description ?? ''),
    structured_interpretation: JSON.stringify(row.condition ?? {}),
    source_document: 'backend',
    affected_resources: [],
    owner_name: 'backend',
    owner_role: 'system',
    effective_from: '',
    effective_to: '',
    version: Number(row.version ?? 1),
    status: (row.status as OperatingRule['status']) ?? 'pending_review',
  };
}

function convertBackendRun(
  run: { id: string; status: string; result?: Record<string, unknown> | null; error?: string | null },
  spec: RunSpec,
  snapshot: SnapshotPayload,
  mode: 'edd_baseline' | 'optimized',
  referenceResult?: RunResult
): RunResult {
  const backendResult = run.result || {};
  // Best-effort conversion. Backend currently returns generic plan/metrics.
  return {
    run_id: run.id,
    scenario_id: spec.scenario_id,
    snapshot_id: snapshot.snapshot_id,
    status: run.status === 'completed' ? (mode === 'edd_baseline' ? 'BASELINE_EDD' : 'FEASIBLE') : 'UNKNOWN',
    solver_engine: 'backend',
    solve_time_ms: 0,
    first_feasible_ms: 0,
    lower_bound_tardiness: 0,
    relative_gap_pct: 0,
    total_tardiness_min: 0,
    weighted_tardiness: 0,
    overtime_min: 0,
    makespan_min: 0,
    on_time_jobs: 0,
    total_jobs: snapshot.jobs.length,
    utilization_pct: 0,
    churn_ops_count: 0,
    scheduled_ops: [],
    violations: run.error ? [run.error] : [],
    checker_audit: [],
    created_at_iso: new Date().toISOString(),
  };
}