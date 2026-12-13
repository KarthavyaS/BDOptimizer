import React, { useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Bot,
  CalendarRange,
  Check,
  CheckCircle2,
  FileSpreadsheet,
  HelpCircle,
  Lock,
  Network,
  Send,
  Sparkles,
  Upload,
  User,
} from 'lucide-react';
import {
  BackendConfig,
  BusinessProfile,
  ColumnMapping,
  CompanyMetric,
  Extraction,
  Machine,
  NavSection,
  OperatingRule,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import { MESSY_INTAKE_PRESETS } from '../data/demoFactory';
import { apiClient } from '../services/api';
import {
  formatDuration,
  formatHorizonMinute,
  getCompanyMetricEntries,
  parseConversationalScenario,
  parseMessyIntake,
} from '../utils/schedulingEngine';
import { EntityGraphCanvas } from './KnowledgeGraphView';

interface DataIntakeViewProps {
  machines: Machine[];
  backendConfig: BackendConfig;
  currentSnapshot: SnapshotPayload;
  activeScenario: Scenario;
  rules: OperatingRule[];
  isDark: boolean;
  businessProfile: BusinessProfile;
  onUpdateBusinessProfile: (next: BusinessProfile) => void;
  onApplySnapshot: (snapshot: SnapshotPayload, navigateTo?: NavSection) => Promise<void>;
  onExtractionChange: (extraction: Extraction | null) => void;
  onNavigate: (nav: NavSection) => void;
}

interface ChatStudioMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  timestamp: string;
  companyMetrics?: CompanyMetric[];
  jobCount?: number;
  disruptionCount?: number;
}

const CANONICAL_FIELDS = [
  { value: 'job_id', label: 'job_id (Order ID)' },
  { value: 'customer', label: 'customer (Company/Customer)' },
  { value: 'part_name', label: 'part_name (Part/Item)' },
  { value: 'quantity', label: 'quantity (Qty)' },
  { value: 'release_date', label: 'release_date (Release)' },
  { value: 'due_date', label: 'due_date (Due Date)' },
  { value: 'priority_weight', label: 'priority_weight (Priority)' },
  { value: 'hard_deadline', label: 'hard_deadline (Hard Deadline)' },
  { value: 'routing_steps', label: 'routing_steps (Routing/Operations)' },
  { value: 'cycle_minutes', label: 'cycle_minutes (Duration)' },
  { value: 'setup_family', label: 'setup_family (Setup Family)' },
  { value: 'machine_id', label: 'machine_id (Machine)' },
  { value: 'unmapped', label: 'Ignore / Unmapped' },
];

const SAMPLE_COMPANY_CSV = `Company,Item,Total,Shipped,Damaged,Due
Company A,Industrial Machines,100,80,20,Wed
Company B,Industrial Machines,100,90,10,Thu`;

const CHAT_EXAMPLES = [
  'There are 2 companies: Company A has 80 machines shipped and remaining 20 are damaged. In Company B 90 machines are shipped and only 10 are damaged.',
  '3 suppliers: Apex shipped 120 motors with 15 damaged, Beacon shipped 60 pumps with 5 faulty, Crest has 40 valves due Thu.',
  'Company Alpha ordered 75 brackets (60 shipped, 15 damaged) and Company Beta ordered 50 housings (45 shipped, 5 damaged).',
];

export const DataIntakeView: React.FC<DataIntakeViewProps> = ({
  machines,
  backendConfig,
  currentSnapshot,
  activeScenario,
  rules,
  isDark,
  businessProfile,
  onUpdateBusinessProfile,
  onApplySnapshot,
  onExtractionChange,
  onNavigate,
}) => {
  const [showQuestionnaire, setShowQuestionnaire] = useState(false);
  const [sourceKind, setSourceKind] = useState<'chat' | 'csv' | 'excel' | 'pdf' | 'text'>('chat');
  const [applyMode, setApplyMode] = useState<'replace' | 'merge'>('replace');
  const [rawInput, setRawInput] = useState(MESSY_INTAKE_PRESETS[0].content);
  const [isExtracting, setIsExtracting] = useState(false);
  const [extraction, setExtraction] = useState<Extraction | null>(null);
  const [mappings, setMappings] = useState<ColumnMapping[]>([]);
  const [isBuildingSnapshot, setIsBuildingSnapshot] = useState(false);
  const [builtHashMessage, setBuiltHashMessage] = useState<string | null>(null);
  const [showInlinePreview, setShowInlinePreview] = useState(
    () =>
      currentSnapshot.source_kind === 'csv' ||
      currentSnapshot.source_kind === 'chat' ||
      currentSnapshot.source_kind === 'text'
  );
  const [uploadedFileName, setUploadedFileName] = useState<string | null>(null);

  // Prompt studio state
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<ChatStudioMessage[]>([
    {
      id: 'chat-welcome',
      sender: 'assistant',
      timestamp: new Date().toTimeString().slice(0, 5),
      text: 'Describe your companies, orders, shipped units, or damaged counts in plain English. I will automatically generate a verified production schedule and an interactive Knowledge Graph.',
    },
  ]);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const compileAndApplyExtraction = async (
    ext: Extraction,
    options: {
      mode?: 'replace' | 'merge';
      sourceKindTag: 'csv' | 'excel' | 'pdf' | 'text' | 'chat';
      sourceLabel?: string;
      navigateTo?: NavSection;
    }
  ) => {
    setIsBuildingSnapshot(true);
    try {
      const effectiveMode = options.mode ?? applyMode;
      const mergedMachines = [...currentSnapshot.machines];
      for (const cm of ext.custom_machines ?? []) {
        if (!mergedMachines.some((m) => m.machine_id === cm.machine_id)) {
          mergedMachines.push(cm);
        }
      }

      const mergedJobs =
        effectiveMode === 'replace' ? [...ext.jobs] : [...currentSnapshot.jobs];
      if (effectiveMode === 'merge') {
        for (const extJob of ext.jobs) {
          if (!mergedJobs.some((j) => j.job_id === extJob.job_id)) {
            mergedJobs.push(extJob);
          }
        }
      }

      const mergedDisruptions =
        effectiveMode === 'replace'
          ? [...ext.disruptions]
          : [...currentSnapshot.disruptions, ...ext.disruptions];

      const mergedAssumptions =
        effectiveMode === 'replace'
          ? [...ext.quality_check.assumptions]
          : [...currentSnapshot.assumptions, ...ext.quality_check.assumptions];

      const nextPayload = await apiClient.buildSnapshot(backendConfig, {
        site_name: currentSnapshot.site_name,
        horizon_start_iso: currentSnapshot.horizon_start_iso,
        horizon_minutes: currentSnapshot.horizon_minutes,
        timezone: currentSnapshot.timezone,
        machines: mergedMachines,
        jobs: mergedJobs,
        disruptions: mergedDisruptions,
        assumptions: mergedAssumptions,
        approved_rule_ids: currentSnapshot.approved_rule_ids,
        created_at_iso: new Date().toISOString(),
        source_kind: options.sourceKindTag,
        source_label: options.sourceLabel,
        company_metrics: ext.company_metrics,
      });

      await onApplySnapshot(nextPayload, options.navigateTo);
      setShowInlinePreview(true);
      setBuiltHashMessage(
        `Snapshot ${nextPayload.snapshot_id.slice(0, 14)}… solved across ${nextPayload.jobs.length} order(s) and ${nextPayload.machines.length} work center(s).`
      );
    } finally {
      setIsBuildingSnapshot(false);
    }
  };

  const runExtract = async (
    textToParse: string,
    kind: 'text' | 'csv' | 'excel' | 'pdf',
    autoApplyIfClean = false,
    fileLabel?: string
  ) => {
    if (!textToParse.trim()) return;
    setIsExtracting(true);
    setBuiltHashMessage(null);
    try {
      const res = await apiClient.extractIntake(
        backendConfig,
        textToParse,
        kind,
        machines
      );
      setExtraction(res);
      setMappings(res.column_mappings ?? []);
      onExtractionChange(res);

      if (autoApplyIfClean && res.jobs.length > 0) {
        const hasBlockingQuestions = res.quality_check.follow_up_questions.some(
          (q) => q.severity === 'blocking' && !q.answered
        );
        const hasErrors = res.quality_check.issues.some((i) => i.severity === 'error');
        if (!hasBlockingQuestions && !hasErrors) {
          const acceptedExt: Extraction = {
            ...res,
            quality_check: {
              ...res.quality_check,
              assumptions: res.quality_check.assumptions.map((a) => ({
                ...a,
                accepted: true,
              })),
            },
          };
          setExtraction(acceptedExt);
          onExtractionChange(acceptedExt);
          await compileAndApplyExtraction(acceptedExt, {
            mode: 'replace',
            sourceKindTag: kind,
            sourceLabel: fileLabel ?? (kind === 'csv' ? 'Uploaded CSV' : 'Text Intake'),
          });
        }
      }
    } finally {
      setIsExtracting(false);
    }
  };

  const handleLoadPreset = (preset: (typeof MESSY_INTAKE_PRESETS)[number]) => {
    setSourceKind(preset.kind);
    setRawInput(preset.content);
    setUploadedFileName(null);
    setBuiltHashMessage(null);
  };

  const handleLoadSampleCompanyCsv = async () => {
    setSourceKind('csv');
    setApplyMode('replace');
    setUploadedFileName('companies_shipped_damaged.csv');
    setRawInput(SAMPLE_COMPANY_CSV);
    await runExtract(SAMPLE_COMPANY_CSV, 'csv', true, 'companies_shipped_damaged.csv');
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const extension = file.name.split('.').pop()?.toLowerCase();
    const kind = extension === 'pdf'
      ? 'pdf'
      : extension === 'xlsx' || extension === 'xlsm' || extension === 'xls'
        ? 'excel'
        : 'csv';
    setSourceKind(kind);
    setApplyMode('replace');
    setUploadedFileName(file.name);

    try {
      if (backendConfig.mode === 'live') {
        const imported = await apiClient.uploadImport(backendConfig, null, file);
        setRawInput(imported.parsed_text);
        await runExtract(imported.parsed_text, imported.source_kind, true, file.name);
      } else {
        const content = await file.text();
        setRawInput(content);
        await runExtract(content, kind, true, file.name);
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Unable to parse the uploaded file';
      setBuiltHashMessage(message);
    }
    e.target.value = '';
  };

  const handleExtract = async () => {
    if (sourceKind === 'chat') return;
    await runExtract(rawInput, sourceKind, false, uploadedFileName ?? undefined);
  };

  const handleChatSubmit = async (overridePrompt?: string) => {
    const prompt = (overridePrompt ?? chatInput).trim();
    if (!prompt || isBuildingSnapshot) return;

    const nowTime = new Date().toTimeString().slice(0, 5);
    const userMsg: ChatStudioMessage = {
      id: `u-${Date.now()}`,
      sender: 'user',
      text: prompt,
      timestamp: nowTime,
    };

    const parsed = parseConversationalScenario(prompt, machines);
    setExtraction(parsed.extraction);
    onExtractionChange(parsed.extraction);

    if (parsed.extraction.jobs.length > 0) {
      await compileAndApplyExtraction(parsed.extraction, {
        mode: applyMode,
        sourceKindTag: 'chat',
        sourceLabel: 'Prompt Studio',
      });
    }

    const assistantMsg: ChatStudioMessage = {
      id: `a-${Date.now() + 1}`,
      sender: 'assistant',
      text: parsed.replySummary,
      timestamp: new Date().toTimeString().slice(0, 5),
      companyMetrics: parsed.companyMetrics,
      jobCount: parsed.extraction.jobs.length,
      disruptionCount: parsed.extraction.disruptions.length,
    };

    setChatMessages((prev) => [...prev, userMsg, assistantMsg]);
    if (!overridePrompt) setChatInput('');
  };

  const handleAnswerQuestion = (qId: string, answer: string) => {
    if (!extraction) return;
    const next: Extraction = {
      ...extraction,
      quality_check: {
        ...extraction.quality_check,
        follow_up_questions: extraction.quality_check.follow_up_questions.map((q) =>
          q.id === qId ? { ...q, answer, answered: answer.trim().length > 0 } : q
        ),
      },
    };
    setExtraction(next);
    onExtractionChange(next);
  };

  const handleToggleAssumption = (asmId: string) => {
    if (!extraction) return;
    const next: Extraction = {
      ...extraction,
      quality_check: {
        ...extraction.quality_check,
        assumptions: extraction.quality_check.assumptions.map((a) =>
          a.id === asmId ? { ...a, accepted: !a.accepted } : a
        ),
      },
    };
    setExtraction(next);
    onExtractionChange(next);
  };

  const handleAcceptAllAssumptions = () => {
    if (!extraction) return;
    const next: Extraction = {
      ...extraction,
      quality_check: {
        ...extraction.quality_check,
        assumptions: extraction.quality_check.assumptions.map((a) => ({
          ...a,
          accepted: true,
        })),
      },
    };
    setExtraction(next);
    onExtractionChange(next);
  };

  const handleUpdateMapping = (index: number, targetField: string) => {
    const nextMappings = mappings.map((m, idx) =>
      idx === index ? { ...m, target_field: targetField } : m
    );
    setMappings(nextMappings);
    if (sourceKind !== 'chat' && rawInput.trim()) {
      const reExtracted = parseMessyIntake(rawInput, sourceKind, machines, nextMappings);
      setExtraction(reExtracted);
      onExtractionChange(reExtracted);
    }
  };

  const blockingUnanswered =
    extraction?.quality_check.follow_up_questions.filter(
      (q) => q.severity === 'blocking' && !q.answered
    ).length ?? 0;

  const unacceptedAssumptions =
    extraction?.quality_check.assumptions.filter((a) => !a.accepted).length ?? 0;

  const blockingIssues =
    extraction?.quality_check.issues.filter((i) => i.severity === 'error').length ?? 0;

  const canBuildSnapshot =
    extraction !== null &&
    extraction.jobs.length > 0 &&
    blockingUnanswered === 0 &&
    unacceptedAssumptions === 0;

  const handleBuildSnapshot = async (navigateTo?: NavSection) => {
    if (!extraction) return;
    await compileAndApplyExtraction(extraction, {
      mode: applyMode,
      sourceKindTag: sourceKind === 'chat' ? 'chat' : sourceKind,
      sourceLabel:
        uploadedFileName ?? (sourceKind === 'csv' ? 'Imported CSV' : 'Text Intake'),
      navigateTo,
    });
  };

  // Preview table rows for active solved schedule
  const previewScheduleRows = useMemo(() => {
    return currentSnapshot.jobs.map((job) => {
      const ops = activeScenario.result.scheduled_ops
        .filter((s) => s.job_id === job.job_id)
        .sort((a, b) => a.start_min - b.start_min);
      const startMin = ops[0]?.start_min ?? 0;
      const endMin = ops.reduce((m, s) => Math.max(m, s.end_min), 0);
      const tardiness = Math.max(0, endMin - job.due_min);
      const machinesUsed = Array.from(new Set(ops.map((o) => o.machine_id))).join(' → ');
      return {
        job,
        startMin,
        endMin,
        tardiness,
        machinesUsed,
      };
    });
  }, [currentSnapshot.jobs, activeScenario.result.scheduled_ops]);

  return (
    <div className="space-y-6">
      {/* Quick Navigation Strip to Schedule & Knowledge Graph */}
      <section
        aria-label="Data Onboarding Navigation"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4"
      >
        <div className="space-y-0.5">
          <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
            Active Dataset: {currentSnapshot.jobs.length} order(s) · {currentSnapshot.machines.length}{' '}
            machine(s) · {currentSnapshot.disruptions.length} alert(s)
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400">
            Source:{' '}
            <span className="font-mono font-medium text-slate-700 dark:text-slate-300">
              {currentSnapshot.source_label ?? currentSnapshot.source_kind ?? 'Demo Baseline'}
            </span>{' '}
            · Upload a CSV or describe companies in Prompt Studio to update both Schedule & Graph.
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onNavigate('overview')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-xs font-semibold text-white transition-colors whitespace-nowrap"
          >
            <CalendarRange className="w-3.5 h-3.5" />
            <span>Open Schedule Overview</span>
          </button>

          <button
            type="button"
            onClick={() => onNavigate('knowledge')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-semibold text-slate-800 dark:text-slate-100 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
          >
            <Network className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
            <span>Open Knowledge Graph</span>
          </button>
        </div>
      </section>

      {/* Step 0: Business Onboarding Questionnaire */}
      <section
        aria-label="Business Onboarding Questionnaire"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              0. Site Onboarding Profile - {businessProfile.site_name}
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              {businessProfile.industry_type} - {businessProfile.planning_horizon_days}-day horizon -{' '}
              {businessProfile.shift_window} - Late penalty ${businessProfile.late_penalty_per_hour_usd}/hr
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowQuestionnaire((v) => !v)}
            className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            {showQuestionnaire ? 'Hide Questionnaire' : 'Edit Site Questionnaire'}
          </button>
        </div>

        {showQuestionnaire && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-3 border-t border-slate-100 dark:border-slate-800">
            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Site & Facility Name
              </label>
              <input
                type="text"
                value={businessProfile.site_name}
                onChange={(e) =>
                  onUpdateBusinessProfile({ ...businessProfile, site_name: e.target.value })
                }
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Most Costly Scheduling Error
              </label>
              <input
                type="text"
                value={businessProfile.most_costly_error}
                onChange={(e) =>
                  onUpdateBusinessProfile({
                    ...businessProfile,
                    most_costly_error: e.target.value,
                  })
                }
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Late Delivery Penalty ($/hr)
              </label>
              <input
                type="number"
                min={0}
                value={businessProfile.late_penalty_per_hour_usd}
                onChange={(e) =>
                  onUpdateBusinessProfile({
                    ...businessProfile,
                    late_penalty_per_hour_usd: Number(e.target.value) || 0,
                  })
                }
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-mono"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Primary Adoption Metric
              </label>
              <select
                value={businessProfile.primary_kpi}
                onChange={(e) =>
                  onUpdateBusinessProfile({
                    ...businessProfile,
                    primary_kpi: e.target.value as BusinessProfile['primary_kpi'],
                  })
                }
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              >
                <option value="min_tardiness">Minimize Customer Tardiness</option>
                <option value="min_cost">Minimize Overtime & Total Cost</option>
                <option value="balanced">Balanced On-Time + Low Churn</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Standard Shift Window
              </label>
              <input
                type="text"
                value={businessProfile.shift_window}
                onChange={(e) =>
                  onUpdateBusinessProfile({ ...businessProfile, shift_window: e.target.value })
                }
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Overtime Rate Multiplier
              </label>
              <input
                type="number"
                step="0.1"
                min={1}
                value={businessProfile.overtime_multiplier}
                onChange={(e) =>
                  onUpdateBusinessProfile({
                    ...businessProfile,
                    overtime_multiplier: Number(e.target.value) || 1.5,
                  })
                }
                className="w-full h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-mono"
              />
            </div>
          </div>
        )}
      </section>

      {/* Intake Input Card: Prompt Studio | CSV Upload | Plain-English Note */}
      <section
        aria-label="Messy Text, CSV, and AI Chat Intake"
        className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4"
      >
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              1. AI Prompt Studio, CSV Upload & Floor Intake
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Describe company/machine text in plain English, or upload CSV, Excel, or PDF files.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,.txt,.xlsx,.xlsm,.xls,.pdf"
              onChange={handleFileUpload}
              className="hidden"
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white transition-colors whitespace-nowrap"
            >
              <Upload className="w-3.5 h-3.5" />
              <span>Upload CSV / Excel / PDF</span>
            </button>

            <button
              type="button"
              onClick={handleLoadSampleCompanyCsv}
              className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
            >
              Sample Company CSV
            </button>

            {MESSY_INTAKE_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                onClick={() => handleLoadPreset(preset)}
                className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
            <button
              type="button"
              onClick={() => setSourceKind('chat')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                sourceKind === 'chat'
                  ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              <Bot className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
              <span>Prompt Studio</span>
            </button>
            <button
              type="button"
              onClick={() => setSourceKind('csv')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                sourceKind === 'csv'
                  ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              <FileSpreadsheet className="w-3.5 h-3.5" />
              <span>CSV / Spreadsheet</span>
            </button>
            <button
              type="button"
              onClick={() => setSourceKind('text')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                sourceKind === 'text'
                  ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              Plain-English Note
            </button>
          </div>

          <div className="inline-flex items-center gap-2 text-xs">
            <span className="text-slate-500 dark:text-slate-400">Apply Mode:</span>
            <div className="inline-flex p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
              <button
                type="button"
                onClick={() => setApplyMode('replace')}
                className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors ${
                  applyMode === 'replace'
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                Replace Active Data
              </button>
              <button
                type="button"
                onClick={() => setApplyMode('merge')}
                className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors ${
                  applyMode === 'merge'
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                Merge With Existing
              </button>
            </div>
          </div>
        </div>

        {/* Prompt Studio Mode */}
        {sourceKind === 'chat' ? (
          <div className="space-y-3 border border-slate-200 dark:border-slate-800 rounded-xl p-4 bg-slate-50/50 dark:bg-slate-950/50">
            <div className="space-y-3 max-h-72 overflow-y-auto pr-1">
              {chatMessages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex items-start gap-2.5 ${
                    msg.sender === 'user' ? 'justify-end' : 'justify-start'
                  }`}
                >
                  {msg.sender === 'assistant' && (
                    <div className="w-7 h-7 rounded-lg bg-blue-700 text-white flex items-center justify-center shrink-0 mt-0.5">
                      <Bot className="w-4 h-4" />
                    </div>
                  )}
                  <div
                    className={`max-w-2xl rounded-xl px-3.5 py-2.5 text-xs leading-relaxed space-y-2 ${
                      msg.sender === 'user'
                        ? 'bg-slate-900 text-white dark:bg-blue-600'
                        : 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-800 dark:text-slate-200'
                    }`}
                  >
                    <div className="whitespace-pre-line">{msg.text}</div>
                    {msg.companyMetrics && msg.companyMetrics.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                        {msg.companyMetrics.map((cm) => (
                          <div
                            key={cm.company}
                            className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800"
                          >
                            <div className="font-semibold text-slate-900 dark:text-slate-100">
                              {cm.company}
                            </div>
                            <div className="flex flex-wrap gap-x-2 gap-y-0.5 font-mono text-[11px] text-slate-600 dark:text-slate-300 mt-0.5">
                              {getCompanyMetricEntries(cm)
                                .filter((metric) => metric.kind !== 'total')
                                .map((metric) => (
                                  <span
                                    key={metric.key}
                                    className={
                                      metric.kind === 'issue'
                                        ? 'text-red-700 dark:text-red-400 font-semibold'
                                        : metric.kind === 'positive'
                                          ? 'text-emerald-700 dark:text-emerald-400'
                                          : ''
                                    }
                                  >
                                    {metric.value} {metric.label}
                                  </span>
                                ))}
                              <span>({cm.total_units} total)</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                    {msg.sender === 'assistant' && (msg.jobCount ?? 0) > 0 && (
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() => onNavigate('overview')}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-900 dark:bg-blue-600 text-white text-[11px] font-semibold hover:opacity-90"
                        >
                          <CalendarRange className="w-3 h-3" />
                          <span>Open Schedule</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => onNavigate('knowledge')}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 text-[11px] font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
                        >
                          <Network className="w-3 h-3" />
                          <span>Open Graph</span>
                        </button>
                      </div>
                    )}
                  </div>
                  {msg.sender === 'user' && (
                    <div className="w-7 h-7 rounded-lg bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-200 flex items-center justify-center shrink-0 mt-0.5">
                      <User className="w-4 h-4" />
                    </div>
                  )}
                </div>
              ))}
            </div>

            <div className="flex flex-wrap gap-1.5 pt-1">
              {CHAT_EXAMPLES.map((ex, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => handleChatSubmit(ex)}
                  className="text-left px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-[11px] text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                >
                  Example {idx + 1}: {ex.slice(0, 68)}…
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleChatSubmit();
              }}
              className="flex flex-col sm:flex-row gap-2 pt-1"
            >
              <textarea
                rows={2}
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleChatSubmit();
                  }
                }}
                placeholder='Describe any entities and metrics (e.g., "Company A has 80 machines shipped, 20 damaged, and 15 in inspection; Company B has 90 shipped and 10 damaged")…'
                aria-label="Prompt Studio scenario prompt"
                className="flex-1 p-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
              <button
                type="submit"
                disabled={isBuildingSnapshot || !chatInput.trim()}
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white disabled:opacity-50 transition-colors shrink-0"
              >
                <Send className="w-3.5 h-3.5" />
                <span>{isBuildingSnapshot ? 'Generating…' : 'Generate Schedule & Graph'}</span>
              </button>
            </form>
          </div>
        ) : (
          <>
            {uploadedFileName && (
              <div className="flex items-center justify-between px-3.5 py-2 rounded-lg bg-blue-50/70 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-900 text-xs text-blue-900 dark:text-blue-200">
                <span>
                  Loaded CSV file: <strong className="font-mono">{uploadedFileName}</strong>
                </span>
                {builtHashMessage && (
                  <span className="text-emerald-700 dark:text-emerald-400 font-medium">
                    Auto-applied to Schedule & Graph
                  </span>
                )}
              </div>
            )}

            <textarea
              rows={5}
              value={rawInput}
              onChange={(e) => setRawInput(e.target.value)}
              aria-label="Raw shop-floor text or CSV data"
              className="w-full p-3.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-950 font-mono text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
            />

            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="text-xs text-slate-500 dark:text-slate-400">
                Active Snapshot Hash:{' '}
                <span className="font-mono text-slate-700 dark:text-slate-300">
                  {currentSnapshot.snapshot_id.slice(0, 16)}...
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleExtract}
                  disabled={isExtracting || !rawInput.trim()}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 hover:bg-slate-50 dark:hover:bg-slate-800 text-xs font-semibold text-slate-800 dark:text-slate-100 disabled:opacity-50 transition-colors"
                >
                  <Sparkles className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
                  <span>{isExtracting ? 'Analyzing intake…' : 'Extract & Check Quality'}</span>
                </button>
                <button
                  type="button"
                  onClick={() => runExtract(rawInput, sourceKind, true, uploadedFileName ?? undefined)}
                  disabled={isExtracting || isBuildingSnapshot || !rawInput.trim()}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white disabled:opacity-50 transition-colors"
                >
                  <Check className="w-3.5 h-3.5" />
                  <span>Apply to Schedule & Graph</span>
                </button>
              </div>
            </div>
          </>
        )}
      </section>

      {/* Live Schedule & Knowledge Graph Preview (immediately visible after CSV upload or prompt text) */}
      {showInlinePreview && currentSnapshot.jobs.length > 0 && (
        <section
          aria-label="Live Schedule and Knowledge Graph Preview"
          className="space-y-6"
        >
          {currentSnapshot.company_metrics && currentSnapshot.company_metrics.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {currentSnapshot.company_metrics.map((cm) => {
                return (
                  <div
                    key={cm.company}
                    className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4 space-y-2.5"
                  >
                    <div className="flex items-center justify-between">
                      <div className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                        {cm.company}
                      </div>
                      <span className="font-mono text-xs text-slate-500 dark:text-slate-400">
                        {cm.total_units} {cm.item_label ?? 'units'}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                      {getCompanyMetricEntries(cm)
                        .filter((metric) => metric.kind !== 'total')
                        .map((metric) => (
                          <div
                            key={metric.key}
                            className={`p-2 rounded-lg border ${
                              metric.kind === 'issue'
                                ? 'bg-red-50/70 dark:bg-red-950/30 border-red-200 dark:border-red-900'
                                : metric.kind === 'positive'
                                  ? 'bg-emerald-50/70 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-900'
                                  : 'bg-slate-50 dark:bg-slate-950 border-slate-200 dark:border-slate-800'
                            }`}
                          >
                            <div className="text-[11px] text-slate-500 dark:text-slate-400">
                              {metric.label}
                            </div>
                            <div className="font-mono text-base font-semibold text-slate-900 dark:text-slate-100">
                              {metric.value}
                            </div>
                          </div>
                        ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            {/* Schedule Preview Card */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden flex flex-col">
              <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-3">
                <div>
                  <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Generated Production Schedule ({previewScheduleRows.length} orders)
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                    {activeScenario.result.on_time_jobs}/{activeScenario.result.total_jobs} on time ·{' '}
                    {formatDuration(activeScenario.result.total_tardiness_min)} tardiness ·{' '}
                    {activeScenario.result.violations.length} checker violations
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate('overview')}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-xs font-semibold text-white whitespace-nowrap"
                >
                  <CalendarRange className="w-3.5 h-3.5" />
                  <span>Full Schedule →</span>
                </button>
              </div>

              <div className="overflow-x-auto flex-1">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
                      <th className="py-2.5 px-4 font-semibold">Order</th>
                      <th className="py-2.5 px-3 font-semibold">Company / Part</th>
                      <th className="py-2.5 px-3 font-semibold text-right">Qty</th>
                      <th className="py-2.5 px-3 font-semibold">Machines</th>
                      <th className="py-2.5 px-3 font-semibold text-right">Finish</th>
                      <th className="py-2.5 px-4 font-semibold text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                    {previewScheduleRows.map(({ job, endMin, tardiness, machinesUsed }) => (
                      <tr key={job.job_id} className="h-10">
                        <td className="px-4 font-mono font-semibold text-slate-900 dark:text-slate-100">
                          {job.job_id}
                        </td>
                        <td className="px-3">
                          <div className="font-medium text-slate-800 dark:text-slate-200">
                            {job.customer}
                          </div>
                          <div className="text-[11px] text-slate-500 dark:text-slate-400">
                            {job.part_name}
                          </div>
                        </td>
                        <td className="px-3 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                          {job.quantity}
                        </td>
                        <td className="px-3 font-mono text-[11px] text-slate-600 dark:text-slate-400">
                          {machinesUsed || '—'}
                        </td>
                        <td className="px-3 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                          {formatHorizonMinute(endMin)}
                        </td>
                        <td className="px-4 text-right font-mono text-[11px] font-semibold">
                          {tardiness > 0 ? (
                            <span className="text-red-700 dark:text-red-400">
                              Late {formatDuration(tardiness)}
                            </span>
                          ) : (
                            <span className="text-emerald-700 dark:text-emerald-400">On Time</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Knowledge Graph Preview Card */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden flex flex-col">
              <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-3">
                <div>
                  <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Generated Knowledge Graph
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                    Companies, orders, damaged alerts, and machine routing links
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate('knowledge')}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-800 dark:text-slate-100 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap"
                >
                  <Network className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
                  <span>Full Graph →</span>
                </button>
              </div>

              <EntityGraphCanvas
                snapshot={currentSnapshot}
                rules={rules}
                isDark={isDark}
                heightClass="h-[340px]"
                includeSiteRules={false}
              />
            </div>
          </div>
        </section>
      )}

      {extraction && sourceKind !== 'chat' && (
        <>
          {/* Parsed Data Preview Table */}
          <section
            aria-label="Extracted Orders Preview"
            className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
          >
            <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                Extracted Order Preview ({extraction.jobs.length} orders,{' '}
                {extraction.disruptions.length} disruptions)
              </h2>
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Normalized from {extraction.source_kind.toUpperCase()} intake
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs min-w-[1080px]">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
                    <th className="py-2.5 px-5 font-semibold">Order ID</th>
                    <th className="py-2.5 px-4 font-semibold">Customer / Company</th>
                    <th className="py-2.5 px-4 font-semibold">Part</th>
                    <th className="py-2.5 px-4 font-semibold text-right">Qty</th>
                    <th className="py-2.5 px-4 font-semibold text-right">Release</th>
                    <th className="py-2.5 px-4 font-semibold text-right">Due</th>
                    <th className="py-2.5 px-4 font-semibold text-right">Priority</th>
                    <th className="py-2.5 px-4 font-semibold">Hard Deadline</th>
                    <th className="py-2.5 px-5 font-semibold">Routing Steps</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                  {extraction.jobs.map((job, idx) => (
                    <tr key={`${job.job_id}-${idx}`} className="h-10">
                      <td className="px-5 font-mono font-semibold text-slate-900 dark:text-slate-100">
                        {job.job_id}
                      </td>
                      <td className="px-4 text-slate-700 dark:text-slate-300">
                        {job.customer || '-'}
                      </td>
                      <td className="px-4 text-slate-700 dark:text-slate-300">{job.part_name}</td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                        {job.quantity}
                      </td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                        {formatHorizonMinute(job.release_min)}
                      </td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                        {formatHorizonMinute(job.due_min)}
                      </td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                        {job.priority_weight}
                      </td>
                      <td className="px-4 text-slate-700 dark:text-slate-300">
                        {job.hard_deadline ? 'Yes' : 'No'}
                      </td>
                      <td className="px-5 font-mono text-slate-600 dark:text-slate-400">
                        {job.operations.map((o) => o.name).join(' -> ') || 'None'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* Column Mapping Table (shown for CSV intake) */}
          {mappings.length > 0 && (
            <section
              aria-label="CSV Column Mapping Review"
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden"
            >
              <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <FileSpreadsheet className="w-4 h-4 text-blue-700 dark:text-blue-400" />
                  <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                    2. Column Mapping Verification
                  </h2>
                </div>
                <span className="text-xs text-slate-500 dark:text-slate-400">
                  Editing a mapping updates extracted orders live
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
                      <th className="py-2.5 px-5 font-semibold">Source Header</th>
                      <th className="py-2.5 px-4 font-semibold">Sample Values</th>
                      <th className="py-2.5 px-4 font-semibold">Canonical Field</th>
                      <th className="py-2.5 px-4 font-semibold text-right">Confidence</th>
                      <th className="py-2.5 px-5 font-semibold">Evidence</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                    {mappings.map((m, idx) => (
                      <tr key={m.source_header + idx} className="h-11">
                        <td className="px-5 font-mono font-semibold text-slate-900 dark:text-slate-100">
                          {m.source_header}
                        </td>
                        <td className="px-4 font-mono text-slate-500 dark:text-slate-400 max-w-xs truncate">
                          {m.sample_values.join(' · ') || '—'}
                        </td>
                        <td className="px-4">
                          <select
                            aria-label={`Map ${m.source_header}`}
                            value={m.target_field}
                            onChange={(e) => handleUpdateMapping(idx, e.target.value)}
                            className="h-8 px-2.5 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-mono text-slate-900 dark:text-slate-100"
                          >
                            {CANONICAL_FIELDS.map((cf) => (
                              <option key={cf.value} value={cf.value}>
                                {cf.label}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">
                          {Math.round(m.confidence * 100)}%
                        </td>
                        <td className="px-5 text-slate-500 dark:text-slate-400">
                          {m.source_evidence}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* 4-Category Quality Gatekeeper */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Follow-Up Questions */}
            <section
              aria-label="Blocking Follow-Up Questions"
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4"
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <HelpCircle className="w-4 h-4 text-blue-700 dark:text-blue-400" />
                  <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Follow-Up Questions ({extraction.quality_check.follow_up_questions.length})
                  </h3>
                </div>
                <span className="text-xs font-mono tabular-nums text-amber-700 dark:text-amber-400">
                  {blockingUnanswered} blocking unanswered
                </span>
              </div>

              {extraction.quality_check.follow_up_questions.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  No ambiguous terms or routing conflicts detected in this intake.
                </p>
              ) : (
                <div className="space-y-4">
                  {extraction.quality_check.follow_up_questions.map((q) => (
                    <div
                      key={q.id}
                      className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-800 space-y-2.5"
                    >
                      <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                        {q.prompt}
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400">
                        {q.context}
                      </div>
                      {q.options && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {q.options.map((opt) => (
                            <button
                              key={opt}
                              type="button"
                              onClick={() => handleAnswerQuestion(q.id, opt)}
                              className={`px-2.5 py-1 rounded-md border text-[11px] font-medium transition-colors ${
                                q.answer === opt
                                  ? 'border-blue-700 bg-blue-50 text-blue-900 dark:border-blue-500 dark:bg-blue-950/60 dark:text-blue-200'
                                  : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800'
                              }`}
                            >
                              {opt}
                            </button>
                          ))}
                        </div>
                      )}
                      <input
                        type="text"
                        value={q.answer ?? ''}
                        onChange={(e) => handleAnswerQuestion(q.id, e.target.value)}
                        placeholder="Or enter owner response..."
                        aria-label={q.prompt}
                        className="w-full h-8 px-2.5 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
                      />
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Deterministic Assumptions */}
            <section
              aria-label="Deterministic Assumptions"
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-4"
            >
              <div className="flex items-center justify-between">
                <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Recorded Assumptions ({extraction.quality_check.assumptions.length})
                </h3>
                {extraction.quality_check.assumptions.length > 0 && (
                  <button
                    type="button"
                    onClick={handleAcceptAllAssumptions}
                    className="text-xs font-semibold text-blue-700 dark:text-blue-400 hover:underline"
                  >
                    Accept All Defaults
                  </button>
                )}
              </div>

              {extraction.quality_check.assumptions.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  All required shifts and cycle durations were explicitly supplied.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {extraction.quality_check.assumptions.map((asm) => (
                    <label
                      key={asm.id}
                      className="flex items-start gap-3 p-3 rounded-lg border border-slate-200 dark:border-slate-800 cursor-pointer hover:bg-slate-50/70 dark:hover:bg-slate-800/30"
                    >
                      <input
                        type="checkbox"
                        checked={asm.accepted}
                        onChange={() => handleToggleAssumption(asm.id)}
                        className="mt-0.5 rounded border-slate-300 text-blue-700 focus:ring-blue-600"
                      />
                      <div className="text-xs space-y-0.5">
                        <div className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                          {asm.field} → {asm.applied_default}
                        </div>
                        <div className="text-slate-500 dark:text-slate-400">{asm.reason}</div>
                      </div>
                    </label>
                  ))}
                </div>
              )}
            </section>

            {/* Issues */}
            <section
              aria-label="Data Validation Issues"
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 space-y-3"
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 text-red-700 dark:text-red-400" />
                  <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Validation Issues ({extraction.quality_check.issues.length})
                  </h3>
                </div>
                <span className="text-xs font-mono text-slate-500">
                  {blockingIssues} errors
                </span>
              </div>

              {extraction.quality_check.issues.length === 0 ? (
                <p className="text-xs text-emerald-700 dark:text-emerald-400">
                  No duplicate IDs, past deadlines, or unknown machine types found.
                </p>
              ) : (
                <ul className="space-y-2 text-xs">
                  {extraction.quality_check.issues.map((iss) => (
                    <li
                      key={iss.id}
                      className="p-2.5 rounded-lg border border-red-200 dark:border-red-900/60 bg-red-50/50 dark:bg-red-950/20 text-red-900 dark:text-red-200"
                    >
                      {iss.message}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {/* Unclear Items + Snapshot Builder Gate */}
            <section
              aria-label="Snapshot Gatekeeper Builder"
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 flex flex-col justify-between space-y-4"
            >
              <div className="space-y-3">
                <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Unclear Items ({extraction.quality_check.unclear_items.length}) & Snapshot Gate
                </h3>
                {extraction.quality_check.unclear_items.length === 0 ? (
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    All lines resolved into {extraction.jobs.length} candidate jobs and{' '}
                    {extraction.disruptions.length} disruption records.
                  </p>
                ) : (
                  <ul className="space-y-2 text-xs">
                    {extraction.quality_check.unclear_items.map((u) => (
                      <li
                        key={u.id}
                        className="p-2.5 rounded-lg border border-amber-200 dark:border-amber-900/60 bg-amber-50/40 dark:bg-amber-950/20 text-amber-900 dark:text-amber-200"
                      >
                        <div className="font-mono">{u.raw_text}</div>
                        <div className="text-[11px] opacity-80 mt-0.5">{u.reason}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="pt-3 border-t border-slate-100 dark:border-slate-800 space-y-3">
                {builtHashMessage && (
                  <div className="flex items-center gap-2 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    <span>{builtHashMessage}</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs text-slate-500 dark:text-slate-400">
                    {canBuildSnapshot ? (
                      <span className="text-emerald-700 dark:text-emerald-400 font-medium">
                        Gatekeeper passed - Ready to hash and solve
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 text-amber-700 dark:text-amber-400 font-medium">
                        <Lock className="w-3.5 h-3.5" />
                        Answer {blockingUnanswered} question(s) & accept {unacceptedAssumptions}{' '}
                        assumption(s)
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleBuildSnapshot()}
                      disabled={!canBuildSnapshot || isBuildingSnapshot}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-800 dark:text-slate-100 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-40 transition-colors whitespace-nowrap"
                    >
                      <Check className="w-3.5 h-3.5" />
                      <span>{isBuildingSnapshot ? 'Solving…' : 'Solve & Preview Here'}</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => handleBuildSnapshot('overview')}
                      disabled={!canBuildSnapshot || isBuildingSnapshot}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white disabled:opacity-40 transition-colors whitespace-nowrap"
                    >
                      <CalendarRange className="w-3.5 h-3.5" />
                      <span>Build & View Schedule</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => handleBuildSnapshot('knowledge')}
                      disabled={!canBuildSnapshot || isBuildingSnapshot}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-slate-800 dark:hover:bg-slate-700 text-xs font-semibold text-white disabled:opacity-40 transition-colors whitespace-nowrap"
                    >
                      <Network className="w-3.5 h-3.5" />
                      <span>Build & View Graph</span>
                    </button>
                  </div>
                </div>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
};
