'use client'

import type { ChatStatus, UIMessage } from 'ai'
import { Check, Copy, FileText, RotateCcw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Streamdown } from 'streamdown'
import { cn } from '@/lib/utils'

function textOf(message: UIMessage) {
  return message.parts
    .filter((p): p is Extract<typeof p, { type: 'text' }> => p.type === 'text')
    .map((p) => p.text)
    .join('')
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <button
      type="button"
      onClick={async () => {
        await navigator.clipboard.writeText(text)
        setCopied(true)
        setTimeout(() => setCopied(false), 1500)
      }}
      className="flex h-7 items-center gap-1.5 rounded-md px-2 text-xs text-muted-foreground transition-colors hover:bg-interactive hover:text-foreground"
    >
      {copied ? <Check className="size-3.5" aria-hidden="true" /> : <Copy className="size-3.5" aria-hidden="true" />}
      {copied ? 'Copied' : 'Copy'}
    </button>
  )
}

function UserMessage({ message }: { message: UIMessage }) {
  const files = message.parts.filter((p) => p.type === 'file')
  const text = textOf(message)
  return (
    <div className="flex flex-col items-end gap-2">
      {files.length > 0 && (
        <ul className="flex flex-wrap justify-end gap-2" aria-label="Attached files">
          {files.map((f, i) =>
            f.type === 'file' && f.mediaType.startsWith('image/') ? (
              <li key={i}>
                <img
                  src={f.url}
                  alt={f.filename ?? 'Attached image'}
                  className="h-24 w-auto rounded-md border border-border object-cover"
                />
              </li>
            ) : f.type === 'file' ? (
              <li
                key={i}
                className="flex items-center gap-2 rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-muted-foreground"
              >
                <FileText className="size-3.5" aria-hidden="true" />
                {f.filename ?? f.mediaType}
              </li>
            ) : null,
          )}
        </ul>
      )}
      {text && (
        <p className="max-w-[85%] rounded-lg bg-interactive px-3.5 py-2 text-[15px] leading-relaxed whitespace-pre-wrap text-foreground">
          {text}
        </p>
      )}
    </div>
  )
}

function AssistantMessage({
  message,
  streaming,
  isLast,
  onRetry,
}: {
  message: UIMessage
  streaming: boolean
  isLast: boolean
  onRetry: () => void
}) {
  const text = textOf(message)
  return (
    <div className="group flex flex-col gap-1">
      <div className="vas-prose">
        <Streamdown isAnimating={streaming}>{text}</Streamdown>
      </div>
      {!streaming && text && (
        <div
          className={cn(
            'flex items-center gap-1 transition-opacity',
            isLast ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100',
          )}
        >
          <CopyButton text={text} />
          {isLast && (
            <button
              type="button"
              onClick={onRetry}
              className="flex h-7 items-center gap-1.5 rounded-md px-2 text-xs text-muted-foreground transition-colors hover:bg-interactive hover:text-foreground"
            >
              <RotateCcw className="size-3.5" aria-hidden="true" />
              Retry
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export function MessageList({
  messages,
  status,
  error,
  onRetry,
}: {
  messages: UIMessage[]
  status: ChatStatus
  error?: Error
  onRetry: () => void
}) {
  const end = useRef<HTMLDivElement>(null)
  const last = messages[messages.length - 1]

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [messages, status])

  return (
    <div className="flex flex-col gap-8" aria-live="polite" aria-busy={status === 'streaming'}>
      {messages.map((m, i) =>
        m.role === 'user' ? (
          <UserMessage key={m.id} message={m} />
        ) : (
          <AssistantMessage
            key={m.id}
            message={m}
            streaming={status === 'streaming' && i === messages.length - 1}
            isLast={i === messages.length - 1}
            onRetry={onRetry}
          />
        ),
      )}
      {status === 'submitted' && last?.role === 'user' && (
        <p className="font-mono text-xs text-muted-foreground">Waiting for the first response tokens…</p>
      )}
      {status === 'error' && (
        <div role="alert" className="flex flex-col gap-2 rounded-lg border border-destructive/40 px-4 py-3">
          <p className="text-sm text-foreground">The response could not be completed.</p>
          <p className="font-mono text-xs text-muted-foreground">{error?.message ?? 'Unknown network error'}</p>
          <button
            type="button"
            onClick={onRetry}
            className="flex h-7 w-fit items-center gap-1.5 rounded-md bg-interactive px-2.5 text-xs text-foreground hover:bg-border-strong"
          >
            <RotateCcw className="size-3.5" aria-hidden="true" />
            Try again
          </button>
        </div>
      )}
      <div ref={end} />
    </div>
  )
}
