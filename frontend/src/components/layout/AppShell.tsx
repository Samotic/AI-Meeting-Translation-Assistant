import { Archive, CircleDot, FlaskConical, LayoutDashboard, Menu, Server, Settings, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { useBackendStatus } from '../../hooks/useBackendStatus'
import { config } from '../../lib/config'
import { cx } from '../../lib/cx'

const NAV = [
  { to: '/', label: 'Dashboard', hint: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/meeting', label: 'Live Meeting', hint: 'AI core', icon: CircleDot, end: false },
  { to: '/history', label: 'Meeting Archive', hint: 'Saved sessions', icon: Archive, end: false },
  { to: '/settings', label: 'Settings', hint: 'Privacy · backend', icon: Settings, end: false },
]

/** Original mark: a ring with a gap and a voice line through its centre. */
export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-3">
      <svg viewBox="0 0 32 32" aria-hidden className="size-8 shrink-0" fill="none">
        <circle cx="16" cy="16" r="13.5" stroke="#65D9FF" strokeOpacity=".35" strokeWidth="1.2" />
        <path d="M16 2.5a13.5 13.5 0 0 1 13.5 13.5" stroke="#65D9FF" strokeWidth="2" strokeLinecap="round" />
        <path d="M16 29.5A13.5 13.5 0 0 1 2.5 16" stroke="#78E3CC" strokeWidth="2" strokeLinecap="round" />
        <g stroke="#E4F5FF" strokeWidth="2" strokeLinecap="round">
          <path d="M10 14.5v3M13 12v8M16 10v12M19 12.5v7M22 14.5v3" />
        </g>
      </svg>
      {!compact && (
        <span className="leading-tight">
          <span className="block text-[13px] font-semibold tracking-tight text-ink">AI Meeting</span>
          <span className="hud-label block text-[9.5px]">Translation assistant</span>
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
      className={cx('inline-flex items-center gap-1.5 rounded-lg border border-line bg-card/70 px-2.5 py-1 text-xs font-medium text-muted', className)}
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
      {NAV.map(({ to, label, hint, icon: Icon, end }) => (
        <li key={to}>
          <NavLink
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cx(
                'group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors',
                isActive ? 'bg-cyan/[0.08] text-ink' : 'text-muted hover:bg-white/[0.04] hover:text-ink',
              )
            }
          >
            {({ isActive }) => (
              <>
                <span aria-hidden className={cx('absolute top-2 bottom-2 left-0 w-0.5 rounded-full transition-colors', isActive ? 'bg-cyan' : 'bg-transparent')} />
                <Icon aria-hidden className={cx('size-[18px]', isActive ? 'text-cyan' : '')} />
                <span className="flex flex-col">
                  {label}
                  <span className="text-[11px] font-normal text-faint group-hover:text-muted" aria-hidden>
                    {hint}
                  </span>
                </span>
              </>
            )}
          </NavLink>
        </li>
      ))}
    </ul>
  )
}

function ConnectionStatus() {
  const status = useBackendStatus()
  const mock = config.apiMode === 'mock'
  return (
    <div className="rounded-xl border border-line bg-card/60 p-3 text-xs" role="status" aria-live="polite">
      {mock ? (
        <>
          <p className="flex items-center gap-1.5 font-semibold text-amber-200">
            <FlaskConical aria-hidden className="size-3.5" /> Demo mode
          </p>
          <p className="mt-1 text-muted">Transcripts and translations are simulated.</p>
        </>
      ) : (
        <>
          <p className="flex items-center gap-2 font-semibold text-ink">
            <span className="relative flex size-2" aria-hidden>
              {status === 'online' && <span className="absolute inline-flex size-full animate-ping rounded-full bg-success opacity-40" />}
              <span className={cx('relative inline-flex size-2 rounded-full', status === 'online' ? 'bg-success' : status === 'offline' ? 'bg-danger' : 'bg-muted')} />
            </span>
            {status === 'online' ? 'Backend connected' : status === 'offline' ? 'Backend not reachable' : 'Checking backend…'}
          </p>
          <p className="mt-1 truncate font-mono text-faint">{config.apiBaseUrl}</p>
        </>
      )}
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
      <a href="#main" className="sr-only z-50 rounded-lg bg-cyan-hi px-3 py-2 text-[#03121d] focus:not-sr-only focus:fixed focus:top-3 focus:left-3">
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 hidden w-64 flex-col border-r border-line/80 bg-surface/70 px-4 py-6 backdrop-blur-xl lg:flex" aria-label="Main navigation">
        <div className="mb-8 px-2">
          <Logo />
        </div>
        <nav className="flex-1">
          <NavItems />
        </nav>
        <ConnectionStatus />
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
          <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setDrawerOpen(false)} aria-hidden />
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
            <ConnectionStatus />
          </nav>
        </div>
      )}

      <main id="main" className="lg:pl-64">
        <div className="mx-auto w-full max-w-[90rem] px-4 py-6 sm:px-6 lg:px-10 lg:py-10">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
