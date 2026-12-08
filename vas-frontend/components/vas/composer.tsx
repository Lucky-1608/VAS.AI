'use client'

import { ArrowUp, FileText, Mic, Paperclip, Square, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { useVoiceInput } from '@/hooks/use-voice-input'
import { cn } from '@/lib/utils'

const ACCEPT = 'image/*,application/pdf,text/plain,text/markdown,text/csv'
const MAX_FILES = 6
const MAX_BYTES = 10 * 1024 * 1024

export interface ComposerHandle {
  amplitudeRef: RefObject<number>
}

function toFileList(files: File[]) {
  const dt = new DataTransfer()
  files.forEach((f) => dt.items.add(f))
  return dt.files
}

export function Composer({
  busy,
  onSubmit,
  onStop,
  onListeningChange,
  amplitudeRef,
  autoFocus,
  variant,
}: {
  busy: boolean
  onSubmit: (text: string, files?: FileList) => void
  onStop: () => void
  onListeningChange: (listening: boolean) => void
  amplitudeRef: RefObject<number>
  autoFocus?: boolean
  variant: 'idle' | 'active'
}) {
  const [text, setText] = useState('')
  const [interim, setInterim] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [notice, setNotice] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  const voice = useVoiceInput(
    useCallback((chunk: string, final: boolean) => {
      if (final) {
        setText((t) => (t ? `${t.trimEnd()} ${chunk.trim()}` : chunk.trim()))
        setInterim('')
      } else {
        setInterim(chunk)
      }
    }, []),
  )

  const listening = voice.status === 'listening'

  useEffect(() => {
    onListeningChange(listening)
  }, [listening, onListeningChange])

  // Mirror the real mic amplitude into the shared ref the core reads each frame.
  useEffect(() => {
    if (!listening) return
    let raf = 0
    const loop = () => {
      amplitudeRef.current = voice.amplitudeRef.current
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => {
      cancelAnimationFrame(raf)
      amplitudeRef.current = 0
    }
  }, [listening, amplitudeRef, voice.amplitudeRef])

  useEffect(() => {
    if (voice.status === 'denied') setNotice('Microphone access was blocked. Allow it in your browser settings to use voice.')
    else if (voice.status === 'unsupported') setNotice('This browser does not support microphone input.')
    else if (voice.status === 'error') setNotice('The microphone could not be started.')
  }, [voice.status])

  useEffect(() => {
    const el = textarea.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`
  }, [text, interim])

  function addFiles(incoming: FileList | File[]) {
    const list = Array.from(incoming)
    const accepted = list.filter((f) => f.size <= MAX_BYTES)
    if (accepted.length < list.length) setNotice('Files larger than 10 MB were skipped.')
    else setNotice(null)
    setFiles((prev) => [...prev, ...accepted].slice(0, MAX_FILES))
  }

  function submit() {
    const value = text.trim()
    if ((!value && files.length === 0) || busy) return
    if (listening) voice.stop()
    onSubmit(value, files.length ? toFileList(files) : undefined)
    setText('')
    setInterim('')
    setFiles([])
    setNotice(null)
  }

  const canSend = (text.trim().length > 0 || files.length > 0) && !busy

  return (
    <div className="flex w-full flex-col gap-2">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files)
        }}
        className={cn(
          'flex flex-col rounded-xl border bg-elevated transition-colors duration-150',
          dragging ? 'border-primary' : 'border-border-strong focus-within:border-subtle-foreground',
        )}
      >
        {files.length > 0 && (
          <ul className="flex flex-wrap gap-2 px-3 pt-3" aria-label="Attachments">
            {files.map((file, i) => (
              <li
                key={`${file.name}-${i}`}
                className="flex max-w-56 items-center gap-2 rounded-md border border-border bg-surface py-1 pr-1 pl-2 text-xs text-muted-foreground"
              >
                <FileText className="size-3.5 shrink-0" aria-hidden="true" />
                <span className="truncate">{file.name}</span>
                <button
                  type="button"
                  onClick={() => setFiles((prev) => prev.filter((_, j) => j !== i))}
                  className="rounded-sm p-0.5 hover:bg-interactive hover:text-foreground"
                  aria-label={`Remove ${file.name}`}
                >
                  <X className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}

        <label htmlFor="vas-composer" className="sr-only">
          Message VAS
        </label>
        <textarea
          id="vas-composer"
          ref={textarea}
          autoFocus={autoFocus}
          rows={variant === 'idle' ? 2 : 1}
          value={interim ? `${text}${text ? ' ' : ''}${interim}` : text}
          onChange={(e) => {
            setInterim('')
            setText(e.target.value)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              if (e.nativeEvent.isComposing || e.keyCode === 229) return
              e.preventDefault()
              submit()
            }
            if (e.key === 'Escape' && busy) onStop()
          }}
          placeholder={listening ? 'Listening…' : 'Give VAS a goal, question or task'}
          className="max-h-60 resize-none bg-transparent px-4 pt-3.5 pb-1 text-[15px] leading-relaxed text-foreground placeholder:text-subtle-foreground focus:outline-none"
        />

        <div className="flex items-center justify-between gap-2 px-2 pb-2">
          <div className="flex items-center gap-0.5">
            <input
              ref={fileInput}
              type="file"
              multiple
              accept={ACCEPT}
              className="sr-only"
              tabIndex={-1}
              onChange={(e) => {
                if (e.target.files) addFiles(e.target.files)
                e.target.value = ''
              }}
            />
            <button
              type="button"
              onClick={() => fileInput.current?.click()}
              className="flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-interactive hover:text-foreground"
              aria-label="Attach files"
              title="Attach images, PDFs or text files"
            >
              <Paperclip className="size-4" />
            </button>
            <button
              type="button"
              onClick={() => (listening ? voice.stop() : voice.start())}
              aria-pressed={listening}
              aria-label={listening ? 'Stop voice input' : 'Start voice input'}
              className={cn(
                'flex h-8 items-center gap-2 rounded-md px-2 transition-colors',
                listening
                  ? 'bg-interactive text-foreground'
                  : 'text-muted-foreground hover:bg-interactive hover:text-foreground',
              )}
            >
              <Mic className="size-4" />
              {listening && (
                <>
                  <span className="relative flex size-1.5" aria-hidden="true">
                    <span className="absolute inline-flex size-full animate-ping rounded-full bg-destructive opacity-60" />
                    <span className="relative inline-flex size-1.5 rounded-full bg-destructive" />
                  </span>
                  <span className="flex h-4 items-end gap-px" aria-hidden="true">
                    {voice.levels.map((l, i) => (
                      <span
                        key={i}
                        className="w-0.5 rounded-full bg-foreground/80"
                        style={{ height: `${Math.max(8, l * 100)}%` }}
                      />
                    ))}
                  </span>
                  <span className="sr-only">Recording</span>
                </>
              )}
            </button>
          </div>

          <div className="flex items-center gap-2">
            <span className="hidden font-mono text-[11px] text-subtle-foreground sm:inline">
              {busy ? 'Esc to stop' : 'Enter to send · Shift+Enter for new line'}
            </span>
            {busy ? (
              <button
                type="button"
                onClick={onStop}
                className="flex size-8 items-center justify-center rounded-md bg-interactive text-foreground transition-colors hover:bg-border-strong"
                aria-label="Stop response"
              >
                <Square className="size-3.5 fill-current" />
              </button>
            ) : (
              <button
                type="submit"
                disabled={!canSend}
                className="flex size-8 items-center justify-center rounded-md bg-foreground text-background transition-opacity disabled:opacity-30"
                aria-label="Send message"
              >
                <ArrowUp className="size-4" />
              </button>
            )}
          </div>
        </div>
      </form>
      {(notice || (listening && !voice.transcriptionAvailable)) && (
        <p role="status" className="px-1 text-xs text-muted-foreground">
          {notice ??
            'Recording works, but this browser has no speech recognition, so your words will not be transcribed. Try Chrome or Edge, or type instead.'}
        </p>
      )}
    </div>
  )
}
