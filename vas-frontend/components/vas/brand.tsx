import { cn } from '@/lib/utils'

export function VasSymbol({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" aria-hidden="true" className={cn('size-5', className)}>
      <path
        d="M9 10.5 16 23l7-12.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="9" cy="10.5" r="2.2" fill="currentColor" />
      <circle cx="23" cy="10.5" r="2.2" fill="currentColor" />
      <circle cx="16" cy="23" r="2.2" className="fill-primary" />
    </svg>
  )
}

export function VasWordmark({ collapsed = false }: { collapsed?: boolean }) {
  return (
    <span className="flex items-center gap-2.5 text-foreground">
      <VasSymbol />
      {!collapsed && (
        <span className="font-mono text-[13px] font-medium tracking-[0.28em]">VAS</span>
      )}
      <span className="sr-only">VAS home</span>
    </span>
  )
}
