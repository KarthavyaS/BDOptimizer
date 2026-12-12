import {
  Disruption,
  Job,
  Machine,
  OperatingRule,
  ReleaseRecord,
  RunSpec,
  Scenario,
  SnapshotPayload,
} from '../contracts/models';
import {
  buildExplanation,
  DAY_MINUTES,
  runClientSolver,
} from '../utils/schedulingEngine';

export const DEMO_MACHINES: Machine[] = [
  {
    machine_id: 'M-01',
    name: 'CNC Mill Alpha',
    machine_type: 'CNC Mill',
    shift_start_min: 0,
    shift_end_min: 540,
    hourly_rate_usd: 145,
    daily_shifts: [{ start_min: 0, end_min: 540 }],
    notes: '5-axis Haas UMC-750 · Primary precision cell',
  },
  {
    machine_id: 'M-02',
    name: 'CNC Mill Beta',
    machine_type: 'CNC Mill',
    shift_start_min: 0,
    shift_end_min: 540,
    hourly_rate_usd: 135,
    daily_shifts: [{ start_min: 0, end_min: 540 }],
    notes: '4-axis vertical mill · Secondary relief capacity',
  },
  {
    machine_id: 'M-03',
    name: 'Hydraulic Press 2',
    machine_type: 'Press',
    shift_start_min: 0,
    shift_end_min: 540,
    hourly_rate_usd: 110,
    daily_shifts: [{ start_min: 0, end_min: 540 }],
    notes: '180-ton forming press · Die #D-14 scheduled inspection',
  },
  {
    machine_id: 'M-04',
    name: 'Fiber Laser Cutter',
    machine_type: 'Laser',
    shift_start_min: 0,
    shift_end_min: 540,
    hourly_rate_usd: 120,
    daily_shifts: [{ start_min: 0, end_min: 540 }],
    notes: '6kW sheet & plate blanking',
  },
  {
    machine_id: 'M-05',
    name: 'Multi-Spindle Drill',
    machine_type: 'Drill',
    shift_start_min: 0,
    shift_end_min: 540,
    hourly_rate_usd: 85,
    daily_shifts: [{ start_min: 0, end_min: 540 }],
    notes: 'Automated tap & bore station',
  },
  {
    machine_id: 'M-06',
    name: 'Powder Coat Line',
    machine_type: 'Paint',
    shift_start_min: 0,
    shift_end_min: 540,
    hourly_rate_usd: 95,
    daily_shifts: [{ start_min: 0, end_min: 540 }],
    notes: 'Batch curing oven · 45m setup between color families',
  },
];

export const DEMO_JOBS: Job[] = [
  {
    job_id: 'J-101',
    customer: 'Vanguard Aero',
    part_name: 'Titanium Valve Body',
    quantity: 120,
    release_min: 0,
    due_min: 480, // Mon 16:00
    priority_weight: 3.0,
    hard_deadline: true,
    operations: [
      {
        op_id: 'J-101-OP1',
        job_id: 'J-101',
        sequence: 1,
        name: 'Laser Blank',
        required_machine_type: 'Laser',
        eligible_machines: ['M-04'],
        processing_times: { 'M-04': 120 },
        predecessor_op_ids: [],
        setup_family: 'TITANIUM',
        setup_minutes: 15,
      },
      {
        op_id: 'J-101-OP2',
        job_id: 'J-101',
        sequence: 2,
        name: 'CNC Finish Mill',
        required_machine_type: 'CNC Mill',
        eligible_machines: ['M-01', 'M-02'],
        processing_times: { 'M-01': 180, 'M-02': 210 },
        predecessor_op_ids: ['J-101-OP1'],
        setup_family: 'TITANIUM',
        setup_minutes: 20,
      },
      {
        op_id: 'J-101-OP3',
        job_id: 'J-101',
        sequence: 3,
        name: 'Precision Bore',
        required_machine_type: 'Drill',
        eligible_machines: ['M-05'],
        processing_times: { 'M-05': 90 },
        predecessor_op_ids: ['J-101-OP2'],
      },
    ],
  },
  {
    job_id: 'J-102',
    customer: 'Kestrel Hydraulics',
    part_name: 'Part A Manifold Block',
    quantity: 200,
    release_min: 0,
    due_min: 420, // Mon 15:00
    priority_weight: 2.5,
    hard_deadline: false,
    operations: [
      {
        op_id: 'J-102-OP1',
        job_id: 'J-102',
        sequence: 1,
        name: 'Press Form',
        required_machine_type: 'Press',
        eligible_machines: ['M-03', 'M-02'],
        processing_times: { 'M-03': 150, 'M-02': 180 },
        predecessor_op_ids: [],
        setup_family: 'STEEL-A',
        setup_minutes: 25,
      },
      {
        op_id: 'J-102-OP2',
        job_id: 'J-102',
        sequence: 2,
        name: 'Multi-Tap',
        required_machine_type: 'Drill',
        eligible_machines: ['M-05'],
        processing_times: { 'M-05': 90 },
        predecessor_op_ids: ['J-102-OP1'],
      },
      {
        op_id: 'J-102-OP3',
        job_id: 'J-102',
        sequence: 3,
        name: 'Epoxy Coat',
        required_machine_type: 'Paint',
        eligible_machines: ['M-06'],
        processing_times: { 'M-06': 90 },
        predecessor_op_ids: ['J-102-OP2'],
        setup_family: 'MATTE-BLK',
        setup_minutes: 30,
      },
    ],
  },
  {
    job_id: 'J-103',
    customer: 'Nordic Robotics',
    part_name: 'Actuator Flange Set',
    quantity: 80,
    release_min: 60,
    due_min: DAY_MINUTES + 360, // Tue 14:00
    priority_weight: 2.0,
    operations: [
      {
        op_id: 'J-103-OP1',
        job_id: 'J-103',
        sequence: 1,
        name: 'CNC Contour',
        required_machine_type: 'CNC Mill',
        eligible_machines: ['M-01', 'M-02'],
        processing_times: { 'M-01': 210, 'M-02': 240 },
        predecessor_op_ids: [],
        setup_family: 'ALUM-6061',
      },
      {
        op_id: 'J-103-OP2',
        job_id: 'J-103',
        sequence: 2,
        name: 'Drill & Chamfer',
        required_machine_type: 'Drill',
        eligible_machines: ['M-05'],
        processing_times: { 'M-05': 120 },
        predecessor_op_ids: ['J-103-OP1'],
      },
    ],
  },
  {
    job_id: 'J-104',
    customer: 'Helios Energy',
    part_name: 'Stator Carrier Frame',
    quantity: 150,
    release_min: 0,
    due_min: DAY_MINUTES + 480, // Tue 16:00
    priority_weight: 2.2,
    operations: [
      {
        op_id: 'J-104-OP1',
        job_id: 'J-104',
        sequence: 1,
        name: 'Laser Cut',
        required_machine_type: 'Laser',
        eligible_machines: ['M-04'],
        processing_times: { 'M-04': 150 },
        predecessor_op_ids: [],
      },
      {
        op_id: 'J-104-OP2',
        job_id: 'J-104',
        sequence: 2,
        name: 'Press Ribbing',
        required_machine_type: 'Press',
        eligible_machines: ['M-03'],
        processing_times: { 'M-03': 180 },
        predecessor_op_ids: ['J-104-OP1'],
      },
      {
        op_id: 'J-104-OP3',
        job_id: 'J-104',
        sequence: 3,
        name: 'Powder Coat',
        required_machine_type: 'Paint',
        eligible_machines: ['M-06'],
        processing_times: { 'M-06': 120 },
        predecessor_op_ids: ['J-104-OP2'],
      },
    ],
  },
  {
    job_id: 'J-105',
    customer: 'Pacific Rail',
    part_name: 'Heavy Coupler Bracket',
    quantity: 240,
    release_min: 180,
    due_min: DAY_MINUTES + 420, // Tue 15:00
    priority_weight: 2.8,
    hard_deadline: false,
    operations: [
      {
        op_id: 'J-105-OP1',
        job_id: 'J-105',
        sequence: 1,
        name: 'Laser Profile',
        required_machine_type: 'Laser',
        eligible_machines: ['M-04'],
        processing_times: { 'M-04': 120 },
        predecessor_op_ids: [],
      },
      {
        op_id: 'J-105-OP2',
        job_id: 'J-105',
        sequence: 2,
        name: 'Rough Mill',
        required_machine_type: 'CNC Mill',
        eligible_machines: ['M-02', 'M-01'],
        processing_times: { 'M-02': 180, 'M-01': 150 },
        predecessor_op_ids: ['J-105-OP1'],
      },
      {
        op_id: 'J-105-OP3',
        job_id: 'J-105',
        sequence: 3,
        name: 'Protective Coat',
        required_machine_type: 'Paint',
        eligible_machines: ['M-06'],
        processing_times: { 'M-06': 120 },
        predecessor_op_ids: ['J-105-OP2'],
      },
    ],
  },
  {
    job_id: 'J-106',
    customer: 'Borealis Medical',
    part_name: 'Gantry Arm Pivot',
    quantity: 60,
    release_min: DAY_MINUTES, // Tue 08:00
    due_min: 2 * DAY_MINUTES + 360, // Wed 14:00
    priority_weight: 3.0,
    hard_deadline: true,
    operations: [
      {
        op_id: 'J-106-OP1',
        job_id: 'J-106',
        sequence: 1,
        name: '5-Axis Pocket',
        required_machine_type: 'CNC Mill',
        eligible_machines: ['M-01'],
        processing_times: { 'M-01': 240 },
        predecessor_op_ids: [],
      },
      {
        op_id: 'J-106-OP2',
        job_id: 'J-106',
        sequence: 2,
        name: 'Ream & Tap',
        required_machine_type: 'Drill',
        eligible_machines: ['M-05'],
        processing_times: { 'M-05': 90 },
        predecessor_op_ids: ['J-106-OP1'],
      },
    ],
  },
  {
    job_id: 'J-107',
    customer: 'Kestrel Hydraulics',
    part_name: 'Sump Reservoir Shell',
    quantity: 110,
    release_min: DAY_MINUTES, // Tue 08:00
    due_min: 2 * DAY_MINUTES + 480, // Wed 16:00
    priority_weight: 1.8,
    operations: [
      {
        op_id: 'J-107-OP1',
        job_id: 'J-107',
        sequence: 1,
        name: 'Deep Draw Press',
        required_machine_type: 'Press',
        eligible_machines: ['M-03', 'M-02'],
        processing_times: { 'M-03': 180, 'M-02': 240 },
        predecessor_op_ids: [],
      },
      {
        op_id: 'J-107-OP2',
        job_id: 'J-107',
        sequence: 2,
        name: 'Port Drill',
        required_machine_type: 'Drill',
        eligible_machines: ['M-05'],
        processing_times: { 'M-05': 90 },
        predecessor_op_ids: ['J-107-OP1'],
      },
      {
        op_id: 'J-107-OP3',
        job_id: 'J-107',
        sequence: 3,
        name: 'Zinc Coat',
        required_machine_type: 'Paint',
        eligible_machines: ['M-06'],
        processing_times: { 'M-06': 120 },
        predecessor_op_ids: ['J-107-OP2'],
      },
    ],
  },
  {
    job_id: 'J-108',
    customer: 'Apex Drive Systems',
    part_name: 'Gearbox Endplate',
    quantity: 180,
    release_min: DAY_MINUTES + 120,
    due_min: 3 * DAY_MINUTES + 300, // Thu 13:00
    priority_weight: 1.5,
    operations: [
      {
        op_id: 'J-108-OP1',
        job_id: 'J-108',
        sequence: 1,
        name: 'Laser Nest',
        required_machine_type: 'Laser',
        eligible_machines: ['M-04'],
        processing_times: { 'M-04': 150 },
        predecessor_op_ids: [],
      },
      {
        op_id: 'J-108-OP2',
        job_id: 'J-108',
        sequence: 2,
        name: 'CNC Face Mill',
        required_machine_type: 'CNC Mill',
        eligible_machines: ['M-02', 'M-01'],
        processing_times: { 'M-02': 180, 'M-01': 150 },
        predecessor_op_ids: ['J-108-OP1'],
      },
      {
        op_id: 'J-108-OP3',
        job_id: 'J-108',
        sequence: 3,
        name: 'Bolt Pattern Drill',
        required_machine_type: 'Drill',
        eligible_machines: ['M-05'],
        processing_times: { 'M-05': 90 },
        predecessor_op_ids: ['J-108-OP2'],
      },
    ],
  },
  {
    job_id: 'J-109',
    customer: 'Veridian Marine',
    part_name: 'Bronze Rudder Collar',
    quantity: 45,
    release_min: 2 * DAY_MINUTES, // Wed 08:00
    due_min: 3 * DAY_MINUTES + 480, // Thu 16:00
    priority_weight: 2.0,
    operations: [
      {
        op_id: 'J-109-OP1',
        job_id: 'J-109',
        sequence: 1,
        name: 'CNC Bore & Turn',
        required_machine_type: 'CNC Mill',
        eligible_machines: ['M-01', 'M-02'],
        processing_times: { 'M-01': 210, 'M-02': 240 },
        predecessor_op_ids: [],
      },
      {
        op_id: 'J-109-OP2',
        job_id: 'J-109',
        sequence: 2,
        name: 'Marine Finish',
        required_machine_type: 'Paint',
        eligible_machines: ['M-06'],
        processing_times: { 'M-06': 120 },
        predecessor_op_ids: ['J-109-OP1'],
      },
    ],
  },
  {
    job_id: 'J-110',
    customer: 'Solstice Solar',
    part_name: 'Tracker Hinge Plate',
    quantity: 320,
    release_min: 2 * DAY_MINUTES, // Wed 08:00
    due_min: 4 * DAY_MINUTES + 420, // Fri 15:00
    priority_weight: 1.2,
    operations: [
      {
        op_id: 'J-110-OP1',
        job_id: 'J-110',
        sequence: 1,
        name: 'Laser Slit',
        required_machine_type: 'Laser',
        eligible_machines: ['M-04'],
        processing_times: { 'M-04': 150 },
        predecessor_op_ids: [],
      },
      {
        op_id: 'J-110-OP2',
        job_id: 'J-110',
        sequence: 2,
        name: 'Press Bend',
        required_machine_type: 'Press',
        eligible_machines: ['M-03'],
        processing_times: { 'M-03': 180 },
        predecessor_op_ids: ['J-110-OP1'],
      },
      {
        op_id: 'J-110-OP3',
        job_id: 'J-110',
        sequence: 3,
        name: 'Weather Coat',
        required_machine_type: 'Paint',
        eligible_machines: ['M-06'],
        processing_times: { 'M-06': 150 },
        predecessor_op_ids: ['J-110-OP2'],
      },
    ],
  },
];

export const DEMO_DISRUPTIONS_NONE: Disruption[] = [];

export const DEMO_DISRUPTIONS_PRESS_OUTAGE: Disruption[] = [
  {
    disruption_id: 'DIS-402',
    machine_id: 'M-03',
    kind: 'maintenance',
    start_min: 2 * DAY_MINUTES, // Wed 08:00
    end_min: 2 * DAY_MINUTES + 240, // Wed 12:00
    reason: 'Hydraulic Press 2 die repair (Maintenance Ticket #MT-402)',
    ticket_ref: '#MT-402',
    owner: 'Marcus Vance',
  },
];

export const DEMO_RULES: OperatingRule[] = [
  {
    rule_id: 'RULE-01',
    title: 'Standard Day Shift Calendar',
    rule_text: 'Site 01 machines operate Monday–Friday 08:00 to 17:00 unless explicit overtime is authorized.',
    structured_interpretation: 'daily_shift_window = [08:00, 17:00]; overtime_requires_explicit_spec = true',
    source_document: 'Site 01 Labor & Shift Policy v2.4',
    affected_resources: ['M-01', 'M-02', 'M-03', 'M-04', 'M-05', 'M-06'],
    owner_name: 'Elena Rostova',
    owner_role: 'Lead Planner',
    effective_from: '2026-01-01',
    effective_to: '2026-12-31',
    version: 4,
    status: 'approved',
  },
  {
    rule_id: 'RULE-02',
    title: 'Aerospace Hard Contractual Deadlines',
    rule_text: 'Orders flagged hard_deadline (Vanguard Aero, Borealis Medical) cannot slip past their due timestamp.',
    structured_interpretation: 'forall j where j.hard_deadline: C[j] <= due[j]',
    source_document: 'Customer SLA Matrix · Q4 2026',
    affected_resources: ['M-01', 'M-04', 'M-05'],
    owner_name: 'Elena Rostova',
    owner_role: 'Lead Planner',
    effective_from: '2026-10-01',
    effective_to: '2027-03-31',
    version: 2,
    status: 'approved',
  },
  {
    rule_id: 'RULE-03',
    title: 'Part A Manifold Routing vs. Press 2 Die Repair',
    rule_text: 'Routing sheet v3 lists Press 2 for Part A, while Floor Supervisor Marcus Vance reports die #D-14 is out for repair until Wednesday 12:00.',
    structured_interpretation: 'forbid(M-03, interval=[Wed 08:00, Wed 12:00]); allow_fallback(Part A -> M-02)',
    source_document: 'Maintenance Ticket #MT-402 vs Routing Sheet v3',
    affected_resources: ['M-03', 'M-02', 'J-102'],
    owner_name: 'Marcus Vance',
    owner_role: 'Floor Supervisor',
    effective_from: '2026-12-14',
    effective_to: '2026-12-16',
    version: 1,
    status: 'conflict',
    conflict_note: 'Routing sheet v3 assigns Press 2 while #MT-402 blocks Wed morning. Confirm fallback to CNC Mill Beta or approve Wed afternoon window.',
  },
  {
    rule_id: 'RULE-04',
    title: 'Uninterrupted Operation Execution',
    rule_text: 'Once an operation starts on a machine, it must run to completion without mid-cycle preemption across shift boundaries.',
    structured_interpretation: 'non_preemptive(S[o], E[o]) && same_shift_day(S[o], E[o])',
    source_document: 'Production Engineering Standard SOP-19',
    affected_resources: ['M-01', 'M-02', 'M-03', 'M-04', 'M-05', 'M-06'],
    owner_name: 'Marcus Vance',
    owner_role: 'Floor Supervisor',
    effective_from: '2026-06-01',
    effective_to: '2027-06-01',
    version: 3,
    status: 'approved',
  },
  {
    rule_id: 'RULE-05',
    title: 'Evening Overtime Window (+2h)',
    rule_text: 'Optional 17:00–19:00 overtime extension may be activated per scenario to absorb maintenance outages without missing customer SLAs.',
    structured_interpretation: 'if spec.allow_overtime: shift_end = 19:00; objective += overtime_weight * overtime_min',
    source_document: 'Plant Operations Directive #OP-11',
    affected_resources: ['M-01', 'M-02', 'M-03', 'M-05', 'M-06'],
    owner_name: 'Elena Rostova',
    owner_role: 'Lead Planner',
    effective_from: '2026-11-01',
    effective_to: '2026-12-31',
    version: 1,
    status: 'pending_review',
  },
];

export const DEMO_SNAPSHOT_ID = '9f4c82a1e7d0b341c55f2a89e4b10c78d912a34f6e78b9012c3d4e5f6a7b8c9d';

export function buildDemoSnapshot(disruptions: Disruption[] = DEMO_DISRUPTIONS_PRESS_OUTAGE): SnapshotPayload {
  return {
    snapshot_id: DEMO_SNAPSHOT_ID,
    site_name: 'Albright Precision · Site 01 (Discrete Machining)',
    horizon_start_iso: '2026-12-14T08:00:00-08:00',
    horizon_minutes: 5 * DAY_MINUTES,
    timezone: 'America/Los_Angeles',
    machines: DEMO_MACHINES,
    jobs: DEMO_JOBS,
    disruptions,
    assumptions: [
      {
        id: 'asm-demo-1',
        field: 'M-06.setup_window',
        applied_default: '30m curing prep included in batch cycle',
        reason: 'Color family transition time aggregated per SOP-19.',
        accepted: true,
      },
    ],
    approved_rule_ids: ['RULE-01', 'RULE-02', 'RULE-04'],
    created_at_iso: '2026-12-14T07:45:00-08:00',
  };
}

export function buildInitialScenarios(): Scenario[] {
  const cleanSnapshot = buildDemoSnapshot(DEMO_DISRUPTIONS_NONE);
  const outageSnapshot = buildDemoSnapshot(DEMO_DISRUPTIONS_PRESS_OUTAGE);

  const baselineSpec: RunSpec = {
    snapshot_id: DEMO_SNAPSHOT_ID,
    scenario_id: 'scen-baseline-edd',
    allow_overtime: false,
    overtime_minutes_per_day: 0,
    enforce_hard_deadlines: false,
    weights: {
      tardiness_weight: 10,
      overtime_weight: 3,
      churn_weight: 1,
      objective_order: ['tardiness', 'overtime', 'churn'],
    },
    time_limit_sec: 10,
  };
  const baselineResult = runClientSolver(cleanSnapshot, baselineSpec, 'edd_baseline');
  baselineResult.run_id = 'run-edd-001';

  const optSpec: RunSpec = {
    snapshot_id: DEMO_SNAPSHOT_ID,
    scenario_id: 'scen-opt-tardiness',
    allow_overtime: false,
    overtime_minutes_per_day: 0,
    enforce_hard_deadlines: true,
    weights: {
      tardiness_weight: 15,
      overtime_weight: 4,
      churn_weight: 2,
      objective_order: ['tardiness', 'overtime', 'churn'],
    },
    time_limit_sec: 60,
  };
  const optResult = runClientSolver(cleanSnapshot, optSpec, 'optimized', baselineResult.scheduled_ops);
  optResult.run_id = 'run-opt-002';

  const outageSpec: RunSpec = {
    snapshot_id: DEMO_SNAPSHOT_ID,
    scenario_id: 'scen-press2-outage',
    allow_overtime: false,
    overtime_minutes_per_day: 0,
    enforce_hard_deadlines: true,
    weights: {
      tardiness_weight: 15,
      overtime_weight: 4,
      churn_weight: 3,
      objective_order: ['tardiness', 'overtime', 'churn'],
    },
    time_limit_sec: 60,
  };
  const outageResult = runClientSolver(outageSnapshot, outageSpec, 'optimized', optResult.scheduled_ops);
  outageResult.run_id = 'run-out-003';

  const otSpec: RunSpec = {
    snapshot_id: DEMO_SNAPSHOT_ID,
    scenario_id: 'scen-overtime-relief',
    allow_overtime: true,
    overtime_minutes_per_day: 120,
    enforce_hard_deadlines: true,
    weights: {
      tardiness_weight: 18,
      overtime_weight: 2,
      churn_weight: 2,
      objective_order: ['tardiness', 'overtime', 'churn'],
    },
    time_limit_sec: 60,
  };
  const otResult = runClientSolver(outageSnapshot, otSpec, 'optimized', optResult.scheduled_ops);
  otResult.run_id = 'run-ot-004';

  return [
    {
      scenario_id: 'scen-opt-tardiness',
      name: 'Optimized · Min Tardiness',
      subtitle: 'CP-SAT optimal plan on standard shifts · Zero late deliveries',
      snapshot_id: DEMO_SNAPSHOT_ID,
      is_released: true,
      spec: optSpec,
      result: optResult,
      explanation: buildExplanation(optResult, baselineResult),
    },
    {
      scenario_id: 'scen-baseline-edd',
      name: 'Baseline · Earliest Due Date',
      subtitle: 'Rule-based dispatch reference before solver optimization',
      snapshot_id: DEMO_SNAPSHOT_ID,
      is_baseline: true,
      spec: baselineSpec,
      result: baselineResult,
    },
    {
      scenario_id: 'scen-press2-outage',
      name: 'Contingency · Press 2 Outage',
      subtitle: 'Absorbs Wed 08:00–12:00 die repair (#MT-402) within normal shifts',
      snapshot_id: DEMO_SNAPSHOT_ID,
      spec: outageSpec,
      result: outageResult,
      explanation: buildExplanation(outageResult, optResult),
    },
    {
      scenario_id: 'scen-overtime-relief',
      name: 'Overtime Relief (+2h Window)',
      subtitle: 'Unlocks 17:00–19:00 extension to offset Press 2 maintenance',
      snapshot_id: DEMO_SNAPSHOT_ID,
      spec: otSpec,
      result: otResult,
      explanation: buildExplanation(otResult, outageResult),
    },
  ];
}

export const INITIAL_RELEASES: ReleaseRecord[] = [
  {
    release_id: 'REL-2026-14',
    schedule_version: 14,
    scenario_id: 'scen-opt-tardiness',
    scenario_name: 'Optimized · Min Tardiness',
    snapshot_id: DEMO_SNAPSHOT_ID,
    run_id: 'run-opt-002',
    approved_by: 'Elena Rostova',
    approver_role: 'Lead Planner',
    released_at_iso: '2026-12-14T07:52:00-08:00',
    total_tardiness_min: 0,
    on_time_pct: 100,
    notes: 'Published Monday morning cycle with all hard SLA deadlines verified.',
  },
  {
    release_id: 'REL-2026-13',
    schedule_version: 13,
    scenario_id: 'scen-baseline-edd',
    scenario_name: 'Prior Week Shadow Dispatch',
    snapshot_id: '7a21e9b0f43188c0d41a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f70',
    run_id: 'run-prev-013',
    approved_by: 'Marcus Vance',
    approver_role: 'Floor Supervisor',
    released_at_iso: '2026-12-07T08:05:00-08:00',
    total_tardiness_min: 95,
    on_time_pct: 88,
    notes: 'Historical replay benchmark prior to CP-SAT rollout.',
  },
];

export const MESSY_INTAKE_PRESETS = [
  {
    id: 'preset-a',
    label: 'Preset A · Pasted Shop-Floor Text',
    kind: 'text' as const,
    content: `job 12 - 200 brackets: laser cut, drill, paint. due fri.
job 13 same but 150 due mon.
Note: Press 2 die #D-14 cracked, away for repair until Wed 12:00.`,
  },
  {
    id: 'preset-b',
    label: 'Preset B · Machine Breakdown & Rush Order',
    kind: 'text' as const,
    content: `Hydraulic Press 2 offline Wed morning for die #D-14 maintenance ticket #MT-402.
job 14 - 90 manifold housings: press, drill, paint. due thu.
job 15 - 60 actuator flanges: cnc mill, drill. due wed.`,
  },
  {
    id: 'preset-c',
    label: 'Preset C · Messy ERP CSV Export',
    kind: 'csv' as const,
    content: `Ord No,Part Desc,Qty.,Due Dt,Mc seq,Cycle
ORD-201,Hydraulic Bracket,200,Fri Dec 18,Laser -> Drill -> Paint,90
ORD-202,Valve Manifold,150,2026-12-16,Press -> Drill -> Paint,12 per batch
ORD-203,Stator Plate,,12/14/26,Laser -> Press,
ORD-201,Hydraulic Bracket Duplicate,200,12/01/25,CNC -> Plasma,75`,
  },
];

export const PLANNER_AVATAR_URL = '/src/assets/images/avatar_planner_lead_1797085096943.jpg';
export const SUPERVISOR_AVATAR_URL = '/src/assets/images/avatar_supervisor_lead_1797085097852.jpg';
