import { OverviewDashboard } from '../components/OverviewDashboard';
import type { BusinessProfile, OperatingRule, Scenario, SnapshotPayload } from '../contracts/models';

export interface OverviewPageProps {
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

export default function OverviewPage(props: OverviewPageProps) {
  return <OverviewDashboard {...props} />;
}
