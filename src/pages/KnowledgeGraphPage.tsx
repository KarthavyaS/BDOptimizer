import { KnowledgeGraphView } from '../components/KnowledgeGraphView';
import type { OperatingRule, SnapshotPayload } from '../contracts/models';

export interface KnowledgeGraphPageProps {
  snapshot: SnapshotPayload;
  rules: OperatingRule[];
  isDark: boolean;
  onUpdateRuleStatus: (
    ruleId: string,
    status: OperatingRule['status'],
    note?: string
  ) => void;
  onNavigateToSchedule?: () => void;
}

export default function KnowledgeGraphPage(props: KnowledgeGraphPageProps) {
  return <KnowledgeGraphView {...props} />;
}
