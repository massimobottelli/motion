export type Frame = { time: number; joints: number[][] | null }
export type AnimationData = {
  fps: number; sourceFps: number; frameCount: number; duration: number;
  jointNames: string[]; bones: number[][]; coordinateSystem: string; frames: Frame[];
}
export type Job = { job_id: string; status: string; progress: number; message: string }
