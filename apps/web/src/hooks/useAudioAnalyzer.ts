import { useCallback, useEffect, useRef, useState } from "react";

export interface AudioAnalyzerState {
  isRecording: boolean;
  amplitude: number;
  waveform: number[];
  error: string | null;
  start: () => Promise<void>;
  stop: () => void;
}

/**
 * Real Web Audio API microphone analyzer.
 * Requests microphone ONLY on explicit user click and cleans up all media tracks on stop/unmount.
 */
export function useAudioAnalyzer(): AudioAnalyzerState {
  const [isRecording, setIsRecording] = useState(false);
  const [amplitude, setAmplitude] = useState(0);
  const [waveform, setWaveform] = useState<number[]>(() => new Array(32).fill(0));
  const [error, setError] = useState<string | null>(null);

  const streamRef = useRef<MediaStream | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number>(0);

  const stop = useCallback(() => {
    cancelAnimationFrame(rafRef.current);
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    if (ctxRef.current) {
      void ctxRef.current.close();
      ctxRef.current = null;
    }
    setIsRecording(false);
    setAmplitude(0);
    setWaveform(new Array(32).fill(0));
  }, []);

  const start = useCallback(async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Microphone API unavailable in this browser; use text fallback.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const audioCtx = new AudioCtx();
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 128;
      source.connect(analyser);

      streamRef.current = stream;
      ctxRef.current = audioCtx;
      setIsRecording(true);

      const data = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteTimeDomainData(data);
        let sumSq = 0;
        const bars: number[] = [];
        const step = Math.max(1, Math.floor(data.length / 32));
        for (let i = 0; i < data.length; i++) {
          const norm = (data[i] - 128) / 128;
          sumSq += norm * norm;
          if (i % step === 0 && bars.length < 32) {
            bars.push(Math.min(1, Math.abs(norm) * 2.5));
          }
        }
        const rms = Math.min(1, Math.sqrt(sumSq / data.length) * 3.2);
        setAmplitude(rms);
        setWaveform(bars);
        rafRef.current = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      setError("Microphone permission denied; editable text input remains ready.");
      stop();
    }
  }, [stop]);

  useEffect(() => stop, [stop]);

  return { isRecording, amplitude, waveform, error, start, stop };
}
