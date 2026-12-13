import React, { useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Factory,
  Moon,
  ShieldCheck,
  Sun,
} from 'lucide-react';

interface LandingPageProps {
  onNavigateAuth: (initialTab?: 'signin' | 'register') => void;
  onEnterDemoWorkspace: () => void;
  isDark: boolean;
  onToggleTheme: () => void;
}

const HERO_IMAGE = '/src/assets/images/hero_factory_floor_1797090461927.jpg';
const MANIFOLD_IMAGE = '/src/assets/images/panel_precision_part_1797090462538.jpg';

export const LandingPage: React.FC<LandingPageProps> = ({
  onNavigateAuth,
  onEnterDemoWorkspace,
  isDark,
  onToggleTheme,
}) => {
  const [previewScenario, setPreviewScenario] = useState<'standard' | 'overtime'>(
    'standard'
  );
  const [heroImgError, setHeroImgError] = useState(false);
  const [manifoldImgError, setManifoldImgError] = useState(false);

  return (
    <div className="min-h-screen bg-[#F7F8FA] dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      {/* Strict 3-Zone Top Bar Contract */}
      <header className="sticky top-0 z-30 bg-white/95 dark:bg-slate-950/95 backdrop-blur-sm border-b border-slate-200 dark:border-slate-800">
        <div className="max-w-[1280px] mx-auto px-6 h-16 flex items-center justify-between gap-8">
          {/* Zone 1: Single-line Brand Wordmark */}
          <a
            href="#top"
            className="font-display text-lg font-bold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0"
          >
            BDOptimizer
          </a>

          {/* Zone 2: 4 concise single-line nav links */}
          <nav
            aria-label="Landing Navigation"
            className="hidden md:flex items-center gap-7 text-sm font-medium text-slate-600 dark:text-slate-300"
          >
            <a
              href="#capabilities"
              className="hover:text-slate-900 dark:hover:text-white transition-colors whitespace-nowrap shrink-0"
            >
              Capabilities
            </a>
            <a
              href="#workflow"
              className="hover:text-slate-900 dark:hover:text-white transition-colors whitespace-nowrap shrink-0"
            >
              Disruption Flow
            </a>
            <a
              href="#verification"
              className="hover:text-slate-900 dark:hover:text-white transition-colors whitespace-nowrap shrink-0"
            >
              Verification
            </a>
            <a
              href="#impact"
              className="hover:text-slate-900 dark:hover:text-white transition-colors whitespace-nowrap shrink-0"
            >
              Benchmark
            </a>
          </nav>

          {/* Zone 3: 1 primary CTA button */}
          <div className="shrink-0">
            <button
              type="button"
              onClick={() => onNavigateAuth('signin')}
              className="px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-xs font-semibold text-white transition-colors whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
            >
              Sign In
            </button>
          </div>
        </div>
      </header>

      <main id="top">
        {/* Hero Split */}
        <section className="max-w-[1280px] mx-auto px-6 pt-12 pb-10 lg:pt-16 lg:pb-12">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-stretch">
            <div className="lg:col-span-6 flex flex-col justify-between py-2 space-y-8">
              <div className="space-y-5">
                <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                  Discrete Manufacturing · Site-Scoped Production Scheduling
                </p>

                <h1 className="font-display text-4xl sm:text-5xl font-bold tracking-tight text-slate-900 dark:text-slate-50 leading-[1.08]">
                  Turn messy factory orders into verified production schedules.
                </h1>

                <p className="text-base text-slate-600 dark:text-slate-300 leading-relaxed max-w-xl">
                  Import spreadsheets or plain-English floor notes, resolve machine conflicts before solving, and compare cost versus delivery trade-offs with an independent mathematical checker.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => onNavigateAuth('register')}
                  className="inline-flex items-center gap-2 px-5 py-3 rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-sm font-semibold text-white transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                >
                  <span>Create Planner Account</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={onEnterDemoWorkspace}
                  className="inline-flex items-center gap-2 px-5 py-3 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm font-semibold text-slate-800 dark:text-slate-100 hover:border-blue-500 hover:text-blue-700 dark:hover:text-blue-400 transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
                >
                  Open Demo Workspace
                </button>
              </div>
            </div>

            <div className="lg:col-span-6">
              <div className="h-full min-h-[300px] lg:min-h-[380px] rounded-xl overflow-hidden border border-slate-200 dark:border-slate-800 bg-slate-100 dark:bg-slate-900">
                {!heroImgError ? (
                  <img
                    src={HERO_IMAGE}
                    alt="Precision CNC machining floor at Albright Precision manufacturing facility"
                    referrerPolicy="no-referrer"
                    onError={() => setHeroImgError(true)}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex flex-col items-center justify-center p-8 text-center text-slate-500">
                    <Factory className="w-10 h-10 mb-3 text-slate-400" />
                    <div className="text-sm font-semibold text-slate-700 dark:text-slate-200">
                      Albright Precision · Discrete Machining Cell
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* 4-Column Quantitative Proof Strip */}
          <div
            id="impact"
            className="scroll-mt-24 mt-12 grid grid-cols-2 lg:grid-cols-4 border border-slate-200 dark:border-slate-800 rounded-xl bg-white dark:bg-slate-900 divide-y lg:divide-y-0 lg:divide-x divide-slate-200 dark:divide-slate-800"
          >
            <div className="p-5">
              <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                0 Violations
              </div>
              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Mandatory invariant gate prior to floor release
              </div>
            </div>
            <div className="p-5">
              <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                100% On-Time
              </div>
              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Reduced 2h 25m baseline tardiness to 0m
              </div>
            </div>
            <div className="p-5">
              <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                60s Target
              </div>
              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                First checked plan across 500 ops and 20 cells
              </div>
            </div>
            <div className="p-5">
              <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                SHA-256
              </div>
              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Immutable snapshot provenance per schedule run
              </div>
            </div>
          </div>
        </section>

        {/* Capabilities Asymmetric Bento Grid */}
        <section
          id="capabilities"
          className="scroll-mt-24 max-w-[1280px] mx-auto px-6 py-14 border-t border-slate-200 dark:border-slate-800"
        >
          <div className="max-w-2xl mb-10">
            <p className="text-xs font-medium text-blue-700 dark:text-blue-400">
              Platform Architecture
            </p>
            <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-slate-900 dark:text-slate-100 mt-1.5">
              Built for production managers who need proof before release.
            </h2>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Wide Marquee Capability 01 */}
            <div className="lg:col-span-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 flex flex-col justify-between gap-6">
              <div className="space-y-2.5">
                <h3 className="font-display text-lg font-semibold text-slate-900 dark:text-slate-100">
                  01. Interactive Machine Gantt & Bottleneck Heatmaps
                </h3>
                <p className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed max-w-2xl">
                  Inspect every operation across CNC mills, hydraulic presses, laser cutters, and paint lines. Overlay Earliest-Due-Date baselines directly on the timeline and trace multi-step precedence chains with one click.
                </p>
              </div>

              {/* Clean inline Gantt visual schematic */}
              <div className="border border-slate-200 dark:border-slate-800 rounded-lg p-4 bg-slate-50/70 dark:bg-slate-950/60 space-y-2.5">
                <div className="flex items-center justify-between text-[11px] font-mono text-slate-500">
                  <span>M-01 CNC Alpha · 86% load</span>
                  <span>Mon 08:00 — Wed 17:00</span>
                </div>
                <div className="grid grid-cols-12 gap-1.5 items-center">
                  <div className="col-span-3 h-7 rounded bg-blue-100 dark:bg-blue-950/70 border border-blue-300 dark:border-blue-700 px-2 flex items-center text-[11px] font-mono font-semibold text-blue-950 dark:text-blue-100 truncate">
                    J-101 · Mill
                  </div>
                  <div className="col-span-4 h-7 rounded bg-teal-100 dark:bg-teal-950/70 border border-teal-300 dark:border-teal-700 px-2 flex items-center text-[11px] font-mono font-semibold text-teal-950 dark:text-teal-100 truncate">
                    J-103 · Contour
                  </div>
                  <div className="col-span-5 h-7 rounded bg-indigo-100 dark:bg-indigo-950/70 border border-indigo-300 dark:border-indigo-700 px-2 flex items-center text-[11px] font-mono font-semibold text-indigo-950 dark:text-indigo-100 truncate">
                    J-106 · 5-Axis Pocket
                  </div>
                </div>
                <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1">
                  <span>M-03 Hydraulic Press 2 · Outage Guarded</span>
                  <span className="text-red-700 dark:text-red-400">Ticket #MT-402 Blocked</span>
                </div>
                <div className="grid grid-cols-12 gap-1.5 items-center">
                  <div className="col-span-4 h-7 rounded bg-sky-100 dark:bg-sky-950/70 border border-sky-300 dark:border-sky-700 px-2 flex items-center text-[11px] font-mono font-semibold text-sky-950 dark:text-sky-100 truncate">
                    J-102 · Press Form
                  </div>
                  <div className="col-span-4 h-7 rounded border border-red-300 dark:border-red-800 gantt-hatch-outage px-2 flex items-center text-[11px] font-mono text-red-800 dark:text-red-300 truncate">
                    Wed Die Repair
                  </div>
                  <div className="col-span-4 h-7 rounded bg-blue-100 dark:bg-blue-950/70 border border-blue-300 dark:border-blue-700 px-2 flex items-center text-[11px] font-mono font-semibold text-blue-950 dark:text-blue-100 truncate">
                    J-107 · Deep Draw
                  </div>
                </div>
              </div>
            </div>

            {/* Capability 02 with generated photography */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden flex flex-col">
              <div className="h-44 bg-slate-100 dark:bg-slate-800 overflow-hidden">
                {!manifoldImgError ? (
                  <img
                    src={MANIFOLD_IMAGE}
                    alt="Machined titanium valve manifold on inspection bench"
                    referrerPolicy="no-referrer"
                    onError={() => setManifoldImgError(true)}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-xs text-slate-500">
                    Titanium Valve Manifold · Ti-6Al-4V
                  </div>
                )}
              </div>
              <div className="p-6 space-y-2.5 flex-1">
                <h3 className="font-display text-lg font-semibold text-slate-900 dark:text-slate-100">
                  02. Zero Silent Defaults
                </h3>
                <p className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  Messy spreadsheets with mixed date formats or missing cycle times are flagged by the Quality Gatekeeper before optimization. Every assumption requires explicit planner sign-off.
                </p>
              </div>
            </div>

            {/* Capability 03 */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 space-y-2.5">
              <h3 className="font-display text-lg font-semibold text-slate-900 dark:text-slate-100">
                03. Evidence-Backed Knowledge Graph
              </h3>
              <p className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                Trace every scheduling constraint back to its routing sheet, customer SLA, or maintenance ticket in Cytoscape.js. Conflicting floor rules block publication until an owner resolves them.
              </p>
            </div>

            {/* Capability 04 */}
            <div className="lg:col-span-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-6">
              <div className="space-y-2 max-w-xl">
                <h3 className="font-display text-lg font-semibold text-slate-900 dark:text-slate-100">
                  04. Side-by-Side Scenario & Cost Comparison
                </h3>
                <p className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  Evaluate normal shifts against evening overtime or machine outages on the exact same snapshot. Compare total runtime cost, late penalties, and moved operations before releasing to the floor.
                </p>
              </div>

              <div className="shrink-0 font-mono text-xs space-y-1.5 border border-slate-200 dark:border-slate-800 rounded-lg p-4 bg-slate-50/70 dark:bg-slate-950/50">
                <div className="flex justify-between gap-6">
                  <span className="text-slate-500">EDD Baseline</span>
                  <span className="tabular-nums text-red-700 dark:text-red-400">2h 25m late</span>
                </div>
                <div className="flex justify-between gap-6">
                  <span className="text-slate-500">CP-SAT Plan</span>
                  <span className="tabular-nums font-semibold text-emerald-700 dark:text-emerald-400">
                    0m late · $0 penalty
                  </span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Interactive Disruption Flow Proof */}
        <section
          id="workflow"
          className="scroll-mt-24 max-w-[1280px] mx-auto px-6 py-14 border-t border-slate-200 dark:border-slate-800"
        >
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
            <div className="lg:col-span-5 space-y-4">
              <p className="text-xs font-medium text-blue-700 dark:text-blue-400">
                Worked Floor Example
              </p>
              <h2 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
                When Press 2 goes down mid-week, test the trade-off in seconds.
              </h2>
              <p className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                A routing sheet assigns Hydraulic Press 2 to Part A, while the floor supervisor logs die repair ticket #MT-402 for Wednesday morning. BDOptimizer flags the conflict, reroutes eligible work, and quantifies the exact impact.
              </p>

              <div className="inline-flex p-1 rounded-lg bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800">
                <button
                  type="button"
                  onClick={() => setPreviewScenario('standard')}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                    previewScenario === 'standard'
                      ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs'
                      : 'text-slate-600 dark:text-slate-400'
                  }`}
                >
                  Standard Shift (08:00–17:00)
                </button>
                <button
                  type="button"
                  onClick={() => setPreviewScenario('overtime')}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                    previewScenario === 'overtime'
                      ? 'bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-xs'
                      : 'text-slate-600 dark:text-slate-400'
                  }`}
                >
                  Overtime Window (+2h)
                </button>
              </div>
            </div>

            <div className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 space-y-5">
              <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-4">
                <div>
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    {previewScenario === 'standard'
                      ? 'Contingency · Standard Shifts Only'
                      : 'Overtime Relief · 17:00–19:00 Enabled'}
                  </div>
                  <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Press 2 blocked Wed 08:00–12:00 (#MT-402)
                  </div>
                </div>
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
                  <ShieldCheck className="w-4 h-4" />
                  0 Checker Violations
                </span>
              </div>

              <div className="grid grid-cols-3 gap-4 text-xs">
                <div>
                  <div className="text-slate-500 dark:text-slate-400">Total Tardiness</div>
                  <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                    {previewScenario === 'standard' ? '35m' : '0m'}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500 dark:text-slate-400">Overtime Used</div>
                  <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                    {previewScenario === 'standard' ? '0m' : '1h 30m'}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500 dark:text-slate-400">Ops Reassigned</div>
                  <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                    {previewScenario === 'standard' ? '2 ops' : '1 op'}
                  </div>
                </div>
              </div>

              <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between gap-4 text-xs text-slate-600 dark:text-slate-300">
                <span
                  id="verification"
                  className="scroll-mt-24 inline-flex items-center gap-1.5"
                >
                  <CheckCircle2 className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
                  Part A automatically routed to backup CNC Mill Beta (M-02)
                </span>
                <button
                  type="button"
                  onClick={onEnterDemoWorkspace}
                  className="font-semibold text-blue-700 dark:text-blue-400 hover:underline whitespace-nowrap"
                >
                  Inspect Full Gantt →
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* Bottom Conversion Strip */}
        <section className="max-w-[1280px] mx-auto px-6 pb-16">
          <div className="bg-slate-900 dark:bg-slate-900 border border-slate-800 rounded-xl p-8 sm:p-10 flex flex-col md:flex-row md:items-center justify-between gap-6 text-white">
            <div className="space-y-2 max-w-xl">
              <h2 className="font-display text-2xl font-bold tracking-tight">
                Ready to schedule Site 01?
              </h2>
              <p className="text-sm text-slate-300">
                Register your planner profile or sign in to import orders, inspect the knowledge graph, and release verified plans.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 shrink-0">
              <button
                type="button"
                onClick={() => onNavigateAuth('register')}
                className="px-5 py-2.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-xs font-semibold text-white transition-colors whitespace-nowrap"
              >
                Register Account
              </button>
              <button
                type="button"
                onClick={() => onNavigateAuth('signin')}
                className="px-5 py-2.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs font-semibold text-slate-200 transition-colors whitespace-nowrap"
              >
                Sign In
              </button>
            </div>
          </div>
        </section>
      </main>

      {/* Quiet Footer */}
      <footer className="border-t border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950">
        <div className="max-w-[1280px] mx-auto px-6 py-6 flex flex-wrap items-center justify-between gap-4 text-xs text-slate-500 dark:text-slate-400">
          <div className="flex items-center gap-4">
            <span className="font-display font-semibold text-slate-900 dark:text-slate-100">
              BDOptimizer
            </span>
            <span>Enterprise Business Planning Workspace</span>
          </div>

          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => onNavigateAuth('signin')}
              className="hover:text-slate-900 dark:hover:text-slate-100"
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={onToggleTheme}
              className="inline-flex items-center gap-1.5 hover:text-slate-900 dark:hover:text-slate-100"
            >
              {isDark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
              <span>{isDark ? 'Light Theme' : 'Dark Theme'}</span>
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default LandingPage;
