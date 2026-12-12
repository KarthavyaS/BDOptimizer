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

const DEFAULT_BASE_URL =
  (import.meta.env?.VITE_API_BASE_URL as string | undefined) || 'http://localhost:8000';

export const initialBackendConfig: BackendConfig = {
  mode: import.meta.env?.VITE_API_BASE_URL ? 'live' : 'demo',
  baseUrl: DEFAULT_BASE_URL,
};

async function liveFetch<T>(
  config: BackendConfig,
  path: string,
  options?: RequestInit
): Promise<T> {
  const url = `${config.baseUrl.replace(/\/$/, '')}${path}`;
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(config.apiKeyHeader ? { Authorization: `Bearer ${config.apiKeyHeader}` } : {}),
  };
  const response = await fetch(url, {
    ...options,
    headers: {
      ...headers,
      ...(options?.headers as Record<string, string> | undefined),
    },
  });
  if (!response.ok) {
    const text = await response.text().catch(() => '');
    throw new Error(`Backend API ${response.status}: ${text || response.statusText}`);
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

  async extractIntake(
    config: BackendConfig,
    rawText: string,
    sourceKind: 'text' | 'csv' | 'excel' | 'chat',
    machines: Machine[]
  ): Promise<Extraction> {
    if (config.mode === 'live') {
      return liveFetch<Extraction>(config, '/extract', {
        method: 'POST',
        body: JSON.stringify({
          text: rawText,
          source_kind: sourceKind,
          today: new Date().toISOString().slice(0, 10),
        }),
      });
    }
    await new Promise((r) => setTimeout(r, 220));
    return parseMessyIntake(rawText, sourceKind, machines);
  },

  async buildSnapshot(
    config: BackendConfig,
    payloadWithoutId: Omit<SnapshotPayload, 'snapshot_id'>
  ): Promise<SnapshotPayload> {
    if (config.mode === 'live') {
      return liveFetch<SnapshotPayload>(config, '/snapshots', {
        method: 'POST',
        body: JSON.stringify(payloadWithoutId),
      });
    }
    const snapshot_id = await computeSnapshotHash(payloadWithoutId);
    return {
      ...payloadWithoutId,
      snapshot_id,
    };
  },

  async runScenario(
    config: BackendConfig,
    snapshot: SnapshotPayload,
    spec: RunSpec,
    mode: 'edd_baseline' | 'optimized',
    referenceResult?: RunResult
  ): Promise<{ scenarioId: string; result: RunResult; explanation?: ExplanationReport }> {
    if (config.mode === 'live') {
      const created = await liveFetch<{ scenario_id: string }>(config, '/scenarios', {
        method: 'POST',
        body: JSON.stringify({ snapshot_id: snapshot.snapshot_id, spec }),
      });
      const run = await liveFetch<RunResult>(config, '/runs', {
        method: 'POST',
        body: JSON.stringify({
          scenario_id: created.scenario_id,
          spec,
          idempotency_key: `${created.scenario_id}-${Date.now()}`,
        }),
      });
      let explanation: ExplanationReport | undefined;
      if (referenceResult) {
        explanation = await liveFetch<ExplanationReport>(config, '/runs/explain', {
          method: 'POST',
          body: JSON.stringify({ result: run, previous: referenceResult }),
        });
      }
      return { scenarioId: created.scenario_id, result: run, explanation };
    }

    await new Promise((r) => setTimeout(r, 280));
    const result = runClientSolver(
      snapshot,
      spec,
      mode,
      referenceResult?.scheduled_ops
    );
    const explanation = referenceResult
      ? buildExplanation(result, referenceResult)
      : undefined;
    return {
      scenarioId: spec.scenario_id,
      result,
      explanation,
    };
  },

  async explainComparison(
    config: BackendConfig,
    current: RunResult,
    previous: RunResult
  ): Promise<ExplanationReport> {
    if (config.mode === 'live') {
      return liveFetch<ExplanationReport>(config, '/runs/explain', {
        method: 'POST',
        body: JSON.stringify({ result: current, previous }),
      });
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
    if (config.mode === 'live') {
      return liveFetch<ReleaseRecord>(config, '/releases', {
        method: 'POST',
        body: JSON.stringify({
          scenario_id: payload.scenario.scenario_id,
          run_id: payload.scenario.result.run_id,
          expected_schedule_version: payload.expected_schedule_version,
          approved_by: payload.approved_by,
          notes: payload.notes,
        }),
      });
    }
    await new Promise((r) => setTimeout(r, 200));
    const nextVersion = payload.expected_schedule_version + 1;
    const onTimePct = Math.round(
      (payload.scenario.result.on_time_jobs / Math.max(1, payload.scenario.result.total_jobs)) * 100
    );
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
      return liveFetch<OperatingRule[]>(config, '/rules');
    }
    return fallbackRules;
  },
};
