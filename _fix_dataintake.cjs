const fs = require('fs');
const p = 'C:/Users/karol/Downloads/strataplan/src/components/DataIntakeView.tsx';
let t = fs.readFileSync(p, 'utf8');

function rep(a,b){ if(t.indexOf(a)===-1) console.log('MISS', JSON.stringify(a.slice(0,60))); t=t.split(a).join(b); }

rep("setMappings(res.column_mappings - []);","setMappings(res.column_mappings ?? []);");
rep("const file = e.target.files.[0];","const file = e.target.files?.[0];");
rep("const content = String(reader.result - '');","const content = String(reader.result ?? '');");
rep("q.id === qId  { ...q, answer, answered: answer.trim().length > 0 } : q","q.id === qId ? { ...q, answer, answered: answer.trim().length > 0 } : q");
rep("a.id === asmId  { ...a, accepted: !a.accepted } : a","a.id === asmId ? { ...a, accepted: !a.accepted } : a");
rep("prev.map((m, idx) => (idx === index  { ...m, target_field: targetField } : m))","prev.map((m, idx) => (idx === index ? { ...m, target_field: targetField } : m))");
rep("value={q.answer - ''}","value={q.answer ?? ''}");
rep("{showQuestionnaire  'Hide Questionnaire' : 'Edit Site Questionnaire'}","{showQuestionnaire ? 'Hide Questionnaire' : 'Edit Site Questionnaire'}");
rep("(extraction.quality_check.follow_up_questions.filter(","(extraction?.quality_check.follow_up_questions.filter(");
rep("(extraction.quality_check.assumptions.filter(","(extraction?.quality_check.assumptions.filter(");
rep("(extraction.quality_check.issues.filter(","(extraction?.quality_check.issues.filter(");
t = t.replace(/\.length - 0\);/g, ".length ?? 0);");
t = t.replace(/\{isExtracting\s+'[^']*'\s*:\s*'Extract & Run Quality Check'\}/g, "{isExtracting ? 'Analyzing intake...' : 'Extract & Run Quality Check'}");
t = t.replace(/sourceKind === 'text'\s+'bg-white/g, "sourceKind === 'text' ? 'bg-white");
t = t.replace(/sourceKind === 'csv'\s+'bg-white/g, "sourceKind === 'csv' ? 'bg-white");

// Garbled separators/text - use regex to catch mojibake variants
t = t.replace(/0\. Site Onboarding Profile[\s\S]{0,6}\{businessProfile\.site_name\}/, "0. Site Onboarding Profile - {businessProfile.site_name}");
t = t.replace(/\{businessProfile\.industry_type\}[\s\S]{0,6}\{businessProfile\.planning_horizon_days\}-day horizon[\s\S]{0,10}\{'\s*'\}/, "{businessProfile.industry_type} - {businessProfile.planning_horizon_days}-day horizon - {' '}");
t = t.replace(/\{businessProfile\.shift_window\}[\s\S]{0,6}Late penalty/, "{businessProfile.shift_window} - Late penalty");
t = t.replace(/Extracted Order Preview \(\{extraction\.jobs\.length\} orders[\s\S]{0,6}\{extraction\.disruptions\.length\} disruptions\)/, "Extracted Order Preview ({extraction.jobs.length} orders, {extraction.disruptions.length} disruptions)");
t = t.replace(/\{m\.sample_values\.join\('[^']*'\) \|\| '-'\}/g, "{m.sample_values.join(' | ') || '-'}");
t = t.replace(/placeholder="Or enter owner response[^"]*"/g, 'placeholder="Or enter owner response..."');
t = t.replace(/\{currentSnapshot\.snapshot_id\.slice\(0, 16\)\}[^<`\n]*/g, "{currentSnapshot.snapshot_id.slice(0, 16)}...");
t = t.replace(/Snapshot \$\{nextPayload\.snapshot_id\.slice\(0, 16\)\}[^`]*built and solved/, "Snapshot ${nextPayload.snapshot_id.slice(0, 16)}... built and solved");

// Expand canonical fields
const oldCF = `const CANONICAL_FIELDS = [
  { value: 'job_id', label: 'job_id (Order ID)' },
  { value: 'part_name', label: 'part_name (Item)' },
  { value: 'quantity', label: 'quantity (Units)' },
  { value: 'due_date', label: 'due_date (Deadline)' },
  { value: 'routing_steps', label: 'routing_steps (Machine Sequence)' },
  { value: 'cycle_minutes', label: 'cycle_minutes (Duration)' },
  { value: 'unmapped', label: 'Ignore / Unmapped' },
];`;
const newCF = `const CANONICAL_FIELDS = [
  { value: 'job_id', label: 'job_id (Order ID)' },
  { value: 'customer', label: 'customer (Customer)' },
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
];`;
if(t.includes(oldCF)){ t=t.replace(oldCF,newCF); console.log('cf ok'); } else console.log('cf miss');

// Expand preview table to show all columns
const tableRe = /<table className="w-full text-left border-collapse text-xs(?: min-w-\[[^\]]+\])?">[\s\S]*?Normalized Due[\s\S]*?<\/tbody>\s*<\/table>/;
const newTable = `<table className="w-full text-left border-collapse text-xs min-w-[1080px]">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-950/40 text-slate-500 dark:text-slate-400">
                    <th className="py-2.5 px-5 font-semibold">Order ID</th>
                    <th className="py-2.5 px-4 font-semibold">Customer</th>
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
                    <tr key={\`\${job.job_id}-\${idx}\`} className="h-10">
                      <td className="px-5 font-mono font-semibold text-slate-900 dark:text-slate-100">{job.job_id}</td>
                      <td className="px-4 text-slate-700 dark:text-slate-300">{job.customer || '-'}</td>
                      <td className="px-4 text-slate-700 dark:text-slate-300">{job.part_name}</td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">{job.quantity}</td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">{formatHorizonMinute(job.release_min)}</td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">{formatHorizonMinute(job.due_min)}</td>
                      <td className="px-4 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">{job.priority_weight}</td>
                      <td className="px-4 text-slate-700 dark:text-slate-300">{job.hard_deadline ? 'Yes' : 'No'}</td>
                      <td className="px-5 font-mono text-slate-600 dark:text-slate-400">{job.operations.map((o) => o.name).join(' -> ') || 'None'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>`;
if(tableRe.test(t)){ t=t.replace(tableRe,newTable); console.log('table ok'); } else console.log('table miss');

fs.writeFileSync(p,t);
console.log('done');
