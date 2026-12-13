import React, { useEffect, useMemo, useRef, useState } from 'react';
import cytoscape, { Core } from 'cytoscape';
import {
  AlertTriangle,
  CalendarRange,
  CheckCircle2,
  FileText,
  Network,
  RotateCcw,
  Search,
} from 'lucide-react';
import { OperatingRule, SnapshotPayload } from '../contracts/models';
import { getCompanyMetricEntries } from '../utils/schedulingEngine';

interface KnowledgeGraphViewProps {
  snapshot: SnapshotPayload;
  rules: OperatingRule[];
  isDark: boolean;
  liveGraph?: Record<string, unknown> | null;
  liveStatus?: 'idle' | 'loading' | 'loaded' | 'empty' | 'error';
  onRefreshLiveGraph?: () => void;
  onUpdateRuleStatus: (
    ruleId: string,
    status: OperatingRule['status'],
    note?: string
  ) => void;
  onNavigateToSchedule?: () => void;
}

interface SelectedNodeInfo {
  id: string;
  label: string;
  kind: 'machine' | 'job' | 'rule' | 'document' | 'customer' | 'disruption';
  subtitle: string;
  meta: Array<{ key: string; value: string }>;
  edges: Array<{ relation: string; targetLabel: string }>;
  ruleRef?: OperatingRule;
}

export function buildKnowledgeGraphElements(
  snapshot: SnapshotPayload,
  rules: OperatingRule[],
  focusMode: 'all' | 'conflicts' | 'sla',
  includeSiteRules = true
): cytoscape.ElementDefinition[] {
  const nodes: cytoscape.ElementDefinition[] = [];
  const edges: cytoscape.ElementDefinition[] = [];
  const addedDocIds = new Set<string>();
  const disruptedMachineIds = new Set(snapshot.disruptions.map((d) => d.machine_id));

  const activeJobs =
    focusMode === 'sla'
      ? snapshot.jobs.filter((j) => j.hard_deadline || /damaged|rework/i.test(j.part_name))
      : focusMode === 'conflicts'
        ? snapshot.jobs.filter(
            (j) =>
              /damaged|rework/i.test(j.part_name) ||
              j.operations.some((o) =>
                o.eligible_machines.some((mId) => disruptedMachineIds.has(mId))
              )
          )
        : snapshot.jobs;

  const isCustomSnapshot =
    snapshot.source_kind === 'csv' ||
    snapshot.source_kind === 'chat' ||
    snapshot.source_kind === 'text';

  const activeRules = !includeSiteRules
    ? []
    : focusMode === 'conflicts'
      ? rules.filter(
          (r) =>
            r.status === 'conflict' ||
            r.affected_resources.some((res) => disruptedMachineIds.has(res))
        )
      : isCustomSnapshot
        ? rules.filter((r) => r.status === 'conflict')
        : rules;

  // Machines
  snapshot.machines.forEach((m) => {
    const hasDisruption = disruptedMachineIds.has(m.machine_id);
    nodes.push({
      data: {
        id: m.machine_id,
        label: `${m.machine_id}\n${m.name}`,
        kind: 'machine',
        hasAlert: hasDisruption ? 'yes' : 'no',
        subtitle: `${m.machine_type} · $${m.hourly_rate_usd ?? 110}/hr`,
        details: m.notes ?? '',
      },
    });
  });

  // Customer / Company nodes
  const customerJobsMap = new Map<string, typeof activeJobs>();
  activeJobs.forEach((j) => {
    const cust = j.customer || 'Site Order';
    const list = customerJobsMap.get(cust) ?? [];
    list.push(j);
    customerJobsMap.set(cust, list);
  });

  const customerNodeIdByName = new Map<string, string>();
  customerJobsMap.forEach((custJobs, customerName) => {
    const custId = `CUST-${customerName.replace(/[^a-zA-Z0-9]/g, '').toUpperCase().slice(0, 14) || 'ORDER'}`;
    customerNodeIdByName.set(customerName, custId);
    const metric = snapshot.company_metrics?.find(
      (cm) => cm.company.toLowerCase() === customerName.toLowerCase()
    );
    const metricSummary = metric
      ? getCompanyMetricEntries(metric)
          .filter((entry) => entry.kind !== 'total')
          .map((entry) => `${entry.value} ${entry.label}`)
          .join(' · ')
      : '';
    const totalQty = custJobs.reduce((sum, j) => sum + j.quantity, 0);
    nodes.push({
      data: {
        id: custId,
        label: metric
          ? `${customerName}\n${metricSummary}`
          : `${customerName}\n${custJobs.length} order(s) · ${totalQty} qty`,
        kind: 'customer',
        hasAlert: metric && metric.damaged_units > 0 ? 'damage' : 'no',
        subtitle: metric
          ? `Total ${metric.total_units} · ${metricSummary}`
          : `${custJobs.length} active orders (${totalQty} units)`,
        details: metric
          ? `${customerName}: ${metricSummary}.`
          : `Customer orders linked to ${custJobs.map((j) => j.job_id).join(', ')}`,
      },
    });
  });

  // Optional Source Intake Document Node for CSV / Prompt Studio / Text
  if (isCustomSnapshot) {
    const srcId = 'DOC-SOURCE-INTAKE';
    addedDocIds.add(srcId);
    nodes.push({
      data: {
        id: srcId,
        label:
          snapshot.source_label ??
          (snapshot.source_kind === 'csv'
            ? 'Uploaded CSV'
            : snapshot.source_kind === 'chat'
              ? 'AI Text Prompt'
              : 'Floor Text Intake'),
        kind: 'document',
        hasAlert: 'no',
        subtitle: `Snapshot ${snapshot.snapshot_id.slice(0, 10)}… · ${snapshot.jobs.length} orders`,
        details: `Imported via ${snapshot.source_kind?.toUpperCase()} intake into active schedule & graph.`,
      },
    });
  }

  // Jobs & links to Customers and eligible Machines
  activeJobs.forEach((j) => {
    const isDamaged = /damaged|rework|defect/i.test(j.part_name);
    nodes.push({
      data: {
        id: j.job_id,
        label: `${j.job_id}\n${j.part_name.slice(0, 26)}`,
        kind: 'job',
        hasAlert: isDamaged ? 'damage' : j.hard_deadline ? 'sla' : 'no',
        subtitle: `${j.customer} · Qty ${j.quantity}`,
        details: isDamaged
          ? `Urgent rework batch (${j.quantity} units) · Hard SLA`
          : j.hard_deadline
            ? 'Contractual Hard SLA'
            : 'Standard Priority',
      },
    });

    const custId = customerNodeIdByName.get(j.customer || 'Site Order');
    if (custId) {
      edges.push({
        data: {
          id: `edge-${custId}-${j.job_id}`,
          source: custId,
          target: j.job_id,
          label: isDamaged ? 'rework_order' : 'orders',
          kind: isDamaged ? 'conflict' : 'customer',
        },
      });
    }

    if (isCustomSnapshot && addedDocIds.has('DOC-SOURCE-INTAKE')) {
      edges.push({
        data: {
          id: `edge-src-${j.job_id}`,
          source: 'DOC-SOURCE-INTAKE',
          target: j.job_id,
          label: 'extracted',
          kind: 'evidence',
        },
      });
    }

    const linkedMachines = new Set<string>();
    j.operations.forEach((op) => {
      op.eligible_machines.forEach((mId) => linkedMachines.add(mId));
    });
    linkedMachines.forEach((mId) => {
      if (nodes.some((n) => n.data.id === mId)) {
        edges.push({
          data: {
            id: `edge-${j.job_id}-${mId}`,
            source: j.job_id,
            target: mId,
            label: 'routes_to',
            kind: 'routing',
          },
        });
      }
    });
  });

  // Disruptions & Quality Alerts
  snapshot.disruptions.forEach((d) => {
    nodes.push({
      data: {
        id: d.disruption_id,
        label: `${d.ticket_ref || d.kind}\n${d.reason.slice(0, 24)}`,
        kind: 'disruption',
        hasAlert: 'yes',
        subtitle: `${d.kind.replace('_', ' ').toUpperCase()} · ${d.owner ?? 'Site Alert'}`,
        details: d.reason,
      },
    });

    if (nodes.some((n) => n.data.id === d.machine_id)) {
      edges.push({
        data: {
          id: `edge-${d.disruption_id}-${d.machine_id}`,
          source: d.disruption_id,
          target: d.machine_id,
          label: 'impacts',
          kind: 'conflict',
        },
      });
    }

    customerNodeIdByName.forEach((custId, custName) => {
      if (d.reason.toLowerCase().includes(custName.toLowerCase())) {
        edges.push({
          data: {
            id: `edge-${d.disruption_id}-${custId}`,
            source: d.disruption_id,
            target: custId,
            label: 'quality_alert',
            kind: 'conflict',
          },
        });
      }
    });
  });

  // Rules & Source Documents
  activeRules.forEach((r) => {
    nodes.push({
      data: {
        id: r.rule_id,
        label: `${r.rule_id}\n${r.title.slice(0, 22)}`,
        kind: 'rule',
        hasAlert: r.status === 'conflict' ? 'conflict' : 'no',
        subtitle: `${r.status.toUpperCase()} · v${r.version}`,
        details: r.rule_text,
      },
    });

    const docId = `DOC-${r.source_document.replace(/[^a-zA-Z0-9]/g, '').slice(0, 12)}`;
    if (!addedDocIds.has(docId)) {
      addedDocIds.add(docId);
      nodes.push({
        data: {
          id: docId,
          label: r.source_document.slice(0, 26),
          kind: 'document',
          hasAlert: 'no',
          subtitle: `Evidence Source · Owner ${r.owner_name}`,
          details: r.structured_interpretation,
        },
      });
    }

    edges.push({
      data: {
        id: `edge-${r.rule_id}-${docId}`,
        source: docId,
        target: r.rule_id,
        label: 'evidences',
        kind: 'evidence',
      },
    });

    r.affected_resources.forEach((resId) => {
      if (nodes.some((n) => n.data.id === resId)) {
        edges.push({
          data: {
            id: `edge-${r.rule_id}-${resId}`,
            source: r.rule_id,
            target: resId,
            label: r.status === 'conflict' ? 'conflicts_with' : 'governs',
            kind: r.status === 'conflict' ? 'conflict' : 'rule',
          },
        });
      }
    });
  });

  return [...nodes, ...edges];
}

function buildLiveGraphElements(graphResponse: Record<string, unknown>): cytoscape.ElementDefinition[] {
  const graph = (graphResponse.graph as Record<string, unknown> | undefined) ?? graphResponse;
  const entities = (graph.entities as Array<Record<string, unknown>> | undefined) ?? [];
  const relationships = (graph.relationships as Array<Record<string, unknown>> | undefined) ?? [];
  const nodes: cytoscape.ElementDefinition[] = [];
  const edges: cytoscape.ElementDefinition[] = [];

  const kindFor = (type: string): SelectedNodeInfo['kind'] => {
    const normalized = type.toLowerCase();
    if (normalized.includes('machine') || normalized.includes('equipment')) return 'machine';
    if (normalized.includes('job') || normalized.includes('order') || normalized.includes('operation')) return 'job';
    if (normalized.includes('rule')) return 'rule';
    if (normalized.includes('document') || normalized.includes('source')) return 'document';
    if (normalized.includes('customer') || normalized.includes('company') || normalized.includes('business')) return 'customer';
    if (normalized.includes('disruption') || normalized.includes('maintenance') || normalized.includes('alert')) return 'disruption';
    return 'document';
  };

  for (const entity of entities) {
    const id = String(entity.id ?? '').trim();
    if (!id) continue;
    const type = String(entity.type ?? 'Entity');
    const name = String(entity.name ?? id);
    const sourceRefs = (entity.source_refs as string[] | undefined) ?? [];
    const confidence = Number(entity.confidence ?? 0);
    nodes.push({
      data: {
        id,
        label: `${type}\n${name}`,
        kind: kindFor(type),
        hasAlert: confidence > 0 && confidence < 0.7 ? 'yes' : 'no',
        subtitle: `${type} · ${confidence ? `${Math.round(confidence * 100)}% confidence` : 'No confidence score'}`,
        details: sourceRefs.length ? `Sources: ${sourceRefs.join(', ')}` : 'No source reference',
      },
    });
  }

  const entityIds = new Set(nodes.map((node) => String(node.data.id)));
  const entityIdsByName = new Map<string, string>();
  for (const entity of entities) {
    const id = String(entity.id ?? '').trim();
    const name = String(entity.name ?? '').trim();
    if (id && name) entityIdsByName.set(name, id);
  }
  const resolveEntity = (value: unknown): string => {
    const raw = String(value ?? '').trim();
    if (!raw) return '';
    return entityIds.has(raw) ? raw : (entityIdsByName.get(raw) ?? '');
  };

  for (const [index, relationship] of relationships.entries()) {
    const source = resolveEntity(relationship.source);
    const target = resolveEntity(relationship.target);
    if (!source || !target) continue;
    const type = String(relationship.type ?? 'related_to');
    const evidence = (relationship.evidence as string[] | undefined) ?? [];
    edges.push({
      data: {
        id: `live-edge-${index}-${source}-${target}-${type}`,
        source,
        target,
        label: type,
        kind: evidence.length ? 'evidence' : 'routing',
      },
    });
  }

  return [...nodes, ...edges];
}

export const EntityGraphCanvas: React.FC<{
  snapshot: SnapshotPayload;
  rules: OperatingRule[];
  isDark: boolean;
  heightClass?: string;
  focusMode?: 'all' | 'conflicts' | 'sla';
  layoutMode?: 'cose' | 'breadthfirst' | 'concentric';
  searchTerm?: string;
  includeSiteRules?: boolean;
  cyExternalRef?: React.MutableRefObject<Core | null>;
  onSelectNode?: (info: SelectedNodeInfo) => void;
  liveGraph?: Record<string, unknown> | null;
}> = ({
  snapshot,
  rules,
  isDark,
  heightClass = 'h-[520px]',
  focusMode = 'all',
  layoutMode = 'breadthfirst',
  searchTerm = '',
  includeSiteRules = true,
  cyExternalRef,
  onSelectNode,
  liveGraph,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const localCyRef = useRef<Core | null>(null);

  const elements = useMemo(
    () => liveGraph
      ? buildLiveGraphElements(liveGraph)
      : buildKnowledgeGraphElements(snapshot, rules, focusMode, includeSiteRules),
    [liveGraph, snapshot, rules, focusMode, includeSiteRules]
  );

  useEffect(() => {
    if (!containerRef.current) return;

    const textColor = isDark ? '#E2E8F0' : '#0F172A';
    const edgeColor = isDark ? '#64748B' : '#94A3B8';
    const labelBackground = isDark ? '#0F172A' : '#FFFFFF';

    const layoutOptions: cytoscape.LayoutOptions =
      layoutMode === 'breadthfirst'
        ? ({
            name: 'breadthfirst',
            directed: true,
            roots: 'node[kind="customer"], node[kind="document"]',
            grid: true,
            circle: false,
            spacingFactor: 1.05,
            avoidOverlap: true,
            nodeDimensionsIncludeLabels: true,
            animate: false,
            padding: 72,
            fit: true,
          } as cytoscape.LayoutOptions)
        : layoutMode === 'concentric'
          ? ({
              name: 'concentric',
              concentric: (node: cytoscape.NodeSingular) => {
                const kind = String(node.data('kind'));
                const rank =
                  kind === 'customer'
                    ? 6
                    : kind === 'document'
                      ? 5
                      : kind === 'job'
                        ? 4
                        : kind === 'machine'
                          ? 3
                          : kind === 'rule'
                            ? 2
                            : 1;
                return rank;
              },
              levelWidth: () => 1,
              minNodeSpacing: 92,
              avoidOverlap: true,
              nodeDimensionsIncludeLabels: true,
              animate: false,
              padding: 72,
              fit: true,
            } as cytoscape.LayoutOptions)
          : ({
              name: 'cose',
              randomize: false,
              nodeRepulsion: () => 9000,
              idealEdgeLength: () => 125,
              edgeElasticity: () => 90,
              gravity: 0.35,
              numIter: 1400,
              tile: true,
              tilingPaddingVertical: 52,
              tilingPaddingHorizontal: 52,
              avoidOverlap: true,
              nodeDimensionsIncludeLabels: true,
              animate: false,
              padding: 72,
              fit: true,
            } as cytoscape.LayoutOptions);

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: 'node',
          style: {
            label: 'data(label)',
            'text-wrap': 'wrap',
            'text-max-width': '150px',
            'font-family': 'Public Sans, sans-serif',
            'font-size': '20px',
            'font-weight': 600,
            color: textColor,
            'text-valign': 'bottom',
            'text-margin-y': 7,
            'text-background-opacity': 0.94,
            'text-background-color': labelBackground,
            'text-background-padding': '3px',
            'text-background-shape': 'roundrectangle',
            width: 72,
            height: 54,
            'border-width': 2,
            'background-color': '#1D4ED8',
            'border-color': '#93C5FD',
          },
        },
        {
          selector: 'node[kind="customer"]',
          style: {
            shape: 'hexagon',
            width: 96,
            height: 62,
            'background-color': isDark ? '#6D28D9' : '#7C3AED',
            'border-color': isDark ? '#C4B5FD' : '#DDD6FE',
          },
        },
        {
          selector: 'node[kind="machine"]',
          style: {
            shape: 'round-rectangle',
            width: 92,
            height: 58,
            'background-color': isDark ? '#0F766E' : '#0D9488',
            'border-color': isDark ? '#5EEAD4' : '#99F6E4',
          },
        },
        {
          selector: 'node[kind="job"]',
          style: {
            shape: 'ellipse',
            width: 84,
            height: 54,
            'background-color': isDark ? '#1D4ED8' : '#2563EB',
            'border-color': isDark ? '#93C5FD' : '#BFDBFE',
          },
        },
        {
          selector: 'node[kind="disruption"]',
          style: {
            shape: 'triangle',
            width: 86,
            height: 56,
            'background-color': '#DC2626',
            'border-color': '#FCA5A5',
          },
        },
        {
          selector: 'node[kind="rule"]',
          style: {
            shape: 'diamond',
            width: 88,
            height: 56,
            'background-color': isDark ? '#B45309' : '#D97706',
            'border-color': isDark ? '#FCD34D' : '#FDE68A',
          },
        },
        {
          selector: 'node[kind="document"]',
          style: {
            shape: 'rectangle',
            width: 90,
            height: 56,
            'background-color': isDark ? '#334155' : '#475569',
            'border-color': isDark ? '#64748B' : '#94A3B8',
          },
        },
        {
          selector: 'node[hasAlert="damage"]',
          style: {
            'border-color': '#F97316',
            'border-width': 3.5,
          },
        },
        {
          selector: 'node[hasAlert="conflict"], node[hasAlert="yes"]',
          style: {
            'background-color': '#B91C1C',
            'border-color': '#FCA5A5',
            'border-width': 3,
          },
        },
        {
          selector: 'node:selected',
          style: {
            'border-width': 4,
            'border-color': '#1E40AF',
          },
        },
        {
          selector: 'edge',
          style: {
            display: 'none',
            width: 1.35,
            'line-color': edgeColor,
            'target-arrow-color': edgeColor,
            'target-arrow-shape': 'triangle',
            'curve-style': 'bezier',
            label: '',
            opacity: 0.72,
          },
        },
        {
          selector: 'edge[kind="customer"]',
          style: {
            'line-color': isDark ? '#8B5CF6' : '#7C3AED',
            'target-arrow-color': isDark ? '#8B5CF6' : '#7C3AED',
            width: 1.65,
          },
        },
        {
          selector: 'edge[kind="conflict"]',
          style: {
            'line-color': '#DC2626',
            'target-arrow-color': '#DC2626',
            width: 2,
            'line-style': 'dashed',
          },
        },
        {
          selector: 'edge[kind="evidence"]',
          style: {
            'line-style': 'dotted',
            'line-color': isDark ? '#64748B' : '#94A3B8',
          },
        },
      ],
      layout: { name: 'preset' } as cytoscape.LayoutOptions,
    });

    cy.ready(() => {
      cy.one('layoutstop', () => {
        cy.edges().style('display', 'element');
        cy.fit(undefined, 72);
        cy.zoom(Math.max(0.35, cy.zoom()));
        cy.center();
      });
      cy.layout(layoutOptions).run();
    });

    if (onSelectNode) {
      cy.on('tap', 'node', (evt) => {
        const node = evt.target;
        const data = node.data();
        const connectedEdges = node.connectedEdges().map((e: cytoscape.EdgeSingular) => {
          const other = e.source().id() === node.id() ? e.target() : e.source();
          return {
            relation: String(e.data('label')),
            targetLabel: String(other.data('label')).replace('\n', ' · '),
          };
        });

        const matchedRule =
          data.kind === 'rule'
            ? rules.find((r) => r.rule_id === data.id)
            : undefined;

        onSelectNode({
          id: data.id,
          label: String(data.label).replace('\n', ' · '),
          kind: data.kind,
          subtitle: data.subtitle,
          meta: [
            { key: 'Entity Type', value: String(data.kind).toUpperCase() },
            { key: 'Details', value: data.details || 'Verified site record' },
          ],
          edges: connectedEdges,
          ruleRef: matchedRule,
        });
      });
    }

    localCyRef.current = cy;
    if (cyExternalRef) cyExternalRef.current = cy;
    return () => {
      cy.destroy();
      localCyRef.current = null;
      if (cyExternalRef) cyExternalRef.current = null;
    };
  }, [elements, layoutMode, isDark, rules, cyExternalRef, onSelectNode]);

  useEffect(() => {
    const cy = localCyRef.current;
    if (!cy) return;
    cy.nodes().style('opacity', 1);
    if (!searchTerm.trim()) return;
    const q = searchTerm.toLowerCase();
    cy.nodes().forEach((n) => {
      const text = `${n.data('id')} ${n.data('label')} ${n.data('subtitle')}`.toLowerCase();
      n.style('opacity', text.includes(q) ? 1 : 0.2);
    });
  }, [searchTerm]);

  return (
    <div
      ref={containerRef}
      className={`w-full ${heightClass} bg-slate-50/40 dark:bg-slate-950/50`}
      style={{
        backgroundColor: isDark ? '#020617' : '#F8FAFC',
        backgroundImage: isDark
          ? 'radial-gradient(#334155 1px, transparent 1px)'
          : 'radial-gradient(#CBD5E1 1px, transparent 1px)',
        backgroundSize: '24px 24px',
      }}
      aria-label="Interactive Cytoscape Knowledge Graph"
    />
  );
};

export const KnowledgeGraphView: React.FC<KnowledgeGraphViewProps> = ({
  snapshot,
  rules,
  isDark,
  liveGraph,
  liveStatus,
  onRefreshLiveGraph,
  onUpdateRuleStatus,
  onNavigateToSchedule,
}) => {
  const cyRef = useRef<Core | null>(null);

  const [focusMode, setFocusMode] = useState<'all' | 'conflicts' | 'sla'>('all');
  const [layoutMode, setLayoutMode] = useState<'cose' | 'breadthfirst' | 'concentric'>(liveGraph ? 'cose' : 'breadthfirst');
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedNode, setSelectedNode] = useState<SelectedNodeInfo | null>(null);

  useEffect(() => {
    setSelectedNode((previous) => {
      if (!previous?.ruleRef) return previous;
      const latestRule = rules.find((rule) => rule.rule_id === previous.ruleRef?.rule_id);
      return latestRule ? { ...previous, ruleRef: latestRule } : previous;
    });
  }, [rules]);

  useEffect(() => {
    if (liveGraph) setLayoutMode('cose');
  }, [liveGraph]);

  const liveGraphData = liveGraph
    ? ((liveGraph.graph as Record<string, unknown> | undefined) ?? liveGraph)
    : null;
  const liveEntities = (liveGraphData?.entities as Array<Record<string, unknown>> | undefined) ?? [];
  const liveRelationships = (liveGraphData?.relationships as Array<Record<string, unknown>> | undefined) ?? [];

  const handleFit = () => {
    cyRef.current?.fit(undefined, 36);
  };

  return (
    <div className="space-y-6">
      {/* Header Toolbar */}
      <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Network className="w-4 h-4 text-blue-700 dark:text-blue-400" />
            <h2 className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
              Site Knowledge & Evidence Graph
            </h2>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            {liveStatus === 'loaded'
              ? (() => {
                  const graph = (liveGraph?.graph as Record<string, unknown> | undefined) ?? liveGraph;
                  const countEntities = ((graph?.entities as unknown[] | undefined) ?? []).length;
                  const countRelationships = ((graph?.relationships as unknown[] | undefined) ?? []).length;
                  return `Live backend knowledge graph · ${countEntities} entities · ${countRelationships} relationships`;
                })()
              : liveStatus === 'loading'
                ? 'Loading live backend knowledge graph…'
                : liveStatus === 'error'
                  ? 'Live graph unavailable · showing the demo graph'
                  : liveStatus === 'empty'
                    ? 'No live graph indexed · showing the demo graph'
                    : 'Explore how companies, customer orders, machines, disruptions, and source records link together.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {onNavigateToSchedule && (
            <button
              type="button"
              onClick={onNavigateToSchedule}
              className="h-8 inline-flex items-center gap-1.5 px-3 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-xs font-semibold text-white transition-colors whitespace-nowrap"
            >
              <CalendarRange className="w-3.5 h-3.5" />
              <span>View Schedule</span>
            </button>
          )}

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="search"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Find node (e.g. Company A, M-03)…"
              aria-label="Search knowledge graph nodes"
              className="h-8 pl-8 pr-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
          </div>

          <div className="inline-flex p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
            {(
              [
                { id: 'all', label: 'All Entities' },
                { id: 'conflicts', label: 'Alerts & Conflicts' },
                { id: 'sla', label: 'Priority & SLA' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFocusMode(tab.id)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                  focusMode === tab.id
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <select
            aria-label="Graph layout algorithm"
            value={layoutMode}
            onChange={(e) => setLayoutMode(e.target.value as 'cose' | 'breadthfirst' | 'concentric')}
            className="h-8 px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 text-xs font-medium text-slate-700 dark:text-slate-200"
          >
            <option value="cose">Force Cluster</option>
            <option value="breadthfirst">Flowchart</option>
            <option value="concentric">Concentric Rings</option>
          </select>

          <button
            type="button"
            onClick={handleFit}
            className="h-8 inline-flex items-center gap-1.5 px-3 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Fit</span>
          </button>
        </div>
      </section>

      {liveStatus === 'loaded' && liveEntities.length > 0 && (
        <section className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4 sm:p-5">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Live Knowledge Graph</h3>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">Entities and relationships from the latest backend index</p>
            </div>
            <span className="shrink-0 rounded-md bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300">
              {liveEntities.length} entities · {liveRelationships.length} relationships
            </span>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-950/50 p-3">
            <div className="min-w-[720px]">
              <div className="grid gap-3" style={{ gridTemplateColumns: `repeat(${Math.min(liveEntities.length, 4)}, minmax(150px, 1fr))` }}>
                {liveEntities.slice(0, 12).map((entity, index) => (
                  <article
                    key={String(entity.id ?? index)}
                    className="rounded-lg border-2 border-blue-200 dark:border-blue-800 bg-white dark:bg-slate-900 p-4 shadow-sm"
                  >
                    <div className="text-[11px] font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-400">
                      {String(entity.type ?? 'Entity')}
                    </div>
                    <div className="mt-2 text-base font-bold text-slate-900 dark:text-slate-100">
                      {String(entity.name ?? entity.id ?? 'Unknown')}
                    </div>
                    <div className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                      {((entity.source_refs as string[] | undefined) ?? []).join(', ') || 'No source reference'}
                    </div>
                  </article>
                ))}
              </div>

              {liveRelationships.length > 0 && (
                <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
                  {liveRelationships.slice(0, 8).map((relationship, index) => (
                    <div
                      key={`relationship-${index}`}
                      className="flex items-center gap-2 rounded-lg border border-emerald-300 dark:border-emerald-800 bg-emerald-50 px-3 py-2 text-sm font-semibold text-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300"
                    >
                      <span>{String(relationship.source ?? '?')}</span>
                      <span className="text-emerald-500">━━ {String(relationship.type ?? 'related_to')} ━━▶</span>
                      <span>{String(relationship.target ?? '?')}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Graph Canvas + Entity Evidence Inspector */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="xl:col-span-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden flex flex-col">
          {liveGraph ? (
            <div className="h-[360px] sm:h-[520px] flex items-center justify-center p-6 bg-slate-50/70 dark:bg-slate-950/50">
              <div className="w-full max-w-2xl text-center">
                <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-xl border-2 border-blue-300 bg-blue-50 text-2xl font-bold text-blue-700 dark:border-blue-800 dark:bg-blue-950/40 dark:text-blue-300">
                  KG
                </div>
                <h3 className="mt-4 text-lg font-semibold text-slate-900 dark:text-slate-100">Live Relationship Graph</h3>
                <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
                  {liveEntities.length} entities and {liveRelationships.length} relationships are loaded below.
                </p>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
                  {liveEntities.slice(0, 6).map((entity, index) => (
                    <span key={String(entity.id ?? index)} className="rounded-lg border border-blue-200 bg-white px-3 py-2 text-xs font-semibold text-blue-800 shadow-sm dark:border-blue-900 dark:bg-slate-900 dark:text-blue-300">
                      {String(entity.name ?? entity.type ?? 'Entity')}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <EntityGraphCanvas
              snapshot={snapshot}
              rules={rules}
              isDark={isDark}
              liveGraph={liveGraph}
              focusMode={focusMode}
              layoutMode={layoutMode}
              searchTerm={searchTerm}
              cyExternalRef={cyRef}
              onSelectNode={setSelectedNode}
            />
          )}

          <div className="px-5 py-3 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center gap-4 text-xs text-slate-600 dark:text-slate-400">
            <span className="font-medium text-slate-800 dark:text-slate-200">Legend:</span>
            <span>Hexagon · Company/Customer</span>
            <span>Circle · Order/Batch</span>
            <span>Rounded Box · Machine Cell</span>
            <span>Triangle · Quality/Outage Alert</span>
            <span>Diamond · Operating Rule</span>
            <span>Rectangle · CSV/Text Source</span>
          </div>
        </div>

        <aside className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-5 flex flex-col justify-between">
          {selectedNode ? (
            <div className="space-y-4">
              <div>
                <div className="font-mono text-xs font-semibold text-blue-700 dark:text-blue-400">
                  {selectedNode.id}
                </div>
                <h3 className="font-display text-base font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                  {selectedNode.label}
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  {selectedNode.subtitle}
                </p>
              </div>

              <div className="border-t border-slate-100 dark:border-slate-800 pt-3 space-y-2 text-xs">
                {selectedNode.meta.map((m) => (
                  <div key={m.key}>
                    <div className="text-slate-500 dark:text-slate-400">{m.key}</div>
                    <div className="font-medium text-slate-900 dark:text-slate-100 mt-0.5">
                      {m.value}
                    </div>
                  </div>
                ))}
              </div>

              <div className="border-t border-slate-100 dark:border-slate-800 pt-3">
                <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2">
                  Connected Relationships ({selectedNode.edges.length})
                </div>
                <div className="space-y-1.5 max-h-56 overflow-y-auto">
                  {selectedNode.edges.map((ed, i) => (
                    <div
                      key={i}
                      className="flex items-center justify-between gap-2 text-xs py-1 border-b border-slate-100 dark:border-slate-800/60 last:border-0"
                    >
                      <span className="font-mono text-[11px] text-slate-500">
                        {ed.relation}
                      </span>
                      <span className="font-medium text-slate-800 dark:text-slate-200 truncate">
                        {ed.targetLabel}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {selectedNode.ruleRef && (
                <div className="border-t border-slate-100 dark:border-slate-800 pt-4 space-y-2.5">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800 dark:text-slate-200">
                    <FileText className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
                    <span>Rule Approval Action</span>
                  </div>
                  {selectedNode.ruleRef.status === 'approved' ? (
                    <div className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                      <CheckCircle2 className="w-4 h-4" />
                      <span>Approved (v{selectedNode.ruleRef.version})</span>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() =>
                        onUpdateRuleStatus(
                          selectedNode.ruleRef!.rule_id,
                          'approved',
                          'Approved via Knowledge Graph evidence inspection.'
                        )
                      }
                      className="w-full py-2 px-3 rounded-lg bg-blue-700 hover:bg-blue-800 text-xs font-semibold text-white"
                    >
                      Approve & Resolve {selectedNode.ruleRef.rule_id}
                    </button>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="h-full flex flex-col justify-center items-start space-y-3 text-xs text-slate-500 dark:text-slate-400 py-10">
              <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400" />
              <div className="font-display text-sm font-semibold text-slate-900 dark:text-slate-100">
                Select any node to inspect evidence
              </div>
              <p className="leading-relaxed">
                Click a machine, order, operating rule, or document node in the Cytoscape graph to trace source provenance, inspect routing dependencies, or approve conflicting shop-floor rules.
              </p>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
};
