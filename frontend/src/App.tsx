import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Canvas } from '@react-three/fiber'
import * as THREE from 'three'
import { Grid, OrbitControls } from '@react-three/drei'
import { Activity, CirclePause, CirclePlay, RotateCcw, Upload, LoaderCircle, SkipBack, SkipForward, Download } from 'lucide-react'
import type { AnimationData, Job } from './types'

const API = 'http://localhost:8000'
type Preset = 'side' | 'front' | 'top'

function cameraPosition(preset: Preset, target: [number, number, number], distance: number): [number, number, number] {
  const [tx, ty, tz] = target
  if (preset === 'side') return [tx + distance * 0.75, ty + distance * 0.4, tz + distance]
  if (preset === 'front') return [tx + distance, ty + distance * 0.4, tz]
  return [tx, ty + distance, tz + distance * 0.2]  // top
}

function Skeleton({ data, frameIndex }: { data: AnimationData; frameIndex: number }) {
  const frame = data.frames[frameIndex]
  const points = frame?.joints
  const valid = points && points.length > 0

  return (
    <group>
      {valid && data.bones.map(([a, b], i) => {
        const p1 = points[a], p2 = points[b]
        if (!p1 || !p2 || p1.length < 4 || p2.length < 4) return null
        const conf = Math.min(p1[3], p2[3])
        if (conf < 0.05) return null  // skip bones where either joint is effectively missing
        const start: [number, number, number] = [p1[0], p1[1], p1[2]]
        const end: [number, number, number] = [p2[0], p2[1], p2[2]]
        const mid: [number, number, number] = [(start[0]+end[0])/2, (start[1]+end[1])/2, (start[2]+end[2])/2]
        const direction = [end[0]-start[0], end[1]-start[1], end[2]-start[2]]
        const length = Math.hypot(...direction)
        if (!Number.isFinite(length) || length < 0.0001) return null
        const quaternion = new THREE.Quaternion()
        const vector = new THREE.Vector3(...direction).normalize()
        quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), vector)

        // Opacity scales with the lower confidence of the two endpoints.
        const opacity = 0.35 + conf * 0.65  // range ≈ [0.35, 1.0]
        return <mesh key={`bone-${i}`} position={mid} quaternion={quaternion}>
          <cylinderGeometry args={[0.012, 0.012, length, 8]} />
          <meshStandardMaterial color="#9bd8ff" roughness={0.45} transparent opacity={opacity} />
        </mesh>
      })}
      {valid && points.map((p, i) => p && p.length >= 4 ? (
        <mesh key={`joint-${i}`} position={[p[0], p[1], p[2]]}>
          <sphereGeometry args={[0.022, 10, 10]} />
          <meshStandardMaterial
            color="#ffffff"
            transparent
            opacity={0.25 + p[3] * 0.75}
          />
        </mesh>
      ) : null)}
    </group>
  )
}

function Viewer({ data, frameIndex, initialTarget, cameraKey, cameraPreset }: {
  data: AnimationData;
  frameIndex: number;
  initialTarget: [number, number, number];
  cameraKey: number;
  cameraPreset: Preset;
}) {
  const distance = 3.2
  const camPos = cameraPosition(cameraPreset, initialTarget, distance)
  return <Canvas key={`scene-${cameraKey}`} camera={{ position: camPos, fov: 45 }}>
    <color attach="background" args={['#080d16']} />
    <ambientLight intensity={1.4} />
    <directionalLight position={[3, 5, 4]} intensity={2} />
    <Grid args={[10, 10]} cellColor="#263345" sectionColor="#41536a" fadeDistance={12} />
    <axesHelper args={[0.6]} />
    <Skeleton data={data} frameIndex={frameIndex} />
    <OrbitControls makeDefault enableDamping target={initialTarget} />
  </Canvas>
}

function VideoOverlay({ data, frameIndex, videoRef }: {
  data: AnimationData;
  frameIndex: number;
  videoRef: RefObject<HTMLVideoElement | null>;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    const video = videoRef.current
    if (!canvas || !video) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const draw = () => {
      const parent = canvas.parentElement
      if (!parent) return
      const cw = parent.clientWidth
      const ch = parent.clientHeight
      if (cw === 0 || ch === 0) return
      if (canvas.width !== cw || canvas.height !== ch) {
        canvas.width = cw
        canvas.height = ch
      }
      ctx.clearRect(0, 0, cw, ch)

      const vw = video.videoWidth
      const vh = video.videoHeight
      const lms = data.frames[frameIndex]?.landmarks2d
      if (!vw || !vh || !lms || lms.length === 0) return

      // object-fit: contain — map normalised coords onto the displayed video rect.
      const scale = Math.min(cw / vw, ch / vh)
      const drawW = vw * scale
      const drawH = vh * scale
      const offX = (cw - drawW) / 2
      const offY = (ch - drawH) / 2
      const px = (x: number) => offX + x * drawW
      const py = (y: number) => offY + y * drawH

      // Bones first (under the joints).
      ctx.lineWidth = Math.max(1.5, drawW * 0.004)
      ctx.strokeStyle = '#9bd8ff'
      ctx.lineCap = 'round'
      for (const [a, b] of data.bones) {
        const pa = lms[a], pb = lms[b]
        if (!pa || !pb || pa.length < 3 || pb.length < 3) continue
        const conf = Math.min(pa[2], pb[2])
        if (conf < 0.05) continue  // skip bones where either joint is missing
        ctx.globalAlpha = 0.35 + conf * 0.65
        ctx.beginPath()
        ctx.moveTo(px(pa[0]), py(pa[1]))
        ctx.lineTo(px(pb[0]), py(pb[1]))
        ctx.stroke()
      }

      // Joints on top.
      const radius = Math.max(2, drawW * 0.006)
      ctx.fillStyle = '#ffffff'
      for (const p of lms) {
        if (!p || p.length < 3 || p[2] <= 0.05) continue
        ctx.globalAlpha = 0.25 + p[2] * 0.75
        ctx.beginPath()
        ctx.arc(px(p[0]), py(p[1]), radius, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.globalAlpha = 1
    }

    draw()
    video.addEventListener('loadedmetadata', draw)
    window.addEventListener('resize', draw)
    return () => {
      video.removeEventListener('loadedmetadata', draw)
      window.removeEventListener('resize', draw)
    }
  }, [data, frameIndex, videoRef])

  return <canvas ref={canvasRef} className="video-overlay-canvas" aria-hidden="true"/>
}

function computeSkeletonBounds(data: AnimationData): {
  center: [number, number, number];
  spread: number;
} {
  let minX = Infinity, maxX = -Infinity
  let minY = Infinity, maxY = -Infinity
  let minZ = Infinity, maxZ = -Infinity
  let count = 0

  for (const frame of data.frames) {
    if (!frame.joints) continue
    for (const j of frame.joints) {
      if (j.length >= 3) {
        const [x, y, z] = j
        if (Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(z)) {
          minX = Math.min(minX, x); maxX = Math.max(maxX, x)
          minY = Math.min(minY, y); maxY = Math.max(maxY, y)
          minZ = Math.min(minZ, z); maxZ = Math.max(maxZ, z)
          count++
        }
      }
    }
  }

  if (count === 0) return { center: [0, 0.9, 0], spread: 1.5 }

  const center: [number, number, number] = [
    (minX + maxX) / 2,
    (minY + maxY) / 2,
    (minZ + maxZ) / 2,
  ]
  const spread = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 0.5)
  return { center, spread }
}

export default function App() {
  const [job, setJob] = useState<Job | null>(null)
  const [data, setData] = useState<AnimationData | null>(null)
  const [videoUrl, setVideoUrl] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [frameIndex, setFrameIndex] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [cameraKey, setCameraKey] = useState(0)
  const [cameraPreset, setCameraPreset] = useState<Preset>('side')
  const [initialTarget, setInitialTarget] = useState<[number, number, number]>([0, 0.9, 0])
  const [showVideo, setShowVideo] = useState(true)
  const inputRef = useRef<HTMLInputElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)

  // Keyboard shortcuts
  useEffect(() => {
    function handler(e: KeyboardEvent) {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) return
      if (e.key === ' ' && data) { e.preventDefault(); setPlaying(p => !p); return }
      if (e.key === 'ArrowRight' && data) { setPlaying(false); setFrameIndex(f => Math.min(f + 1, data.frames.length - 1)); return }
      if (e.key === 'ArrowLeft' && data) { setPlaying(false); setFrameIndex(f => Math.max(f - 1, 0)); return }
      if (e.key === 'r' || e.key === 'R') { if (data) { setPlaying(false); setFrameIndex(0) }; return }
      if (['1', '2', '3', '4'].includes(e.key)) { setSpeed(Number(e.key)); return }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [data])

  // Video sync: seek video when frameIndex changes
  useEffect(() => {
    const vid = videoRef.current
    if (!vid || !data) return
    const t = data.frames[frameIndex]?.time ?? 0
    if (Math.abs(vid.currentTime - t) > 0.05) vid.currentTime = t
  }, [frameIndex, data])

  // Job polling + result fetch
  useEffect(() => {
    if (!job || job.status === 'completed' || job.status === 'failed') return
    const timer = window.setInterval(async () => {
      try {
        const response = await fetch(`${API}/api/jobs/${job.job_id}`)
        const next: Job = await response.json()
        setJob(next)
        if (next.status === 'completed') {
          const result = await fetch(`${API}/api/jobs/${job.job_id}/result`)
          if (!result.ok) throw new Error('Impossibile scaricare il risultato')
          const animation: AnimationData = await result.json()
          const { center } = computeSkeletonBounds(animation)
          setInitialTarget(center)
          setCameraKey(prev => prev + 1)
          setData(animation)
          setVideoUrl(`${API}/api/jobs/${job.job_id}/video`)
          setFrameIndex(0)
          setBusy(false)
        } else if (next.status === 'failed') {
          setError(next.message)
          setBusy(false)
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Errore di comunicazione')
        setBusy(false)
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [job?.job_id, job?.status])

  // Playback timer
  useEffect(() => {
    if (!playing || !data) return
    const interval = window.setInterval(() => {
      setFrameIndex(current => {
        if (current >= data.frames.length - 1) { setPlaying(false); return 0 }
        return current + 1
      })
    }, 1000 / (data.fps * speed))
    return () => window.clearInterval(interval)
  }, [playing, data, speed])

  const currentTime = useMemo(() => data?.frames[frameIndex]?.time ?? 0, [data, frameIndex])

  async function upload(file?: File) {
    if (!file) return
    setError(''); setData(null); setJob(null); setBusy(true); setPlaying(false)
    const form = new FormData()
    form.append('file', file)
    try {
      const response = await fetch(`${API}/api/jobs`, { method: 'POST', body: form })
      const body = await response.json()
      if (!response.ok) throw new Error(body.detail || 'Upload non riuscito')
      setJob({ job_id: body.job_id, status: body.status, progress: 0, message: 'Upload completato' })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Errore durante l’upload')
      setBusy(false)
    }
  }

  function exportJSON() {
    if (!data) return
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = 'motion_animation.json'
    a.click()
    window.URL.revokeObjectURL(url)
  }

  return <main className="app-shell">
    <header className="topbar">
      <div className="brand"><div className="brand-icon"><Activity size={20}/></div><div><strong>Motion Lab</strong><small>3D pose reconstruction</small></div></div>
      <span className="status-pill"><span className="status-dot"/> MVP · Server processing</span>
    </header>

    <section className="workspace">
      <aside className="sidebar">
        <div>
          <p className="eyebrow">PROJECT</p>
          <h1>Motion analysis</h1>
          <p className="muted">Carica un video laterale per generare uno scheletro 3D navigabile.</p>
        </div>
        <button className="upload-button" onClick={() => inputRef.current?.click()} disabled={busy}>
          {busy ? <LoaderCircle className="spin" size={18}/> : <Upload size={18}/>}
          {busy ? 'Elaborazione…' : 'Carica video'}
        </button>
        <input ref={inputRef} type="file" accept="video/mp4,video/quicktime,video/webm,.m4v" hidden onChange={e => upload(e.target.files?.[0])}/>
        <div className="hint"><strong>Video consigliato</strong><span>Persona intera visibile, ripresa laterale, camera fissa, buona illuminazione.</span><span>Formati: MP4, MOV, WebM · max 500 MB</span></div>
        {job && <div className="job-card"><div className="row-between"><strong>Processing job</strong><span>{job.progress}%</span></div><div className="progress"><div style={{width: `${job.progress}%`}}/></div><small>{job.message}</small></div>}
        {error && <div className="error">{error}</div>}
        {data && <div className="metadata"><p className="eyebrow">ANIMATION DATA</p><div><span>Frames</span><strong>{data.frameCount}</strong></div><div><span>FPS</span><strong>{data.fps.toFixed(1)}</strong></div><div><span>Duration</span><strong>{data.duration.toFixed(2)} s</strong></div><button className="export-button" onClick={exportJSON}><Download size={14}/> Export JSON</button></div>}
        <div className="sidebar-footer">MVP · Monocular 3D pose estimation</div>
      </aside>

      <section className="viewer-column">
        <div className="viewer-heading">
          <div><p className="eyebrow">3D VIEWPORT</p><h2>Skeleton preview</h2></div>
          <div className="camera-toolbar">
            <span className="view-label">Orbit · Zoom · Pan</span>
            {(['side', 'front', 'top'] as Preset[]).map(p => (
              <button key={p} className={`preset-button ${cameraPreset === p ? 'active' : ''}`}
                onClick={() => { setCameraPreset(p); setCameraKey(k => k + 1) }}>
                {p === 'side' ? 'Side' : p === 'front' ? 'Front' : 'Top'}
              </button>
            ))}
            {data && <button className="icon-button" title="Reset camera" onClick={() => setCameraKey(k => k + 1)}><RotateCcw size={15}/></button>}
          </div>
        </div>
        <div className={`viewport${videoUrl && showVideo ? ' with-video' : ''}`}>
          <div className="viewport-content">
            {data ? <Viewer data={data} frameIndex={frameIndex} initialTarget={initialTarget} cameraKey={cameraKey} cameraPreset={cameraPreset}/> : <div className="empty-state"><div className="empty-icon"><Activity size={30}/></div><strong>Il viewer 3D è pronto</strong><span>Carica un video per visualizzare la ricostruzione del movimento.</span></div>}
            {data && <div className="viewport-overlay">FRAME {String(frameIndex + 1).padStart(4, '0')} / {data.frameCount}</div>}
          </div>
          {videoUrl && showVideo && <div className="video-panel">
            <video ref={videoRef} src={videoUrl} muted playsInline style={{width:'100%',height:'100%'}} controls={false} aria-label="Original video playback"/>
            {data && <VideoOverlay data={data} frameIndex={frameIndex} videoRef={videoRef}/>}
          </div>}
        </div>
        <div className="transport">
          <div className="transport-top">
            <div className="play-controls">
              <button className="icon-button primary" disabled={!data} onClick={() => setPlaying(!playing)}>{playing ? <CirclePause size={21}/> : <CirclePlay size={21}/>}</button>
              <button className="icon-button" disabled={!data} onClick={() => {setPlaying(false);setFrameIndex(Math.max(0, frameIndex - 1))}} title="Previous frame"><SkipBack size={17}/></button>
              <button className="icon-button" disabled={!data} onClick={() => {setPlaying(false);setFrameIndex(Math.min((data?.frames.length ?? 1) - 1, frameIndex + 1))}} title="Next frame"><SkipForward size={17}/></button>
              <button className="icon-button" disabled={!data} onClick={() => {setPlaying(false);setFrameIndex(0)}} title="Restart"><RotateCcw size={17}/></button>
              <span className="timecode">{currentTime.toFixed(2)}s <i>/</i> {(data?.duration ?? 0).toFixed(2)}s</span>
            </div>
            <select value={speed} onChange={e => setSpeed(Number(e.target.value))} disabled={!data} aria-label="Playback speed">
              <option value="0.25">0.25×</option><option value="0.5">0.5×</option><option value="1">1×</option><option value="2">2×</option>
            </select>
          </div>
          <input className="timeline" type="range" min="0" max={Math.max(0, (data?.frames.length ?? 1) - 1)} value={frameIndex} disabled={!data} onChange={e => {setPlaying(false);setFrameIndex(Number(e.target.value))}}/>
          <div className="timeline-labels"><span>00:00</span><span>{data ? `${data.frameCount} frames` : 'Nessun video caricato'}</span><span>{(data?.duration ?? 0).toFixed(2)}s</span></div>
          {videoUrl && <label className="video-toggle"><input type="checkbox" checked={showVideo} onChange={e => setShowVideo(e.target.checked)}/><span>Mostra video originale</span></label>}
        </div>
      </section>
    </section>
  </main>
}
