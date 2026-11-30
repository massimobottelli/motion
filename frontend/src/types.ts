export type Frame = { time: number; joints: number[][] | null; landmarks2d?: number[][] | null }
// Each joint array: [x, y, z, confidence]
//   - confidence ∈ [0, 1] from MediaPipe normalised landmark visibility.
//   - confidence = 0.0 marks an *interpolated* joint (not a real detection).
// landmarks2d (optional): [x, y, visibility] triples in normalised image space
//   (x right, y down, origin top-left, values in [0, 1]) used to draw the
//   skeleton overlay on the original video preview. Interpolated frames
//   carry visibility = 0.0.
export type AnimationData = {
  fps: number; sourceFps: number; frameCount: number; duration: number;
  jointNames: string[]; bones: number[][]; coordinateSystem: string; frames: Frame[];
}
export type Job = { job_id: string; status: string; progress: number; message: string }
