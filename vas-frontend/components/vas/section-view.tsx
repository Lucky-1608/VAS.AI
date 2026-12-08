import Link from 'next/link'
import type { ReactNode } from 'react'
import type { Section } from '@/lib/vas/navigation'

const groupLabel: Record<Section['group'], string> = {
  primary: 'VAS',
  workspace: 'Workspace',
  management: 'System',
}

const hasLocalData = new Set(['system', 'models'])

export function SectionView({
  section,
  backendConfigured,
  children,
}: {
  section: Section
  backendConfigured: boolean
  children?: ReactNode
}) {
  const Icon = section.icon
  const local = hasLocalData.has(section.slug)

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-8 px-4 py-8 md:px-8 md:py-12 animate-in fade-in duration-300">
      <header className="flex flex-col gap-2 border-b border-border pb-6">
        <p className="font-mono text-[11px] tracking-[0.18em] text-subtle-foreground uppercase">
          {groupLabel[section.group]}
        </p>
        <div className="flex items-center gap-3">
          <Icon className="size-5 text-muted-foreground" aria-hidden="true" />
          <h1 className="text-xl font-medium tracking-tight text-foreground">{section.label}</h1>
        </div>
        <p className="max-w-prose text-sm leading-relaxed text-muted-foreground text-pretty">{section.summary}</p>
      </header>

      {children && <section className="flex flex-col gap-3">{children}</section>}

      {!local && (
        <section aria-labelledby="status-heading" className="grid gap-8 md:grid-cols-[1fr_16rem]">
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-2">
              <span className="size-1.5 rounded-full bg-warning" aria-hidden="true" />
              <h2 id="status-heading" className="text-sm font-medium text-foreground">
                {backendConfigured ? 'No contract mapped for this view' : 'Not connected'}
              </h2>
            </div>
            <p className="max-w-prose text-sm leading-relaxed text-muted-foreground text-pretty">
              {backendConfigured
                ? 'A VAS backend URL is configured, but this view has no API contract wired to it yet, so there is nothing real to show.'
                : 'This view reads from the VAS backend, which is not connected to this frontend. Nothing here is simulated, so it stays empty until a backend is connected.'}
            </p>
            <p className="max-w-prose text-sm leading-relaxed text-muted-foreground text-pretty">
              You can still give VAS goals in the{' '}
              <Link href="/" className="text-foreground underline underline-offset-4 hover:text-primary">
                Command Center
              </Link>
              ; conversation is live.
            </p>
          </div>
          <div className="flex flex-col gap-2">
            <h3 className="text-xs text-subtle-foreground">Available once connected</h3>
            <ul className="flex flex-col border-t border-border">
              {section.capabilities.map((c) => (
                <li key={c} className="border-b border-border py-2 text-sm text-muted-foreground">
                  {c}
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}
    </div>
  )
}
