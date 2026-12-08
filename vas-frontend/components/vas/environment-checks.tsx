'use client'

import { useEffect, useState } from 'react'

type Check = { label: string; value: string; ok: boolean | null }

function detect(): Check[] {
  const canvas = document.createElement('canvas')
  const webgl2 = !!canvas.getContext('webgl2')
  const webgl = webgl2 || !!canvas.getContext('webgl')
  const speech = 'SpeechRecognition' in window || 'webkitSpeechRecognition' in window
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const nav = navigator as Navigator & { deviceMemory?: number }
  const mic = typeof navigator.mediaDevices?.getUserMedia === 'function'
  return [
    { label: 'WebGL rendering', value: webgl2 ? 'WebGL 2' : webgl ? 'WebGL 1' : 'Unavailable — using fallback', ok: webgl },
    { label: 'Microphone API', value: mic ? 'Available' : 'Unavailable', ok: mic },
    { label: 'Speech recognition', value: speech ? 'Available' : 'Unavailable', ok: speech },
    { label: 'Reduced motion', value: reduced ? 'On' : 'Off', ok: null },
    { label: 'Logical CPU cores', value: navigator.hardwareConcurrency ? String(navigator.hardwareConcurrency) : 'Unavailable', ok: null },
    { label: 'Device memory', value: nav.deviceMemory ? `${nav.deviceMemory} GB (approx.)` : 'Unavailable', ok: null },
    { label: 'Device pixel ratio', value: window.devicePixelRatio.toFixed(2), ok: null },
  ]
}

export function EnvironmentChecks() {
  const [checks, setChecks] = useState<Check[] | null>(null)
  const [latency, setLatency] = useState<string>('Not measured')

  useEffect(() => setChecks(detect()), [])

  async function ping() {
    setLatency('Measuring…')
    const t = performance.now()
    try {
      const res = await fetch('/api/chat', { method: 'POST', body: '{}' })
      setLatency(`${Math.round(performance.now() - t)} ms (HTTP ${res.status})`)
    } catch {
      setLatency('Unreachable')
    }
  }

  return (
    <>
      <h2 className="text-sm font-medium text-foreground">This device</h2>
      <table className="w-full text-sm">
        <caption className="sr-only">Frontend environment detected in this browser</caption>
        <tbody>
          {(checks ?? []).map((c) => (
            <tr key={c.label} className="border-b border-border">
              <th scope="row" className="py-2.5 pr-4 text-left font-normal text-foreground">
                {c.label}
              </th>
              <td className="py-2.5 text-right font-mono text-xs text-muted-foreground">
                {c.ok === false && <span className="mr-2 text-warning">Limited</span>}
                {c.value}
              </td>
            </tr>
          ))}
          <tr className="border-b border-border">
            <th scope="row" className="py-2.5 pr-4 text-left font-normal text-foreground">
              Conversation route round-trip
            </th>
            <td className="py-2.5 text-right font-mono text-xs text-muted-foreground">
              <button
                type="button"
                onClick={ping}
                className="mr-3 rounded-sm text-foreground underline underline-offset-4 hover:text-primary"
              >
                Measure
              </button>
              {latency}
            </td>
          </tr>
        </tbody>
      </table>
      {!checks && <p className="text-xs text-muted-foreground">Detecting…</p>}
    </>
  )
}
