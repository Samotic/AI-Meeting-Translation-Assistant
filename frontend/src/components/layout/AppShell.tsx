import { FlaskConical, History, LayoutDashboard, Menu, Mic, Server, Settings, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { config } from '../../lib/config'
import { cx } from '../../lib/cx'

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/meeting', label: 'Live Meeting', icon: Mic, end: false },
  { to: '/history', label: 'Meeting History', icon: History, end: false },
]

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-3">
      <svg viewBox="0 0 32 32" aria-hidden className="size-8 shrink-0">
        <g strokeLinecap="round" strokeWidth="2.6">
          <path d="M5 13v6" stroke="#38BDF8" />
          <path d="M10 9v14" stroke="#38BDF8" />
          <path d="M16 5v22" stroke="#6366F1" />
          <path d="M22 10v12" stroke="#8B5CF6" />
          <path d="M27 13v6" stroke="#8B5CF6" />
        </g>
      </svg>
      {!compact && (
        <span className="text-[13px] leading-tight font-semibold">
          AI Meeting
          <br />
          Translation Assistant
        </span>
      )}
    </span>
  )
}

/** Honest backend indicator: says which adapter is in use, not that anything is "ready". */
export function ModeBadge({ className }: { className?: string }) {
  if (config.apiMode === 'mock') {
    return (
      <span
        className={cx('inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-400/10 px-2.5 py-1 text-xs font-medium text-amber-200', className)}
        title="Results are simulated by the built-in demo adapter. No speech recognition or translation runs."
      >
        <FlaskConical aria-hidden className="size-3.5" />
        Demo mode · simulated results
      </span>
    )
  }
  return (
    <span
      className={cx('inline-flex items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1 text-xs font-medium text-muted', className)}
      title={`Requests go to ${config.apiBaseUrl}`}
    >
      <Server aria-hidden className="size-3.5" />
      Backend: <span className="font-mono text-ink/80">{config.apiBaseUrl.replace(/^https?:\/\//, '')}</span>
    </span>
  )
}

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <ul className="space-y-1">
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <li key={to}>
          <NavLink
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cx(
                'flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors',
                isActive
                  ? 'bg-gradient-to-r from-indigo-500/90 to-violet-500/80 text-white shadow-[0_6px_24px_-12px_rgba(99,102,241,.9)]'
                  : 'text-slate-300 hover:bg-white/5 hover:text-ink',
              )
            }
          >
            <Icon aria-hidden className="size-[18px]" />
            {label}
          </NavLink>
        </li>
      ))}
    </ul>
  )
}

function SidebarFooter({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="space-y-3 border-t border-line pt-4">
      <NavLink
        to="/settings"
        onClick={onNavigate}
        className={({ isActive }) =>
          cx('flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium', isActive ? 'bg-white/10 text-ink' : 'text-slate-300 hover:bg-white/5 hover:text-ink')
        }
      >
        <Settings aria-hidden className="size-[18px]" />
        Settings
      </NavLink>
      <div className="rounded-xl border border-line bg-card/70 p-3 text-xs">
        {config.apiMode === 'mock' ? (
          <>
            <p className="flex items-center gap-1.5 font-semibold text-amber-200">
              <FlaskConical aria-hidden className="size-3.5" /> Demo mode
            </p>
            <p className="mt-1 text-muted">Transcripts and translations are simulated.</p>
          </>
        ) : (
          <>
            <p className="flex items-center gap-1.5 font-semibold text-ink">
              <Server aria-hidden className="size-3.5" /> Live backend
            </p>
            <p className="mt-1 truncate font-mono text-muted">{config.apiBaseUrl}</p>
          </>
        )}
      </div>
    </div>
  )
}

export function AppShell() {
  const [drawerOpen, setDrawerOpen] = useState(false)

  useEffect(() => {
    if (!drawerOpen) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setDrawerOpen(false)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [drawerOpen])

  return (
    <div className="app-backdrop min-h-dvh">
      <a href="#main" className="sr-only z-50 rounded-lg bg-accent px-3 py-2 focus:not-sr-only focus:fixed focus:top-3 focus:left-3">
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 hidden w-64 flex-col border-r border-line bg-[#0a0f1e]/90 px-4 py-6 lg:flex" aria-label="Main navigation">
        <div className="mb-8 px-2">
          <Logo />
        </div>
        <nav className="flex-1">
          <NavItems />
        </nav>
        <SidebarFooter />
      </aside>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-bg/85 px-4 py-3 backdrop-blur lg:hidden">
        <Logo />
        <button
          type="button"
          onClick={() => setDrawerOpen(true)}
          className="rounded-lg p-2 text-muted hover:bg-white/5 hover:text-ink"
          aria-label="Open navigation"
          aria-expanded={drawerOpen}
          aria-controls="mobile-nav"
        >
          <Menu aria-hidden className="size-5" />
        </button>
      </header>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setDrawerOpen(false)} aria-hidden />
          <nav id="mobile-nav" aria-label="Main navigation" className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col border-r border-line bg-surface px-4 py-5">
            <div className="mb-6 flex items-center justify-between px-2">
              <Logo />
              <button type="button" onClick={() => setDrawerOpen(false)} className="rounded-lg p-2 text-muted hover:text-ink" aria-label="Close navigation">
                <X aria-hidden className="size-5" />
              </button>
            </div>
            <div className="flex-1">
              <NavItems onNavigate={() => setDrawerOpen(false)} />
            </div>
            <SidebarFooter onNavigate={() => setDrawerOpen(false)} />
          </nav>
        </div>
      )}

      <main id="main" className="lg:pl-64">
        <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-10 lg:py-10">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
