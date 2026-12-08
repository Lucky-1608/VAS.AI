import type { ChatStatus } from 'ai'

export type CoreState = 'idle' | 'listening' | 'understanding' | 'responding' | 'completed' | 'error'

export const coreStateLabel: Record<CoreState, string> = {
  idle: 'Ready',
  listening: 'Listening',
  understanding: 'Understanding',
  responding: 'Responding',
  completed: 'Completed',
  error: 'Error',
}

export function deriveCoreState({
  status,
  listening,
  justCompleted,
}: {
  status: ChatStatus
  listening: boolean
  justCompleted: boolean
}): CoreState {
  if (listening) return 'listening'
  if (status === 'submitted') return 'understanding'
  if (status === 'streaming') return 'responding'
  if (status === 'error') return 'error'
  if (justCompleted) return 'completed'
  return 'idle'
}

/** Shader targets per state. Values are interpolated every frame, never jumped. */
export const coreTargets: Record<
  CoreState,
  { energy: number; order: number; contraction: number; warm: number; danger: number }
> = {
  idle: { energy: 0.18, order: 0.0, contraction: 0.0, warm: 0, danger: 0 },
  listening: { energy: 0.3, order: 0.0, contraction: 0.0, warm: 0, danger: 0 },
  understanding: { energy: 0.45, order: 0.35, contraction: 0.22, warm: 0, danger: 0 },
  responding: { energy: 0.7, order: 0.6, contraction: 0.05, warm: 0, danger: 0 },
  completed: { energy: 0.25, order: 0.85, contraction: 0.0, warm: 0, danger: 0 },
  error: { energy: 0.12, order: 0.2, contraction: 0.1, warm: 0, danger: 1 },
}
