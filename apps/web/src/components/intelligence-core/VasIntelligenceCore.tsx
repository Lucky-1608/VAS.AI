import React, { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { CoreState, VasOrb } from "../VasOrb";
import { vasCoreFragmentShader, vasCoreVertexShader } from "../../shaders/vasCoreShaders";

interface VasIntelligenceCoreProps {
  state: CoreState;
  size?: number;
  audioLevel?: number;
  activeSpecialistCount?: number;
  reducedMotion?: boolean;
  webglEnabled?: boolean;
  showLabel?: boolean;
}

const CORE_TARGETS: Record<
  CoreState,
  {
    label: string;
    energy: number;
    order: number;
    contraction: number;
    danger: number;
    accent: string;
  }
> = {
  idle: { label: "Ready", energy: 0.18, order: 0.0, contraction: 0.0, danger: 0, accent: "#a89afc" },
  listening: { label: "Listening", energy: 0.32, order: 0.0, contraction: 0.0, danger: 0, accent: "#81b4e8" },
  understanding: { label: "Understanding", energy: 0.45, order: 0.35, contraction: 0.22, danger: 0, accent: "#a89afc" },
  planning: { label: "Planning", energy: 0.52, order: 0.55, contraction: 0.15, danger: 0, accent: "#a89afc" },
  working: { label: "Responding", energy: 0.68, order: 0.58, contraction: 0.05, danger: 0, accent: "#a89afc" },
  executing_tools: { label: "Executing", energy: 0.7, order: 0.62, contraction: 0.08, danger: 0, accent: "#81b4e8" },
  collaborating: { label: "Collaborating", energy: 0.72, order: 0.72, contraction: 0.05, danger: 0, accent: "#a89afc" },
  awaiting_approval: { label: "Awaiting Approval", energy: 0.24, order: 0.45, contraction: 0.18, danger: 0.35, accent: "#e1b36a" },
  verified: { label: "Verified", energy: 0.25, order: 0.85, contraction: 0.0, danger: 0, accent: "#70c69b" },
  completed: { label: "Completed", energy: 0.25, order: 0.85, contraction: 0.0, danger: 0, accent: "#70c69b" },
  unverified: { label: "Unverified", energy: 0.18, order: 0.2, contraction: 0, danger: 0.3, accent: "#e1b36a" },
  blocked: { label: "Blocked", energy: 0.12, order: 0.2, contraction: 0.1, danger: 1, accent: "#e27d83" },
  canceled: { label: "Canceled", energy: 0.12, order: 0.1, contraction: 0, danger: 0, accent: "#a0a4ad" },
  uncertain: { label: "Uncertain", energy: 0.18, order: 0.2, contraction: 0, danger: 0.3, accent: "#e1b36a" },
  failed: { label: "Failed", energy: 0.12, order: 0.2, contraction: 0.1, danger: 1, accent: "#e27d83" },
  error: { label: "Error", energy: 0.12, order: 0.2, contraction: 0.1, danger: 1.0, accent: "#e27d83" },
};

function detectWebGL(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl") || canvas.getContext("experimental-webgl"))
    );
  } catch {
    return false;
  }
}

function fibonacciSphere(count: number) {
  const positions = new Float32Array(count * 3);
  const seeds = new Float32Array(count);
  const layers = new Float32Array(count);
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / (count - 1)) * 2;
    const r = Math.sqrt(Math.max(0, 1 - y * y));
    const theta = golden * i;
    positions[i * 3] = Math.cos(theta) * r;
    positions[i * 3 + 1] = y;
    positions[i * 3 + 2] = Math.sin(theta) * r;
    seeds[i] = Math.random() * 10;
    // ~18% of particles form the denser violet inner core body
    layers[i] = i % 11 < 2 ? 1 : 0;
  }
  return { positions, seeds, layers };
}

export const VasIntelligenceCore: React.FC<VasIntelligenceCoreProps> = ({
  state,
  size = 260,
  audioLevel = 0,
  reducedMotion = false,
  webglEnabled = true,
  showLabel = false,
}) => {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const stateRef = useRef<CoreState>(state);
  const audioRef = useRef<number>(audioLevel);
  const [webglFailed, setWebglFailed] = useState(false);

  stateRef.current = state;
  audioRef.current = audioLevel;

  const isCompact = size <= 64;
  const webglAvailable = useMemo(() => detectWebGL(), []);
  const shouldUseFallback = isCompact || reducedMotion || !webglEnabled || !webglAvailable || webglFailed;

  useEffect(() => {
    if (shouldUseFallback || !mountRef.current) return;

    const container = mountRef.current;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: false,
        alpha: true,
        powerPreference: "low-power",
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    renderer.setPixelRatio(dpr);
    renderer.setSize(size, size);
    renderer.setClearColor(0x000000, 0);
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
    camera.position.z = 3.4;

    const cores = typeof navigator !== "undefined" ? (navigator.hardwareConcurrency ?? 4) : 4;
    const count = cores <= 4 ? 7000 : cores <= 8 ? 12000 : 16000;
    const { positions, seeds, layers } = fibonacciSphere(count);

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));
    geometry.setAttribute("aLayer", new THREE.BufferAttribute(layers, 1));

    const initial = CORE_TARGETS[stateRef.current] || CORE_TARGETS.idle;
    const currentAccent = new THREE.Color(initial.accent);
    const targetAccent = new THREE.Color(initial.accent);

    const material = new THREE.ShaderMaterial({
      vertexShader: vasCoreVertexShader,
      fragmentShader: vasCoreFragmentShader,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: {
        uTime: { value: 0 },
        uEnergy: { value: initial.energy },
        uOrder: { value: initial.order },
        uContraction: { value: initial.contraction },
        uAmplitude: { value: 0 },
        uDangerMix: { value: initial.danger * 0.75 },
        uPixelRatio: { value: dpr },
        uCool: { value: new THREE.Color("#dfe3ec") },
        uAccent: { value: currentAccent },
        uDanger: { value: new THREE.Color("#e27d83") },
      },
    });

    const points = new THREE.Points(geometry, material);
    scene.add(points);

    let animId = 0;
    let lastTs = performance.now();

    const animate = (now: number) => {
      animId = requestAnimationFrame(animate);
      if (document.visibilityState === "hidden") {
        lastTs = now;
        return;
      }

      const dt = Math.min((now - lastTs) / 1000, 0.05);
      lastTs = now;

      const u = material.uniforms;
      const target = CORE_TARGETS[stateRef.current] || CORE_TARGETS.idle;
      const k = 1 - Math.exp(-dt * 2.4);

      u.uTime.value += dt;
      u.uEnergy.value += (target.energy - u.uEnergy.value) * k;
      u.uOrder.value += (target.order - u.uOrder.value) * k;
      u.uContraction.value += (target.contraction - u.uContraction.value) * k;
      u.uDangerMix.value += (target.danger * 0.75 - u.uDangerMix.value) * k;

      targetAccent.set(target.accent);
      currentAccent.lerp(targetAccent, k);

      const amp = stateRef.current === "listening" ? audioRef.current : 0;
      u.uAmplitude.value += (amp - u.uAmplitude.value) * (1 - Math.exp(-dt * 14));

      points.rotation.y += dt * (0.04 + u.uEnergy.value * 0.08);
      points.rotation.x = Math.sin(u.uTime.value * 0.07) * 0.18;

      renderer.render(scene, camera);
    };

    animId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(animId);
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      container.innerHTML = "";
    };
  }, [size, shouldUseFallback]);

  const spec = CORE_TARGETS[state] || CORE_TARGETS.idle;

  if (shouldUseFallback) {
    return (
      <div data-testid="vas-core-fallback" className="inline-flex flex-col items-center">
        <VasOrb state={state} size={size} reducedMotion={reducedMotion} showLabel={showLabel} />
      </div>
    );
  }

  return (
    <div
      data-testid="vas-core-webgl"
      className="inline-flex flex-col items-center gap-2 select-none"
      role="status"
      aria-live="polite"
      aria-label={`VAS Intelligence Core: ${spec.label}`}
    >
      <div
        ref={mountRef}
        style={{ width: size, height: size }}
        className="relative flex items-center justify-center"
      />
      {showLabel && (
        <span className="font-mono text-[11px] tracking-[0.2em] text-[#7C818B] uppercase">
          {spec.label}
        </span>
      )}
    </div>
  );
};
