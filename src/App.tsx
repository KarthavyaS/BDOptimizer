import { useEffect, useState } from 'react';
import {
  AssistantAction,
  BackendConfig,
  BusinessProfile,
  Extraction,
  NavSection,
  ObjectiveWeights,
  OperatingRule,
  ReleaseRecord,
  Scenario,
  SnapshotPayload,
  UserPreferences,
  UserSession,
} from './contracts/models';
import {
  buildDemoSnapshot,
  buildInitialScenarios,
  DEMO_DISRUPTIONS_PRESS_OUTAGE,
  DEMO_RULES,
  INITIAL_RELEASES,
  PLANNER_AVATAR_URL,
} from './data/demoFactory';
import { apiClient, initialBackendConfig } from './services/api';
import {
  DAY_MINUTES,
  interpretNaturalLanguageRequest,
  looksLikeScenarioDatasetPrompt,
  parseConversationalScenario,
  runClientSolver,
} from './utils/schedulingEngine';
import { Sidebar } from './components/Sidebar';
import { TopBar } from './components/TopBar';
import OverviewPage from './pages/OverviewPage';
import ScenarioComparisonPage from './pages/ScenarioComparisonPage';
import KnowledgeGraphPage from './pages/KnowledgeGraphPage';
import DataIntakePage from './pages/DataIntakePage';
import RulesAndCheckerPage from './pages/RulesAndCheckerPage';
import ReleaseHistoryPage from './pages/ReleaseHistoryPage';
import LandingPage from './pages/LandingPage';
import AuthPage from './pages/AuthPage';
import { PlanningAssistantDrawer } from './components/PlanningAssistantDrawer';
import { WorkspaceAuthModal } from './components/WorkspaceAuthModal';

type AppView = 'landing' | 'auth' | 'workspace';

export default function App() {
  const [appView, setAppView] = useState<AppView>('landing');
  const [authInitialTab, setAuthInitialTab] = useState<'signin' | 'register'>('signin');
  const [activeNav, setActiveNav] = useState<NavSection>('intake');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [isDark, setIsDark] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return localStorage.getItem('bdoptimizer-theme') === 'dark';
  });

  const [backendConfig] = useState<BackendConfig>(initialBackendConfig);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);

  const [session, setSession] = useState<UserSession>({
    user_id: 'usr-elena',
    name: 'Elena Rostova',
    email: 'elena.rostova@albrightmfg.com',
    role: 'Planner',
    avatar_url: PLANNER_AVATAR_URL,
    organization: 'Albright Precision · Site 01',
  });

  const [preferences, setPreferences] = useState<UserPreferences>({
    time_format: '24h',
    currency: 'USD',
    show_baseline_ghosts: false,
    default_horizon_days: 5,
  });

  const [businessProfile, setBusinessProfile] = useState<BusinessProfile>({
    site_name: 'Albright Precision · Site 01',
    industry_type: 'Discrete Precision Machining',
    planning_horizon_days: 5,
    shift_window: 'Mon–Fri 08:00–17:00 (+2h OT option)',
    most_costly_error: 'Missed Aerospace SLA deadlines or unbooked die repair outages',
    primary_kpi: 'min_tardiness',
    late_penalty_per_hour_usd: 180,
    overtime_multiplier: 1.5,
  });

  const [snapshot, setSnapshot] = useState<SnapshotPayload>(() =>
    buildDemoSnapshot(DEMO_DISRUPTIONS_PRESS_OUTAGE)
  );
  const [scenarios, setScenarios] = useState<Scenario[]>(() =>
    buildInitialScenarios()
  );
  const [activeScenarioId, setActiveScenarioId] = useState<string>(
    'scen-opt-tardiness'
  );
  const [rules, setRules] = useState<OperatingRule[]>(DEMO_RULES);
  const [releases, setReleases] = useState<ReleaseRecord[]>(INITIAL_RELEASES);
  const [latestExtraction, setLatestExtraction] = useState<Extraction | null>(null);

  const [isSolving, setIsSolving] = useState(false);
  const [isPublishing, setIsPublishing] = useState(false);
  const [hasSimulatedChanges, setHasSimulatedChanges] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    if (isDark) {
      root.classList.add('dark');
      localStorage.setItem('bdoptimizer-theme', 'dark');
    } else {
      root.classList.remove('dark');
      localStorage.setItem('bdoptimizer-theme', 'light');
    }
  }, [isDark]);

  const activeScenario =
    scenarios.find((s) => s.scenario_id === activeScenarioId) ?? scenarios[0];

  const unresolvedQuestionsCount =
    latestExtraction?.quality_check.follow_up_questions.filter(
      (q) => q.severity === 'blocking' && !q.answered
    ).length ?? 0;

  const conflictRulesCount = rules.filter((r) => r.status === 'conflict').length;

  const showNotice = (msg: string) => {
    setNotice(msg);
  };

  const recomputeScenariosForSnapshot = async (
    nextSnapshot: SnapshotPayload,
    label: string
  ) => {
    setIsSolving(true);
    try {
      const baselineScen = scenarios.find((s) => s.is_baseline) ?? scenarios[1];
      const baseRun = await apiClient.runScenario(
        backendConfig,
        nextSnapshot,
        { ...baselineScen.spec, snapshot_id: nextSnapshot.snapshot_id },
        'edd_baseline'
      );

      const updated: Scenario[] = [];
      for (const sc of scenarios) {
        if (sc.is_baseline) {
          updated.push({
            ...sc,
            snapshot_id: nextSnapshot.snapshot_id,
            spec: { ...sc.spec, snapshot_id: nextSnapshot.snapshot_id },
            result: baseRun.result,
          });
        } else {
          const solved = await apiClient.runScenario(
            backendConfig,
            nextSnapshot,
            { ...sc.spec, snapshot_id: nextSnapshot.snapshot_id },
            'optimized',
            baseRun.result
          );
          updated.push({
            ...sc,
            snapshot_id: nextSnapshot.snapshot_id,
            spec: { ...sc.spec, snapshot_id: nextSnapshot.snapshot_id },
            result: solved.result,
            explanation: solved.explanation,
          });
        }
      }
      setSnapshot(nextSnapshot);
      setScenarios(updated);
      showNotice(label);
    } finally {
      setIsSolving(false);
    }
  };

  const handleRunActiveSolve = async () => {
    setIsSolving(true);
    try {
      const baseline = scenarios.find((s) => s.is_baseline);
      const mode = activeScenario.is_baseline ? 'edd_baseline' : 'optimized';
      const solved = await apiClient.runScenario(
        backendConfig,
        snapshot,
        activeScenario.spec,
        mode,
        baseline?.result
      );
      setScenarios((prev) =>
        prev.map((s) =>
          s.scenario_id === activeScenario.scenario_id
            ? {
                ...s,
                result: solved.result,
                explanation: solved.explanation ?? s.explanation,
              }
            : s
        )
      );
      showNotice(
        `Solved "${activeScenario.name}": ${solved.result.total_tardiness_min}m tardiness, ${solved.result.violations.length} violations.`
      );
    } finally {
      setIsSolving(false);
    }
  };

  const handleSimulateOutage = async () => {
    const breakdownId = `DIS-SIM-${Date.now().toString(36).slice(-4)}`;
    const nextSnapshot: SnapshotPayload = {
      ...snapshot,
      disruptions: [
        ...snapshot.disruptions,
        {
          disruption_id: breakdownId,
          machine_id: 'M-01',
          kind: 'breakdown',
          start_min: DAY_MINUTES + 60, // Tue 09:00
          end_min: DAY_MINUTES + 300, // Tue 13:00
          reason: 'Simulated CNC Mill Alpha spindle thermal trip (4h)',
          ticket_ref: '#SIM-CNC1',
          owner: 'Marcus Vance',
        },
      ],
    };
    setHasSimulatedChanges(true);
    await recomputeScenariosForSnapshot(
      nextSnapshot,
      'Simulated 4h CNC Mill Alpha outage on Tuesday and re-verified all scenarios.'
    );
  };

  const handleSimulateRushJob = async () => {
    const rushId = `J-RUSH-${snapshot.jobs.length + 1}`;
    const nextSnapshot: SnapshotPayload = {
      ...snapshot,
      jobs: [
        ...snapshot.jobs,
        {
          job_id: rushId,
          customer: 'Vanguard Aero (Rush)',
          part_name: 'Emergency Servo Housing',
          quantity: 100,
          release_min: DAY_MINUTES, // Tue 08:00
          due_min: 2 * DAY_MINUTES + 420, // Wed 15:00
          priority_weight: 3.5,
          hard_deadline: false,
          operations: [
            {
              op_id: `${rushId}-OP1`,
              job_id: rushId,
              sequence: 1,
              name: 'Laser Blank',
              required_machine_type: 'Laser',
              eligible_machines: ['M-04'],
              processing_times: { 'M-04': 90 },
              predecessor_op_ids: [],
            },
            {
              op_id: `${rushId}-OP2`,
              job_id: rushId,
              sequence: 2,
              name: 'CNC Finish',
              required_machine_type: 'CNC Mill',
              eligible_machines: ['M-02', 'M-01'],
              processing_times: { 'M-02': 150, 'M-01': 120 },
              predecessor_op_ids: [`${rushId}-OP1`],
            },
            {
              op_id: `${rushId}-OP3`,
              job_id: rushId,
              sequence: 3,
              name: 'Multi-Tap',
              required_machine_type: 'Drill',
              eligible_machines: ['M-05'],
              processing_times: { 'M-05': 60 },
              predecessor_op_ids: [`${rushId}-OP2`],
            },
          ],
        },
      ],
    };
    setHasSimulatedChanges(true);
    await recomputeScenariosForSnapshot(
      nextSnapshot,
      `Injected rush order ${rushId} and re-solved production schedule.`
    );
  };

  const handleResetSimulation = () => {
    setSnapshot(buildDemoSnapshot(DEMO_DISRUPTIONS_PRESS_OUTAGE));
    setScenarios(buildInitialScenarios());
    setActiveScenarioId('scen-opt-tardiness');
    setHasSimulatedChanges(false);
    showNotice('Restored verified baseline snapshot and initial scenarios.');
  };

  const handleCreateScenario = async (params: {
    name: string;
    allowOvertime: boolean;
    enforceHardDeadlines: boolean;
    weights: ObjectiveWeights;
  }) => {
    setIsSolving(true);
    try {
      const scenarioId = `scen-${Date.now().toString(36)}`;
      const spec = {
        snapshot_id: snapshot.snapshot_id,
        scenario_id: scenarioId,
        allow_overtime: params.allowOvertime,
        overtime_minutes_per_day: params.allowOvertime ? 120 : 0,
        enforce_hard_deadlines: params.enforceHardDeadlines,
        weights: params.weights,
        time_limit_sec: 60,
      };
      const baseline = scenarios.find((s) => s.is_baseline);
      const solved = await apiClient.runScenario(
        backendConfig,
        snapshot,
        spec,
        'optimized',
        baseline?.result
      );
      const newScenario: Scenario = {
        scenario_id: scenarioId,
        name: params.name,
        subtitle: params.allowOvertime
          ? 'Custom weights · 2h evening overtime enabled'
          : 'Custom weights · Standard 08:00–17:00 shifts',
        snapshot_id: snapshot.snapshot_id,
        spec,
        result: solved.result,
        explanation: solved.explanation,
      };
      setScenarios((prev) => [...prev, newScenario]);
      setActiveScenarioId(scenarioId);
      showNotice(`Created and verified scenario "${params.name}".`);
    } finally {
      setIsSolving(false);
    }
  };

  const handleApplySnapshotFromIntake = async (
    nextSnapshot: SnapshotPayload,
    navigateTo?: NavSection
  ) => {
    setHasSimulatedChanges(true);
    await recomputeScenariosForSnapshot(
      nextSnapshot,
      `Loaded intake snapshot ${nextSnapshot.snapshot_id.slice(0, 12)}… (${nextSnapshot.jobs.length} orders) into scheduler & knowledge graph.`
    );
    if (navigateTo) {
      setActiveNav(navigateTo);
    }
  };

  const handleUpdateRuleStatus = (
    ruleId: string,
    status: OperatingRule['status'],
    note?: string
  ) => {
    setRules((prev) =>
      prev.map((r) =>
        r.rule_id === ruleId
          ? {
              ...r,
              status,
              version: r.version + 1,
              conflict_note: note ?? r.conflict_note,
            }
          : r
      )
    );
    if (status === 'approved') {
      showNotice(`Rule ${ruleId} approved and version incremented.`);
    } else if (status === 'rejected') {
      showNotice(`Rule ${ruleId} rejected and version incremented.`);
    }
  };

  const handleAddRule = (rule: OperatingRule) => {
    setRules((prev) => [rule, ...prev]);
    showNotice(`Added operating rule ${rule.rule_id} for review.`);
  };

  const handlePublishRelease = async (scenario: Scenario, notes: string) => {
    setIsPublishing(true);
    try {
      const currentVersion = releases[0]?.schedule_version ?? 14;
      const record = await apiClient.publishRelease(backendConfig, {
        scenario,
        expected_schedule_version: currentVersion,
        approved_by: session.name,
        approver_role: session.role,
        notes,
      });
      setReleases((prev) => [record, ...prev]);
      setScenarios((prev) =>
        prev.map((s) => ({
          ...s,
          is_released: s.scenario_id === scenario.scenario_id,
        }))
      );
      showNotice(
        `Published ${record.release_id} (Schedule v${record.schedule_version}) to shop floor.`
      );
    } finally {
      setIsPublishing(false);
    }
  };

  const handleGenerateFromText = async (prompt: string): Promise<string | null> => {
    const parsed = parseConversationalScenario(prompt, snapshot.machines);
    if (parsed.extraction.jobs.length === 0) {
      return null;
    }
    const nextPayload = await apiClient.buildSnapshot(backendConfig, {
      site_name: snapshot.site_name,
      horizon_start_iso: snapshot.horizon_start_iso,
      horizon_minutes: snapshot.horizon_minutes,
      timezone: snapshot.timezone,
      machines: snapshot.machines,
      jobs: parsed.extraction.jobs,
      disruptions: parsed.extraction.disruptions,
      assumptions: parsed.extraction.quality_check.assumptions,
      approved_rule_ids: snapshot.approved_rule_ids,
      created_at_iso: new Date().toISOString(),
      source_kind: 'chat',
      source_label: 'Prompt Studio Text',
      company_metrics: parsed.companyMetrics,
    });
    setHasSimulatedChanges(true);
    await recomputeScenariosForSnapshot(
      nextPayload,
      `Generated schedule & knowledge graph from text prompt (${parsed.extraction.jobs.length} orders).`
    );
    return parsed.replySummary;
  };

  const handleNaturalLanguagePlan = async (prompt: string) => {
    if (looksLikeScenarioDatasetPrompt(prompt)) {
      const summary = await handleGenerateFromText(prompt);
      if (summary) return;
    }
    const parsed = interpretNaturalLanguageRequest(prompt);
    await handleCreateScenario({
      name: parsed.scenarioName,
      allowOvertime: parsed.allowOvertime,
      enforceHardDeadlines: parsed.enforceHardDeadlines,
      weights: parsed.weights,
    });
    showNotice(`Translated request (${parsed.interpretationSummary}) and verified schedule.`);
  };

  const handleAssistantAction = async (action: AssistantAction) => {
    if (action.action_type === 'open_overview') {
      setActiveNav('overview');
      setAssistantOpen(false);
    } else if (action.action_type === 'open_intake') {
      setActiveNav('intake');
      setAssistantOpen(false);
    } else if (action.action_type === 'open_comparison') {
      setActiveNav('comparison');
      setAssistantOpen(false);
    } else if (action.action_type === 'open_knowledge') {
      setActiveNav('knowledge');
      setAssistantOpen(false);
    } else if (action.action_type === 'open_rules') {
      setActiveNav('rules');
      setAssistantOpen(false);
    } else if (action.action_type === 'apply_overtime') {
      setActiveScenarioId('scen-overtime-relief');
      setActiveNav('overview');
      setAssistantOpen(false);
      showNotice('Switched active view to Overtime Relief (+2h Window) scenario.');
    }
  };

  const handleAuthenticated = (nextSession: UserSession) => {
    setSession(nextSession);
    setBusinessProfile((prev) => ({ ...prev, site_name: nextSession.organization }));
    setSnapshot((prev) => ({ ...prev, site_name: nextSession.organization }));
    setActiveNav('overview');
    setAppView('workspace');
  };

  const openAuth = (tab: 'signin' | 'register' = 'signin') => {
    setAuthInitialTab(tab);
    setAppView('auth');
  };

  // Ensure activeScenario has up-to-date verification audit even if snapshot mutated
  const verifiedActive =
    activeScenario.result.checker_audit.length > 0
      ? activeScenario
      : {
          ...activeScenario,
          result: runClientSolver(snapshot, activeScenario.spec, 'optimized'),
        };

  const currencySymbol = preferences.currency === 'EUR' ? '€' : '$';

  if (appView === 'landing') {
    return (
      <LandingPage
        onNavigateAuth={(tab) => openAuth(tab ?? 'signin')}
        onEnterDemoWorkspace={() => {
          setActiveNav('overview');
          setAppView('workspace');
        }}
        isDark={isDark}
        onToggleTheme={() => setIsDark((d) => !d)}
      />
    );
  }

  if (appView === 'auth') {
    return (
      <AuthPage
        initialTab={authInitialTab}
        onBackToLanding={() => setAppView('landing')}
        onAuthenticated={handleAuthenticated}
        isDark={isDark}
        onToggleTheme={() => setIsDark((d) => !d)}
      />
    );
  }

  return (
    <div className="min-h-screen w-full max-w-full overflow-x-hidden flex bg-[#F7F8FA] dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <Sidebar
        activeNav={activeNav}
        onSelectNav={setActiveNav}
        unresolvedQuestionsCount={unresolvedQuestionsCount}
        conflictRulesCount={conflictRulesCount}
        onOpenAssistant={() => setAssistantOpen(true)}
        onOpenAuthModal={() => setAuthModalOpen(true)}
        session={session}
        isDark={isDark}
        onToggleTheme={() => setIsDark((d) => !d)}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="flex-1 min-w-0 max-w-full overflow-x-hidden flex flex-col">
        <TopBar
          activeNav={activeNav}
          activeScenarioName={verifiedActive.name}
          onOpenMobileNav={() => setMobileNavOpen(true)}
          onRunSolve={handleRunActiveSolve}
          onGoToRelease={() => setActiveNav('release')}
          isSolving={isSolving}
        />

        <main className="flex-1 px-3 sm:px-6 py-4 sm:py-6 max-w-[1440px] w-full min-w-0 mx-auto space-y-5 overflow-x-hidden">
          {notice && (
            <div
              role="status"
              className="flex items-center justify-between gap-4 px-4 py-2.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs text-slate-700 dark:text-slate-200"
            >
              <span>{notice}</span>
              <button
                type="button"
                onClick={() => setNotice(null)}
                className="text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 font-medium"
              >
                Dismiss
              </button>
            </div>
          )}

          {activeNav === 'overview' && (
            <OverviewPage
              snapshot={snapshot}
              scenarios={scenarios}
              activeScenarioId={verifiedActive.scenario_id}
              onSelectScenario={setActiveScenarioId}
              rules={rules}
              onSimulateOutage={handleSimulateOutage}
              onSimulateRushJob={handleSimulateRushJob}
              onResetSimulation={handleResetSimulation}
              onNaturalLanguagePlan={handleNaturalLanguagePlan}
              hasSimulatedChanges={hasSimulatedChanges}
              isDark={isDark}
              isSolving={isSolving}
              businessProfile={businessProfile}
            />
          )}

          {activeNav === 'comparison' && (
            <ScenarioComparisonPage
              snapshot={snapshot}
              scenarios={scenarios}
              businessProfile={businessProfile}
              currencySymbol={currencySymbol}
              onCreateScenario={handleCreateScenario}
              onActivateScenario={(id) => {
                setActiveScenarioId(id);
                setActiveNav('overview');
              }}
              isSolving={isSolving}
            />
          )}

          {activeNav === 'knowledge' && (
            <KnowledgeGraphPage
              snapshot={snapshot}
              rules={rules}
              isDark={isDark}
              backendConfig={backendConfig}
              onUpdateRuleStatus={handleUpdateRuleStatus}
              onNavigateToSchedule={() => setActiveNav('overview')}
            />
          )}

          {activeNav === 'intake' && (
            <DataIntakePage
              machines={snapshot.machines}
              backendConfig={backendConfig}
              currentSnapshot={snapshot}
              activeScenario={verifiedActive}
              rules={rules}
              isDark={isDark}
              businessProfile={businessProfile}
              onUpdateBusinessProfile={setBusinessProfile}
              onApplySnapshot={handleApplySnapshotFromIntake}
              onExtractionChange={setLatestExtraction}
              onNavigate={setActiveNav}
            />
          )}

          {activeNav === 'rules' && (
            <RulesAndCheckerPage
              rules={rules}
              onUpdateRuleStatus={handleUpdateRuleStatus}
              onAddRule={handleAddRule}
              snapshot={snapshot}
              activeScenario={verifiedActive}
              ownerName={session.name}
              ownerRole={session.role}
            />
          )}

          {activeNav === 'release' && (
            <ReleaseHistoryPage
              snapshot={snapshot}
              scenarios={scenarios}
              activeScenario={verifiedActive}
              rules={rules}
              releases={releases}
              onPublishRelease={handlePublishRelease}
              onNavigateToRules={() => setActiveNav('rules')}
              approverName={session.name}
              approverRole={session.role}
              isPublishing={isPublishing}
            />
          )}
        </main>
      </div>

      <PlanningAssistantDrawer
        open={assistantOpen}
        onClose={() => setAssistantOpen(false)}
        snapshot={snapshot}
        activeScenario={verifiedActive}
        baselineScenario={scenarios.find((s) => s.is_baseline)}
        rules={rules}
        businessProfile={businessProfile}
        onTriggerAction={handleAssistantAction}
        onResolveRuleConflict={(ruleId, resolution) =>
          handleUpdateRuleStatus(ruleId, 'approved', resolution)
        }
        onGenerateFromText={handleGenerateFromText}
      />

      <WorkspaceAuthModal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        session={session}
        onUpdateSession={setSession}
        preferences={preferences}
        onUpdatePreferences={setPreferences}
      />
    </div>
  );
}
