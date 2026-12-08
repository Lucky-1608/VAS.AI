'use client'

import { useCallback, useEffect, useRef, useState } from 'react'

type VoiceStatus = 'off' | 'requesting' | 'listening' | 'denied' | 'unsupported' | 'error'

interface SpeechRecognitionResultLike {
  isFinal: boolean
  0: { transcript: string }
}
interface SpeechRecognitionEventLike {
  resultIndex: number
  results: ArrayLike<SpeechRecognitionResultLike>
}
interface SpeechRecognitionLike {
  continuous: boolean
  interimResults: boolean
  lang: string
  onresult: ((e: SpeechRecognitionEventLike) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
}
type SpeechRecognitionCtor = new () => SpeechRecognitionLike

function getRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor
    webkitSpeechRecognition?: SpeechRecognitionCtor
  }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

/**
 * Captures the real microphone signal. `amplitudeRef` holds RMS level (0–1) for the
 * core and waveform; `levels` is a low-rate snapshot for the visible meter.
 * Transcription uses the browser's speech recognition when present; otherwise the
 * caller is told it is unavailable rather than shown placeholder text.
 */
export function useVoiceInput(onTranscript: (text: string, final: boolean) => void) {
  const [status, setStatus] = useState<VoiceStatus>('off')
  const [levels, setLevels] = useState<number[]>(() => Array(24).fill(0))
  const [transcriptionAvailable] = useState(() => getRecognitionCtor() !== null)
  const amplitudeRef = useRef(0)
  const cleanupRef = useRef<(() => void) | null>(null)
  const onTranscriptRef = useRef(onTranscript)
  onTranscriptRef.current = onTranscript

  const stop = useCallback(() => {
    cleanupRef.current?.()
    cleanupRef.current = null
    amplitudeRef.current = 0
    setLevels(Array(24).fill(0))
    setStatus((s) => (s === 'listening' || s === 'requesting' ? 'off' : s))
  }, [])

  const start = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatus('unsupported')
      return
    }
    setStatus('requesting')
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (err) {
      setStatus(err instanceof DOMException && err.name === 'NotAllowedError' ? 'denied' : 'error')
      return
    }

    const ctx = new AudioContext()
    const source = ctx.createMediaStreamSource(stream)
    const analyser = ctx.createAnalyser()
    analyser.fftSize = 1024
    source.connect(analyser)
    const buffer = new Float32Array(analyser.fftSize)
    const history: number[] = Array(24).fill(0)
    let raf = 0
    let frame = 0
    const tick = () => {
      analyser.getFloatTimeDomainData(buffer)
      let sum = 0
      for (let i = 0; i < buffer.length; i++) sum += buffer[i] * buffer[i]
      const rms = Math.min(1, Math.sqrt(sum / buffer.length) * 4)
      amplitudeRef.current = rms
      if (frame++ % 4 === 0) {
        history.push(rms)
        history.shift()
        setLevels([...history])
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)

    const Ctor = getRecognitionCtor()
    let recognition: SpeechRecognitionLike | null = null
    if (Ctor) {
      recognition = new Ctor()
      recognition.continuous = true
      recognition.interimResults = true
      recognition.lang = navigator.language || 'en-US'
      recognition.onresult = (e) => {
        let interim = ''
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const r = e.results[i]
          if (r.isFinal) onTranscriptRef.current(r[0].transcript, true)
          else interim += r[0].transcript
        }
        if (interim) onTranscriptRef.current(interim, false)
      }
      recognition.onerror = () => {}
      try {
        recognition.start()
      } catch {
        recognition = null
      }
    }

    cleanupRef.current = () => {
      cancelAnimationFrame(raf)
      recognition?.stop()
      stream.getTracks().forEach((t) => t.stop())
      source.disconnect()
      void ctx.close()
    }
    setStatus('listening')
  }, [])

  useEffect(() => () => cleanupRef.current?.(), [])

  return { status, levels, amplitudeRef, start, stop, transcriptionAvailable }
}
