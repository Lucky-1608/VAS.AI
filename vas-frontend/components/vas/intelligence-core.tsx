'use client'

import dynamic from 'next/dynamic'
import { useEffect, useRef, useState, useSyncExternalStore, type RefObject } from 'react'
import { coreStateLabel, type CoreState } from '@/lib/vas/core-state'
import { cn } from '@/lib/utils'

const CoreCanvas = dynamic(() => import('./core-canvas'), { ssr: false })

function subscribeReducedMotion(cb: () => void) {
  const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
  mq.addEventListener('change', cb)
  return () => mq.removeEventListener('change', cb)
}

function useReducedMotion() {
  return useSyncExternalStore(
    subscribeReducedMotion,
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    () => false,
  )
}

let webglSupport: boolean | null = null
function supportsWebGL() {
  if (webglSupport !== null) return webglSupport
  try {
    const canvas = document.createElement('canvas')
    webglSupport = !!(canvas.getContext('webgl2') || canvas.getContext('webgl'))
  } catch {
    webglSupport = false
  }
  return webglSupport
}

const fallbackTone: Record<CoreState, string> = {
  idle: 'text-muted-foreground',
  listening: 'text-foreground',
  understanding: 'text-primary',
  responding: 'text-primary',
  completed: 'text-success',
  error: 'text-destructive',
}

function CoreFallback({ state }: { state: CoreState }) {
  return (
    <svg viewBox="0 0 200 200" aria-hidden="true" className={cn('size-full', fallbackTone[state])}>
      {Array.from({ length: 7 }).map((_, i) => (
        <ellipse
          key={i}
          cx="100"
          cy="100"
          rx={70 - i * 4}
          ry={70 - i * 9}
          fill="none"
          stroke="currentColor"
          strokeOpacity={0.12 + i * 0.05}
          strokeWidth="0.75"
          transform={`rotate(${i * 26} 100 100)`}
        />
      ))}
      <circle cx="100" cy="100" r="3" fill="currentColor" />
    </svg>
  )
}

export function IntelligenceCore({
  state,
  amplitudeRef,
  size = 'large',
  className,
}: {
  state: CoreState
  amplitudeRef: RefObject<number>
  size?: 'large' | 'compact'
  className?: string
}) {
  const container = useRef<HTMLDivElement>(null)
  const reducedMotion = useReducedMotion()
  const [visible, setVisible] = useState(true)
  const [pageVisible, setPageVisible] = useState(true)
  const webgl = useSyncExternalStore(
    () => () => {},
    supportsWebGL,
    () => true,
  )

  useEffect(() => {
    const el = container.current
    if (!el) return
    const io = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting))
    io.observe(el)
    const onVisibility = () => setPageVisible(document.visibilityState === 'visible')
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      io.disconnect()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [])

  return (
    <div
      ref={container}
      role="img"
      aria-label={`VAS status: ${coreStateLabel[state]}`}
      className={cn(
        'relative',
        size === 'large' ? 'size-64 md:size-80' : 'size-9',
        className,
      )}
    >
      {webgl && size === 'large' ? (
        <CoreCanvas
          state={state}
          amplitudeRef={amplitudeRef}
          active={visible && pageVisible}
          reducedMotion={reducedMotion}
        />
      ) : (
        <CoreFallback state={state} />
      )}
    </div>
  )
}
