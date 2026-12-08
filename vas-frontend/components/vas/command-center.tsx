'use client'

import { useChat } from '@ai-sdk/react'
import { Plus } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { coreStateLabel, deriveCoreState } from '@/lib/vas/core-state'
import { cn } from '@/lib/utils'
import { Composer } from './composer'
import { IntelligenceCore } from './intelligence-core'
import { MessageList } from './message-list'

const suggestions = [
  'Draft a plan to migrate a REST API to typed contracts',
  'Explain the trade-offs between SSE and WebSockets',
  'Review this document and extract the key decisions',
]

function greeting() {
  const h = new Date().getHours()
  if (h < 5) return 'Working late.'
  if (h < 12) return 'Good morning.'
  if (h < 18) return 'Good afternoon.'
  return 'Good evening.'
}

export function CommandCenter() {
  const { messages, sendMessage, status, stop, regenerate, error, setMessages } = useChat()
  const [listening, setListening] = useState(false)
  const [justCompleted, setJustCompleted] = useState(false)
  const [hello, setHello] = useState<string | null>(null)
  const amplitudeRef = useRef(0)
  const prevStatus = useRef(status)

  useEffect(() => setHello(greeting()), [])

  useEffect(() => {
    const was = prevStatus.current
    prevStatus.current = status
    if (was === 'streaming' && status === 'ready') {
      setJustCompleted(true)
      const t = setTimeout(() => setJustCompleted(false), 1800)
      return () => clearTimeout(t)
    }
  }, [status])

  const state = deriveCoreState({ status, listening, justCompleted })
  const busy = status === 'submitted' || status === 'streaming'
  const active = messages.length > 0
  const onListeningChange = useCallback((v: boolean) => setListening(v), [])
  const submit = (text: string, files?: FileList) =>
    sendMessage(files ? { text, files } : { text })

  if (!active) {
    return (
      <div className="flex min-h-full flex-1 flex-col items-center justify-center px-4 py-10 animate-in fade-in duration-500">
        <div className="flex w-full max-w-2xl flex-col items-center gap-8">
          <div className="flex flex-col items-center gap-2">
            <IntelligenceCore state={state} amplitudeRef={amplitudeRef} />
            <p className="font-mono text-[11px] tracking-[0.2em] text-subtle-foreground uppercase" aria-hidden="true">
              {coreStateLabel[state]}
            </p>
          </div>
          <div className="flex flex-col items-center gap-1.5 text-center">
            <h1 className="text-2xl font-medium tracking-tight text-balance text-foreground">
              {hello ?? '\u00a0'}
            </h1>
            <p className="text-sm text-muted-foreground text-pretty">What should VAS work on?</p>
          </div>
          <Composer
            variant="idle"
            busy={busy}
            onSubmit={submit}
            onStop={stop}
            onListeningChange={onListeningChange}
            amplitudeRef={amplitudeRef}
            autoFocus
          />
          <ul className="flex w-full flex-col gap-px overflow-hidden rounded-lg border border-border" aria-label="Suggestions">
            {suggestions.map((s) => (
              <li key={s}>
                <button
                  type="button"
                  onClick={() => submit(s)}
                  className="flex w-full items-center justify-between gap-4 bg-surface px-4 py-2.5 text-left text-sm text-muted-foreground transition-colors hover:bg-elevated hover:text-foreground"
                >
                  <span className="text-pretty">{s}</span>
                  <span className="font-mono text-xs text-subtle-foreground" aria-hidden="true">
                    {'↵'}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col animate-in fade-in duration-300">
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-border px-4 md:px-6">
        <div className="flex items-center gap-3">
          <IntelligenceCore state={state} amplitudeRef={amplitudeRef} size="compact" />
          <div className="flex flex-col leading-tight">
            <span className="text-sm text-foreground">Conversation</span>
            <span
              className={cn(
                'font-mono text-[11px]',
                state === 'error' ? 'text-destructive' : busy ? 'text-primary' : 'text-subtle-foreground',
              )}
            >
              {coreStateLabel[state]}
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            stop()
            setMessages([])
          }}
          className="flex h-8 items-center gap-1.5 rounded-md px-2.5 text-sm text-muted-foreground transition-colors hover:bg-interactive hover:text-foreground"
        >
          <Plus className="size-4" aria-hidden="true" />
          New
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-3xl px-4 py-8 md:px-6">
          <MessageList messages={messages} status={status} error={error} onRetry={() => regenerate()} />
        </div>
      </div>

      <div className="shrink-0 px-4 pb-4 md:px-6">
        <div className="mx-auto w-full max-w-3xl">
          <Composer
            variant="active"
            busy={busy}
            onSubmit={submit}
            onStop={stop}
            onListeningChange={onListeningChange}
            amplitudeRef={amplitudeRef}
            autoFocus
          />
        </div>
      </div>
    </div>
  )
}
