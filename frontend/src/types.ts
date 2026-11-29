export type Frame = { time: number; joints: number[][] | null }
// Each joint array: [x, y, z, confidence]
//   - confidence ∈ [0, 1] from MediaPipe normalised landmark visibility.
//   - confidence = 0.0 marks an *interpolated* joint (not a real detection).
export type AnimationData = {
  fps: number; sourceFps: number; frameCount: number; duration: number;
  jointNames: string[]; bones: number[][]; coordinateSystem: string; frames: Frame[];
}
export type Job = { job_id: string; status: string; progress: number; message: string }
