'use client'

import { ChevronRight, Home, Menu, PanelLeftClose, PanelLeftOpen, Plus, X } from 'lucide-react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useEffect, useState, type ReactNode } from 'react'
import { sections, type Section } from '@/lib/vas/navigation'
import { cn } from '@/lib/utils'
import { VasWordmark } from './brand'

function NavLink({
  href,
  label,
  icon: Icon,
  collapsed,
  active,
  onNavigate,
}: {
  href: string
  label: string
  icon: Section['icon']
  collapsed: boolean
  active: boolean
  onNavigate?: () => void
}) {
  return (
    <Link
      href={href}
      onClick={onNavigate}
      aria-current={active ? 'page' : undefined}
      title={collapsed ? label : undefined}
      className={cn(
        'flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px] transition-colors duration-150',
        active
          ? 'bg-interactive text-foreground'
          : 'text-muted-foreground hover:bg-elevated hover:text-foreground',
        collapsed && 'justify-center px-0',
      )}
    >
      <Icon className="size-4 shrink-0" aria-hidden="true" />
      {collapsed ? <span className="sr-only">{label}</span> : <span className="truncate">{label}</span>}
    </Link>
  )
}

function Group({
  label,
  collapsed,
  defaultOpen,
  children,
}: {
  label: string
  collapsed: boolean
  defaultOpen: boolean
  children: ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)
  if (collapsed) return <div className="flex flex-col gap-px border-t border-border pt-2">{children}</div>
  return (
    <div className="flex flex-col gap-px">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex h-7 items-center gap-1 px-2 text-[11px] font-medium tracking-wide text-subtle-foreground uppercase hover:text-muted-foreground"
      >
        <ChevronRight
          className={cn('size-3 transition-transform duration-150', open && 'rotate-90')}
          aria-hidden="true"
        />
        {label}
      </button>
      {open && <div className="flex flex-col gap-px">{children}</div>}
    </div>
  )
}

function SidebarContent({
  collapsed,
  onToggle,
  onNavigate,
}: {
  collapsed: boolean
  onToggle?: () => void
  onNavigate?: () => void
}) {
  const pathname = usePathname()
  const is = (href: string) => pathname === href
  const primary = sections.filter((s) => s.group === 'primary')
  const workspaces = sections.filter((s) => s.group === 'workspace')
  const management = sections.filter((s) => s.group === 'management')
  const inGroup = (list: Section[]) => list.some((s) => pathname === `/${s.slug}`)

  return (
    <div className="flex h-full flex-col gap-4 px-2 py-3">
      <div className={cn('flex h-8 items-center', collapsed ? 'justify-center' : 'justify-between pl-2')}>
        {!collapsed && (
          <Link href="/" onClick={onNavigate} className="rounded-sm">
            <VasWordmark />
          </Link>
        )}
        {onToggle && (
          <button
            type="button"
            onClick={onToggle}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={`${collapsed ? 'Expand' : 'Collapse'} sidebar (Ctrl+B)`}
            className="flex size-8 items-center justify-center rounded-md text-subtle-foreground transition-colors hover:bg-elevated hover:text-foreground"
          >
            {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
          </button>
        )}
      </div>

      <nav aria-label="Primary" className="flex flex-col gap-px">
        <a
          href="/"
          title={collapsed ? 'New conversation' : undefined}
          className={cn(
            'mb-2 flex h-8 items-center gap-2.5 rounded-md border border-border-strong px-2 text-[13px] text-foreground transition-colors hover:bg-elevated',
            collapsed && 'justify-center px-0',
          )}
        >
          <Plus className="size-4 shrink-0" aria-hidden="true" />
          {collapsed ? <span className="sr-only">New conversation</span> : 'New conversation'}
        </a>
        <NavLink href="/" label="Home" icon={Home} collapsed={collapsed} active={is('/')} onNavigate={onNavigate} />
        {primary.map((s) => (
          <NavLink
            key={s.slug}
            href={`/${s.slug}`}
            label={s.label}
            icon={s.icon}
            collapsed={collapsed}
            active={is(`/${s.slug}`)}
            onNavigate={onNavigate}
          />
        ))}
      </nav>

      <nav aria-label="Workspaces" className="flex flex-col">
        <Group label="Workspaces" collapsed={collapsed} defaultOpen>
          {workspaces.map((s) => (
            <NavLink
              key={s.slug}
              href={`/${s.slug}`}
              label={s.label}
              icon={s.icon}
              collapsed={collapsed}
              active={is(`/${s.slug}`)}
              onNavigate={onNavigate}
            />
          ))}
        </Group>
      </nav>

      <nav aria-label="System" className="flex flex-col">
        <Group label="System" collapsed={collapsed} defaultOpen={inGroup(management)}>
          {management.map((s) => (
            <NavLink
              key={s.slug}
              href={`/${s.slug}`}
              label={s.label}
              icon={s.icon}
              collapsed={collapsed}
              active={is(`/${s.slug}`)}
              onNavigate={onNavigate}
            />
          ))}
        </Group>
      </nav>
    </div>
  )
}

export function AppShell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const pathname = usePathname()

  useEffect(() => setMobileOpen(false), [pathname])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault()
        setCollapsed((c) => !c)
      }
      if (e.key === 'Escape') setMobileOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-elevated focus:px-3 focus:py-2 focus:text-sm"
      >
        Skip to content
      </a>

      <aside
        className={cn(
          'hidden shrink-0 overflow-y-auto border-r border-border bg-surface transition-[width] duration-200 ease-out-quiet md:block',
          collapsed ? 'w-14' : 'w-60',
        )}
      >
        <SidebarContent collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button
            type="button"
            className="absolute inset-0 bg-background/70 animate-in fade-in duration-150"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
          />
          <div className="absolute inset-y-0 left-0 w-72 overflow-y-auto border-r border-border bg-surface animate-in slide-in-from-left duration-200">
            <SidebarContent collapsed={false} onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center justify-between border-b border-border px-3 md:hidden">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
            className="flex size-9 items-center justify-center rounded-md text-muted-foreground hover:bg-elevated hover:text-foreground"
          >
            {mobileOpen ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
          <Link href="/" className="rounded-sm">
            <VasWordmark />
          </Link>
          <span className="size-9" aria-hidden="true" />
        </header>
        <main id="main" className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          {children}
        </main>
      </div>
    </div>
  )
}
