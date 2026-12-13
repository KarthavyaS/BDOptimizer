import React from 'react';
import { Menu, Play, CheckCircle2 } from 'lucide-react';
import { NavSection } from '../contracts/models';

interface TopBarProps {
  activeNav: NavSection;
  activeScenarioName: string;
  onOpenMobileNav: () => void;
  onRunSolve: () => void;
  onGoToRelease: () => void;
  isSolving: boolean;
}

const SECTION_TITLES: Record<NavSection, string> = {
  overview: 'Schedule Overview',
  comparison: 'Scenario Comparison',
  knowledge: 'Knowledge & Evidence Graph',
  intake: 'Data & Onboarding',
  rules: 'Rules & Plan Checker',
  release: 'Release & Audit History',
};

export const TopBar: React.FC<TopBarProps> = ({
  activeNav,
  activeScenarioName,
  onOpenMobileNav,
  onRunSolve,
  onGoToRelease,
  isSolving,
}) => {
  return (
    <header className="sticky top-0 z-30 h-16 max-w-full bg-white/95 dark:bg-slate-900/95 backdrop-blur-sm border-b border-slate-200 dark:border-slate-800 px-3 sm:px-6 flex items-center justify-between gap-2 sm:gap-4 overflow-hidden">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileNav}
          className="lg:hidden p-2 -ml-2 rounded-lg text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
          aria-label="Open navigation menu"
        >
          <Menu className="w-5 h-5" />
        </button>

        {/* Contextual breadcrumb */}
        <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-sm min-w-0">
          <span className="hidden sm:inline text-slate-500 dark:text-slate-400 whitespace-nowrap">
            Site 01
          </span>
          <span className="hidden sm:inline text-slate-300 dark:text-slate-700" aria-hidden="true">
            /
          </span>
          <span className="font-display font-semibold text-slate-900 dark:text-slate-100 whitespace-nowrap truncate">
            {SECTION_TITLES[activeNav]}
          </span>
          <span className="hidden md:inline text-slate-300 dark:text-slate-700" aria-hidden="true">
            ·
          </span>
          <span className="hidden md:inline text-xs text-slate-500 dark:text-slate-400 truncate max-w-[240px]">
            {activeScenarioName}
          </span>
        </nav>
      </div>

      {/* Primary actions (max 2 concise single-line buttons) */}
      <div className="flex items-center gap-2.5 shrink-0">
        <button
          type="button"
          onClick={onRunSolve}
          disabled={isSolving}
          className="inline-flex items-center justify-center gap-2 px-2.5 sm:px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs font-semibold text-slate-800 dark:text-slate-100 hover:bg-slate-50 dark:hover:bg-slate-700 disabled:opacity-50 transition-colors whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
        >
          <Play className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400" />
          <span className="hidden sm:inline">{isSolving ? 'Solving…' : 'Re-Run Solver'}</span>
        </button>

        <button
          type="button"
          onClick={onGoToRelease}
          className="inline-flex items-center justify-center gap-2 px-2.5 sm:px-4 py-2 rounded-lg bg-blue-700 hover:bg-blue-800 dark:bg-blue-600 dark:hover:bg-blue-500 text-xs font-semibold text-white transition-colors whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
        >
          <CheckCircle2 className="w-3.5 h-3.5" />
          <span className="hidden md:inline">Review & Release</span>
        </button>
      </div>
    </header>
  );
};
