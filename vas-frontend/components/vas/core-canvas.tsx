'use client'

import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { useEffect, useMemo, useRef, type RefObject } from 'react'
import * as THREE from 'three'
import { coreTargets, type CoreState } from '@/lib/vas/core-state'

const noiseGLSL = /* glsl */ `
vec3 mod289(vec3 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 mod289(vec4 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 permute(vec4 x){return mod289(((x*34.0)+1.0)*x);}
vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
float snoise(vec3 v){
  const vec2 C=vec2(1.0/6.0,1.0/3.0);
  const vec4 D=vec4(0.0,0.5,1.0,2.0);
  vec3 i=floor(v+dot(v,C.yyy));
  vec3 x0=v-i+dot(i,C.xxx);
  vec3 g=step(x0.yzx,x0.xyz);
  vec3 l=1.0-g;
  vec3 i1=min(g.xyz,l.zxy);
  vec3 i2=max(g.xyz,l.zxy);
  vec3 x1=x0-i1+C.xxx;
  vec3 x2=x0-i2+C.yyy;
  vec3 x3=x0-D.yyy;
  i=mod289(i);
  vec4 p=permute(permute(permute(i.z+vec4(0.0,i1.z,i2.z,1.0))+i.y+vec4(0.0,i1.y,i2.y,1.0))+i.x+vec4(0.0,i1.x,i2.x,1.0));
  float n_=0.142857142857;
  vec3 ns=n_*D.wyz-D.xzx;
  vec4 j=p-49.0*floor(p*ns.z*ns.z);
  vec4 x_=floor(j*ns.z);
  vec4 y_=floor(j-7.0*x_);
  vec4 x=x_*ns.x+ns.yyyy;
  vec4 y=y_*ns.x+ns.yyyy;
  vec4 h=1.0-abs(x)-abs(y);
  vec4 b0=vec4(x.xy,y.xy);
  vec4 b1=vec4(x.zw,y.zw);
  vec4 s0=floor(b0)*2.0+1.0;
  vec4 s1=floor(b1)*2.0+1.0;
  vec4 sh=-step(h,vec4(0.0));
  vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy;
  vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
  vec3 p0=vec3(a0.xy,h.x);
  vec3 p1=vec3(a0.zw,h.y);
  vec3 p2=vec3(a1.xy,h.z);
  vec3 p3=vec3(a1.zw,h.w);
  vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));
  p0*=norm.x;p1*=norm.y;p2*=norm.z;p3*=norm.w;
  vec4 m=max(0.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.0);
  m=m*m;
  return 42.0*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
}
`

const vertexShader = /* glsl */ `
uniform float uTime;
uniform float uEnergy;
uniform float uOrder;
uniform float uContraction;
uniform float uAmplitude;
uniform float uPixelRatio;
attribute float aSeed;
attribute float aLayer;
varying float vGlow;
varying float vLayer;
${noiseGLSL}
void main(){
  vec3 dir=normalize(position);
  float t=uTime*(0.08+uEnergy*0.22);
  // Low-frequency field gives the asymmetric silhouette; high frequency gives surface texture.
  float broad=snoise(dir*1.15+vec3(t*0.6,t*0.4,-t*0.5));
  float fine=snoise(dir*3.4+vec3(-t,t*0.7,t*1.3)+aSeed);
  float organic=broad*0.28+fine*0.07*(1.0+uEnergy);
  // "Order" quantises the displacement into latitude bands, making structure visible.
  float bands=sin(dir.y*18.0+uTime*0.6*uEnergy)*0.035;
  float disp=mix(organic,organic*0.45+bands,uOrder);
  disp+=uAmplitude*0.42*(0.5+0.5*fine);
  float radius=mix(1.0,0.58,aLayer)*(1.0-uContraction*0.18)+disp*mix(1.0,0.4,aLayer);
  vec3 p=dir*radius;
  vec4 mv=modelViewMatrix*vec4(p,1.0);
  gl_Position=projectionMatrix*mv;
  float depth=clamp(1.0-(-mv.z-2.2)/2.4,0.0,1.0);
  vGlow=depth*(0.55+0.45*smoothstep(-0.3,0.4,broad));
  vLayer=aLayer;
  gl_PointSize=(1.1+depth*1.9+uAmplitude*1.5)*uPixelRatio*mix(1.0,1.4,aLayer);
}
`

const fragmentShader = /* glsl */ `
uniform vec3 uCool;
uniform vec3 uAccent;
uniform vec3 uDanger;
uniform float uDangerMix;
varying float vGlow;
varying float vLayer;
void main(){
  vec2 c=gl_PointCoord-0.5;
  float d=length(c);
  if(d>0.5) discard;
  float soft=smoothstep(0.5,0.0,d);
  vec3 base=mix(uCool,uAccent,vLayer*0.85+(1.0-vGlow)*0.35);
  base=mix(base,uDanger,uDangerMix);
  float alpha=soft*vGlow*mix(0.85,0.55,vLayer);
  gl_FragColor=vec4(base,alpha);
}
`

function fibonacciSphere(count: number) {
  const positions = new Float32Array(count * 3)
  const seeds = new Float32Array(count)
  const layers = new Float32Array(count)
  const golden = Math.PI * (3 - Math.sqrt(5))
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / (count - 1)) * 2
    const r = Math.sqrt(1 - y * y)
    const theta = golden * i
    positions[i * 3] = Math.cos(theta) * r
    positions[i * 3 + 1] = y
    positions[i * 3 + 2] = Math.sin(theta) * r
    seeds[i] = Math.random() * 10
    // ~18% of particles form a denser inner body for internal depth.
    layers[i] = i % 11 < 2 ? 1 : 0
  }
  return { positions, seeds, layers }
}

function CoreParticles({
  state,
  amplitudeRef,
  count,
  animate,
}: {
  state: CoreState
  amplitudeRef: RefObject<number>
  count: number
  animate: boolean
}) {
  const points = useRef<THREE.Points>(null)
  const { gl } = useThree()
  const stateRef = useRef(state)
  stateRef.current = state

  const geometry = useMemo(() => {
    const { positions, seeds, layers } = fibonacciSphere(count)
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(positions, 3))
    g.setAttribute('aSeed', new THREE.BufferAttribute(seeds, 1))
    g.setAttribute('aLayer', new THREE.BufferAttribute(layers, 1))
    return g
  }, [count])

  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader,
        fragmentShader,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uEnergy: { value: coreTargets.idle.energy },
          uOrder: { value: 0 },
          uContraction: { value: 0 },
          uAmplitude: { value: 0 },
          uDangerMix: { value: 0 },
          uPixelRatio: { value: gl.getPixelRatio() },
          uCool: { value: new THREE.Color('#dfe3ec') },
          uAccent: { value: new THREE.Color('#a89afc') },
          uDanger: { value: new THREE.Color('#e27d83') },
        },
      }),
    [gl],
  )

  useEffect(() => {
    return () => {
      geometry.dispose()
      material.dispose()
    }
  }, [geometry, material])

  useFrame((_, delta) => {
    const u = material.uniforms
    const target = coreTargets[stateRef.current]
    const k = 1 - Math.exp(-delta * 2.4)
    u.uTime.value += animate ? delta : 0
    u.uEnergy.value += (target.energy - u.uEnergy.value) * k
    u.uOrder.value += (target.order - u.uOrder.value) * k
    u.uContraction.value += (target.contraction - u.uContraction.value) * k
    u.uDangerMix.value += (target.danger * 0.75 - u.uDangerMix.value) * k
    const amp = stateRef.current === 'listening' ? amplitudeRef.current : 0
    u.uAmplitude.value += (amp - u.uAmplitude.value) * (1 - Math.exp(-delta * 14))
    if (points.current && animate) {
      points.current.rotation.y += delta * (0.04 + u.uEnergy.value * 0.08)
      points.current.rotation.x = Math.sin(u.uTime.value * 0.07) * 0.18
    }
  })

  return <points ref={points} geometry={geometry} material={material} />
}

export default function CoreCanvas({
  state,
  amplitudeRef,
  active,
  reducedMotion,
}: {
  state: CoreState
  amplitudeRef: RefObject<number>
  active: boolean
  reducedMotion: boolean
}) {
  const count = useMemo(() => {
    if (typeof navigator === 'undefined') return 9000
    const cores = navigator.hardwareConcurrency ?? 4
    if (cores <= 4) return 7000
    if (cores <= 8) return 12000
    return 16000
  }, [])

  return (
    <Canvas
      dpr={[1, 1.5]}
      camera={{ position: [0, 0, 3.4], fov: 38 }}
      gl={{ antialias: false, alpha: true, powerPreference: 'low-power' }}
      frameloop={active ? 'always' : 'never'}
      aria-hidden="true"
    >
      <CoreParticles
        state={state}
        amplitudeRef={amplitudeRef}
        count={count}
        animate={!reducedMotion}
      />
    </Canvas>
  )
}
