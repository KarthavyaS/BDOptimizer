import { DataIntakeView } from '../components/DataIntakeView';
import type {
  BackendConfig,
  BusinessProfile,
  Extraction,
  Machine,
  NavSection,
  OperatingRule,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';

export interface DataIntakePageProps {
  machines: Machine[];
  backendConfig: BackendConfig;
  currentSnapshot: SnapshotPayload;
  activeScenario: Scenario;
  rules: OperatingRule[];
  isDark: boolean;
  businessProfile: BusinessProfile;
  onUpdateBusinessProfile: (profile: BusinessProfile) => void;
  onApplySnapshot: (snapshot: SnapshotPayload, navigateTo?: NavSection) => Promise<void>;
  onExtractionChange: (extraction: Extraction | null) => void;
  onNavigate: (nav: NavSection) => void;
}

export default function DataIntakePage(props: DataIntakePageProps) {
  return <DataIntakeView {...props} />;
}
