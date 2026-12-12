import React from 'react';
import {
  CalendarRange,
  FileSpreadsheet,
  GitCompareArrows,
  History,
  MessageSquareText,
  Network,
  ShieldCheck,
  Sun,
  Moon,
  UserRound,
  X,
} from 'lucide-react';
import { NavSection, UserSession } from '../contracts/models';

interface SidebarProps {
  activeNav: NavSection;
  onSelectNav: (nav: NavSection) => void;
  unresolvedQuestionsCount: number;
  conflictRulesCount: number;
  onOpenAssistant: () => void;
  onOpenAuthModal: () => void;
  session: UserSession;
  isDark: boolean;
  onToggleTheme: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const NAV_ITEMS: Array<{
  id: NavSection;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: 'intake', label: 'Data & Onboarding', icon: FileSpreadsheet },
  { id: 'overview', label: 'Schedule Overview', icon: CalendarRange },
  { id: 'knowledge', label: 'Knowledge Graph', icon: Network },
  { id: 'comparison', label: 'Scenario Comparison', icon: GitCompareArrows },
  { id: 'rules', label: 'Rules & Checker', icon: ShieldCheck },
  { id: 'release', label: 'Release & History', icon: History },
];

export const Sidebar: React.FC<SidebarProps> = ({
  activeNav,
  onSelectNav,
  unresolvedQuestionsCount,
  conflictRulesCount,
  onOpenAssistant,
  onOpenAuthModal,
  session,
  isDark,
  onToggleTheme,
  mobileOpen,
  onCloseMobile,
}) => {
  const sidebarBody = (
    <div className="flex h-full flex-col justify-between bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800">
      <div>
        {/* Brand lockup */}
        <div className="flex items-center justify-between px-5 h-16 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2.5 min-w-0">
            <svg
              viewBox="0 0 24 24"
              className="w-5 h-5 text-blue-700 dark:text-blue-400 shrink-0"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              aria-hidden="true"
            >
              <rect x="3" y="4" width="10" height="4" rx="1" />
              <rect x="7" y="10" width="14" height="4" rx="1" />
              <rect x="3" y="16" width="12" height="4" rx="1" />
            </svg>
            <span className="font-display text-base font-bold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap">
              StrataPlan
            </span>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            className="lg:hidden p-1.5 text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
            aria-label="Close navigation menu"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Site context */}
        <div className="px-5 py-4 border-b border-slate-100 dark:border-slate-800/80">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
            Active Site
          </div>
          <div className="mt-1 text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
            {session.organization}
          </div>
          <div className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Discrete Machining Â· 6 Cells
          </div>
        </div>

        {/* Navigation links */}
        <nav className="px-3 py-4 space-y-1" aria-label="Primary Workspace Navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeNav === item.id;
            const countText =
              item.id === 'intake' && unresolvedQuestionsCount > 0
                ? String(unresolvedQuestionsCount)
                : item.id === 'rules' && conflictRulesCount > 0
                  ? String(conflictRulesCount)
                  : null;

            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onSelectNav(item.id);
                  onCloseMobile();
                }}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-sm font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 ${
                  active
                    ? 'bg-slate-900 text-white dark:bg-blue-600 dark:text-white'
                    : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100'
                }`}
              >
                <span className="flex items-center gap-2.5 min-w-0">
                  <Icon className="w-4 h-4 shrink-0" />
                  <span className="truncate whitespace-nowrap">{item.label}</span>
                </span>
                {countText && (
                  <span
                    className={`font-mono text-xs tabular-nums ${
                      active
                        ? 'text-slate-200'
                        : 'text-amber-700 dark:text-amber-400'
                    }`}
                  >
                    {countText}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Bottom controls: Assistant, Backend API connector, Theme, Account Profile */}
      <div className="border-t border-slate-200 dark:border-slate-800 p-4 space-y-2.5">
        <button
          type="button"
          onClick={() => {
            onOpenAssistant();
            onCloseMobile();
          }}
          className="w-full flex items-center justify-between px-3 py-2 rounded-lg border border-blue-200 dark:border-blue-900 bg-blue-50/60 dark:bg-blue-950/30 text-xs font-semibold text-blue-800 dark:text-blue-300 hover:bg-blue-100/70 dark:hover:bg-blue-900/40 transition-colors"
        >
          <span className="flex items-center gap-2">
            <MessageSquareText className="w-3.5 h-3.5 shrink-0" />
            <span>Decision Assistant</span>
          </span>
          <span className="text-[11px] font-normal opacity-80">Ask</span>
        </button>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onToggleTheme}
            className="p-2 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600"
            aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
            title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
          >
            {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
        </div>

        <button
          type="button"
          onClick={onOpenAuthModal}
          className="w-full flex items-center gap-3 pt-1.5 text-left rounded-lg hover:bg-slate-50 dark:hover:bg-slate-800/50 p-1.5 -mx-1.5 transition-colors"
        >
          <div className="w-9 h-9 rounded-lg bg-slate-200 dark:bg-slate-800 shrink-0 flex items-center justify-center text-slate-600 dark:text-slate-300">
            <UserRound className="w-5 h-5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
              {session.name}
            </div>
            <div className="text-xs text-slate-500 dark:text-slate-400 truncate">
              {session.role} Â· Preferences
            </div>
          </div>
        </button>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 h-screen sticky top-0">
        {sidebarBody}
      </aside>

      {/* Mobile drawer overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-slate-950/40"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative w-64 max-w-[85vw] h-full z-10">
            {sidebarBody}
          </div>
        </div>
      )}
    </>
  );
};
