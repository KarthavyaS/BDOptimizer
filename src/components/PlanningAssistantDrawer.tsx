import React, { useState } from 'react';
import {
  ArrowUpRight,
  BookOpen,
  MessageSquareText,
  Send,
  X,
} from 'lucide-react';
import {
  AssistantAction,
  AssistantMessage,
  BusinessProfile,
  OperatingRule,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import {
  computeScheduleCost,
  formatDuration,
  looksLikeScenarioDatasetPrompt,
} from '../utils/schedulingEngine';

interface PlanningAssistantDrawerProps {
  open: boolean;
  onClose: () => void;
  snapshot: SnapshotPayload;
  activeScenario: Scenario;
  baselineScenario?: Scenario;
  rules: OperatingRule[];
  businessProfile: BusinessProfile;
  onTriggerAction: (action: AssistantAction) => void;
  onResolveRuleConflict: (ruleId: string, resolution: string) => void;
  onGenerateFromText?: (prompt: string) => Promise<string | null>;
}

const PROMPT_CHIPS = [
  'Company A has 80 machines shipped and 20 damaged; Company B has 90 shipped and 10 damaged',
  'Why is Press 2 flagged as a conflict?',
  'Explain cost & tardiness vs baseline',
  'Which machine is the bottleneck?',
];

export const PlanningAssistantDrawer: React.FC<PlanningAssistantDrawerProps> = ({
  open,
  onClose,
  snapshot,
  activeScenario,
  baselineScenario,
  rules,
  businessProfile,
  onTriggerAction,
  onResolveRuleConflict,
  onGenerateFromText,
}) => {
  const conflictRule = rules.find((r) => r.status === 'conflict');
  const activeCost = computeScheduleCost(
    snapshot,
    activeScenario.result,
    businessProfile.late_penalty_per_hour_usd,
    businessProfile.overtime_multiplier
  );

  const [messages, setMessages] = useState<AssistantMessage[]>(() => [
    {
      id: 'msg-init-1',
      sender: 'assistant',
      timestamp: '08:02',
      text: `Monitoring ${snapshot.jobs.length} orders across ${snapshot.machines.length} work centers on "${activeScenario.name}". Total estimated cost is $${activeCost.total_cost.toLocaleString()} with ${formatDuration(activeScenario.result.total_tardiness_min)} tardiness.`,
      evidence_refs: [
        `Snapshot ${snapshot.snapshot_id.slice(0, 10)}…`,
        `${activeScenario.result.run_id}`,
      ],
      clarification_card: conflictRule
        ? {
            title: 'Clarification Needed · Hydraulic Press 2',
            question: conflictRule.conflict_note ?? conflictRule.rule_text,
            options: [
              'Block Press 2 Wed 08:00–12:00 & reroute Part A to M-02',
              'Approve evening overtime (+2h) to recover Press 2 queue',
            ],
          }
        : undefined,
      suggested_actions: [
        {
          id: 'act-comp',
          label: 'Compare vs Baseline',
          action_type: 'open_comparison',
        },
        {
          id: 'act-kg',
          label: 'Inspect Knowledge Graph',
          action_type: 'open_knowledge',
        },
      ],
    },
  ]);

  const [input, setInput] = useState('');

  if (!open) return null;

  const generateGroundedReply = (question: string): AssistantMessage => {
    const q = question.toLowerCase();
    const baseCost = baselineScenario
      ? computeScheduleCost(
          snapshot,
          baselineScenario.result,
          businessProfile.late_penalty_per_hour_usd,
          businessProfile.overtime_multiplier
        )
      : null;

    // Find highest load machine
    const loadByMachine = new Map<string, number>();
    activeScenario.result.scheduled_ops.forEach((op) => {
      loadByMachine.set(
        op.machine_id,
        (loadByMachine.get(op.machine_id) ?? 0) + op.duration_min
      );
    });
    let topMachineId = 'M-01';
    let topMin = 0;
    loadByMachine.forEach((mins, mId) => {
      if (mins > topMin) {
        topMin = mins;
        topMachineId = mId;
      }
    });
    const topMachine = snapshot.machines.find((m) => m.machine_id === topMachineId);

    if (/press|conflict|repair|mt-402|rule/i.test(q)) {
      return {
        id: `msg-${Date.now()}`,
        sender: 'assistant',
        timestamp: new Date().toTimeString().slice(0, 5),
        text: conflictRule
          ? `Routing Sheet v3 lists Hydraulic Press 2 (M-03) for Part A, while Maintenance Ticket #MT-402 reports die #D-14 is offline Wednesday 08:00–12:00. Rerouting eligible operations to CNC Mill Beta (M-02) avoids the outage window without violating precedence.`
          : `The Press 2 maintenance conflict has been resolved and approved. All scheduled operations respect the Wednesday #MT-402 window.`,
        evidence_refs: ['Maintenance Ticket #MT-402', 'Routing Sheet v3', 'RULE-03'],
        suggested_actions: [
          {
            id: 'act-rules',
            label: 'Open Rules & Checker',
            action_type: 'open_rules',
          },
          {
            id: 'act-kg-2',
            label: 'View in Knowledge Graph',
            action_type: 'open_knowledge',
          },
        ],
      };
    }

    if (/cost|baseline|compare|money|save|edd/i.test(q)) {
      const savings = baseCost ? baseCost.total_cost - activeCost.total_cost : 0;
      return {
        id: `msg-${Date.now()}`,
        sender: 'assistant',
        timestamp: new Date().toTimeString().slice(0, 5),
        text: baseCost
          ? `"${activeScenario.name}" totals $${activeCost.total_cost.toLocaleString()} ($${activeCost.machine_runtime_cost.toLocaleString()} machine runtime + $${activeCost.overtime_premium_cost.toLocaleString()} overtime + $${activeCost.late_penalty_cost.toLocaleString()} late penalties), saving $${Math.abs(savings).toLocaleString()} vs the EDD Baseline ($${baseCost.total_cost.toLocaleString()}).`
          : `Estimated production cost for the active scenario is $${activeCost.total_cost.toLocaleString()}.`,
        evidence_refs: [
          `Late penalty: $${businessProfile.late_penalty_per_hour_usd}/hr`,
          `OT multiplier: ${businessProfile.overtime_multiplier}x`,
        ],
        suggested_actions: [
          {
            id: 'act-comp-2',
            label: 'Open Scenario Comparison',
            action_type: 'open_comparison',
          },
        ],
      };
    }

    if (/bottleneck|busy|load|machine|util/i.test(q)) {
      return {
        id: `msg-${Date.now()}`,
        sender: 'assistant',
        timestamp: new Date().toTimeString().slice(0, 5),
        text: `The highest-load resource is ${topMachine?.name ?? topMachineId} (${topMachineId}) with ${formatDuration(topMin)} of scheduled runtime. Overall site utilization is ${activeScenario.result.utilization_pct.toFixed(1)}% across ${snapshot.machines.length} machines.`,
        evidence_refs: [`${topMachineId} Schedule Ledger`, 'ECharts Utilization Heatmap'],
        suggested_actions: [
          {
            id: 'act-ot-2',
            label: 'Test +2h Overtime Relief',
            action_type: 'apply_overtime',
          },
        ],
      };
    }

    return {
      id: `msg-${Date.now()}`,
      sender: 'assistant',
      timestamp: new Date().toTimeString().slice(0, 5),
      text: `Active plan "${activeScenario.name}" delivers ${activeScenario.result.on_time_jobs}/${activeScenario.result.total_jobs} orders on time with ${activeScenario.result.violations.length} checker violations. You can test an evening overtime extension (+2h) or inspect how individual rules constrain machines in the Knowledge Graph.`,
      evidence_refs: [
        `Solver: ${activeScenario.result.solver_engine}`,
        `Checker: ${activeScenario.result.checker_audit.length} invariants passed`,
      ],
      suggested_actions: [
        {
          id: 'act-ot-3',
          label: 'Run +2h Overtime Scenario',
          action_type: 'apply_overtime',
        },
        {
          id: 'act-comp-3',
          label: 'Compare Scenarios',
          action_type: 'open_comparison',
        },
      ],
    };
  };

  const handleSend = async (textToSend?: string) => {
    const prompt = (textToSend ?? input).trim();
    if (!prompt) return;
    const userMsg: AssistantMessage = {
      id: `usr-${Date.now()}`,
      sender: 'user',
      timestamp: new Date().toTimeString().slice(0, 5),
      text: prompt,
    };
    setMessages((prev) => [...prev, userMsg]);
    if (!textToSend) setInput('');

    if (onGenerateFromText && looksLikeScenarioDatasetPrompt(prompt)) {
      const summary = await onGenerateFromText(prompt);
      if (summary) {
        const reply: AssistantMessage = {
          id: `msg-${Date.now() + 1}`,
          sender: 'assistant',
          timestamp: new Date().toTimeString().slice(0, 5),
          text: summary,
          evidence_refs: ['AI Text-to-Schedule Engine', 'Live Knowledge Graph Updated'],
          suggested_actions: [
            {
              id: `act-ov-${Date.now()}`,
              label: 'Open Schedule Overview',
              action_type: 'open_overview',
            },
            {
              id: `act-kg-${Date.now()}`,
              label: 'Open Knowledge Graph',
              action_type: 'open_knowledge',
            },
          ],
        };
        setMessages((prev) => [...prev, reply]);
        return;
      }
    }

    const reply = generateGroundedReply(prompt);
    setMessages((prev) => [...prev, reply]);
  };

  const handleClarificationPick = (msgId: string, option: string) => {
    setMessages((prev) =>
      prev.map((m) =>
        m.id === msgId && m.clarification_card
          ? {
              ...m,
              clarification_card: {
                ...m.clarification_card,
                resolved_answer: option,
              },
            }
          : m
      )
    );
    if (conflictRule) {
      onResolveRuleConflict(conflictRule.rule_id, option);
    }
    if (/overtime/i.test(option)) {
      onTriggerAction({
        id: 'auto-ot',
        label: 'Apply Overtime',
        action_type: 'apply_overtime',
      });
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-950/35"
      role="dialog"
      aria-modal="true"
      aria-label="Planning Decision Assistant"
    >
      <div className="w-full max-w-md bg-white dark:bg-slate-900 border-l border-slate-200 dark:border-slate-800 h-full flex flex-col shadow-2xl">
        {/* Drawer Header */}
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <MessageSquareText className="w-4 h-4 text-blue-700 dark:text-blue-400" />
            <div>
              <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                Decision Assistant
              </h2>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Grounded in {activeScenario.name}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
            aria-label="Close assistant"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Message Feed */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`space-y-2 ${
                msg.sender === 'user' ? 'ml-8 text-right' : 'mr-2'
              }`}
            >
              <div
                className={`inline-block text-left px-3.5 py-2.5 rounded-xl text-xs leading-relaxed ${
                  msg.sender === 'user'
                    ? 'bg-slate-900 text-white dark:bg-blue-600'
                    : 'bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-slate-800 dark:text-slate-200'
                }`}
              >
                {msg.text}
              </div>

              {/* Clarification Card */}
              {msg.clarification_card && (
                <div className="p-3.5 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50/50 dark:bg-amber-950/25 space-y-2 text-xs">
                  <div className="font-semibold text-amber-950 dark:text-amber-200">
                    {msg.clarification_card.title}
                  </div>
                  <p className="text-amber-900/90 dark:text-amber-300/90 leading-relaxed">
                    {msg.clarification_card.question}
                  </p>
                  {msg.clarification_card.resolved_answer ? (
                    <div className="font-medium text-emerald-700 dark:text-emerald-400">
                      Confirmed: {msg.clarification_card.resolved_answer}
                    </div>
                  ) : (
                    <div className="space-y-1.5 pt-1">
                      {msg.clarification_card.options.map((opt) => (
                        <button
                          key={opt}
                          type="button"
                          onClick={() => handleClarificationPick(msg.id, opt)}
                          className="w-full text-left px-2.5 py-1.5 rounded-lg border border-amber-300 dark:border-amber-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100 hover:bg-amber-100/50 dark:hover:bg-amber-900/30 transition-colors"
                        >
                          {opt}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Evidence Citations */}
              {msg.evidence_refs && msg.evidence_refs.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                  <BookOpen className="w-3 h-3 shrink-0" />
                  <span>{msg.evidence_refs.join(' · ')}</span>
                </div>
              )}

              {/* Suggested Actions */}
              {msg.suggested_actions && msg.suggested_actions.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-0.5">
                  {msg.suggested_actions.map((act) => (
                    <button
                      key={act.id}
                      type="button"
                      onClick={() => onTriggerAction(act)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-[11px] font-medium text-blue-700 dark:text-blue-400 hover:bg-slate-50 dark:hover:bg-slate-800"
                    >
                      <span>{act.label}</span>
                      <ArrowUpRight className="w-3 h-3" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        {/* Prompt Suggestions + Input */}
        <div className="p-4 border-t border-slate-200 dark:border-slate-800 space-y-3 bg-slate-50/70 dark:bg-slate-950/60">
          <div className="flex flex-wrap gap-1.5">
            {PROMPT_CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                onClick={() => handleSend(chip)}
                className="px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-[11px] text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
              >
                {chip}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about bottlenecks, costs, or Press 2 rules…"
              aria-label="Ask Planning Assistant"
              className="flex-1 h-9 px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
            <button
              type="submit"
              className="h-9 px-3.5 rounded-lg bg-blue-700 hover:bg-blue-800 text-white inline-flex items-center justify-center"
              aria-label="Send message"
            >
              <Send className="w-3.5 h-3.5" />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
