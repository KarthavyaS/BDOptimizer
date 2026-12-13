import { useEffect, useState } from 'react';
import { KnowledgeGraphView } from '../components/KnowledgeGraphView';
import type { BackendConfig, OperatingRule, SnapshotPayload } from '../contracts/models';
import { apiClient, getSelectedBusinessId } from '../services/api';

export interface KnowledgeGraphPageProps {
  snapshot: SnapshotPayload;
  rules: OperatingRule[];
  isDark: boolean;
  backendConfig: BackendConfig;
  onUpdateRuleStatus: (
    ruleId: string,
    status: OperatingRule['status'],
    note?: string
  ) => void;
  onNavigateToSchedule?: () => void;
}

export default function KnowledgeGraphPage(props: KnowledgeGraphPageProps) {
  const [liveGraph, setLiveGraph] = useState<Record<string, unknown> | null>(null);
  const [liveStatus, setLiveStatus] = useState<'idle' | 'loading' | 'loaded' | 'empty' | 'error'>('idle');
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    if (props.backendConfig.mode !== 'live') {
      setLiveStatus('idle');
      setLiveGraph(null);
      return;
    }

    const businessId = getSelectedBusinessId();
    if (!businessId) {
      setLiveStatus('empty');
      setLiveGraph(null);
      return;
    }

    let cancelled = false;
    setLiveStatus('loading');
    apiClient.fetchKnowledgeGraph(props.backendConfig, businessId)
      .then((response) => {
        if (cancelled) return;
        const graph = (response.graph as Record<string, unknown> | undefined) ?? response;
        const entities = graph.entities as unknown[] | undefined;
        const relationships = graph.relationships as unknown[] | undefined;
        setLiveGraph(response);
        setLiveStatus(entities?.length || relationships?.length ? 'loaded' : 'empty');
      })
      .catch(() => {
        if (cancelled) return;
        setLiveStatus('error');
        setLiveGraph(null);
      });

    return () => {
      cancelled = true;
    };
  }, [props.backendConfig, props.backendConfig.mode, refreshKey]);

  return (
    <KnowledgeGraphView
      {...props}
      liveGraph={liveGraph}
      liveStatus={liveStatus}
      onRefreshLiveGraph={() => setRefreshKey((key) => key + 1)}
    />
  );
}
