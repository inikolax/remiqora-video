// What the server sends. Only the fields the page reads are named; the project's plan is the server's JSON
// (projects/<id>/project.json), edited here and sent back whole, so its parts stay open.
export interface Quality { id: string; mp: number; w: number; h: number; per_scene: number }
// phase 10: a video model's card (app/videomodels.py)
export interface VideoModel {
  id: string; name: string; short: string; text: string; sound: boolean; voice: boolean; refs: boolean; track: boolean; ends?: boolean
  max_seconds: number; grid_seconds?: number; license: string; steps: number; sizes: Record<string, { w: number; h: number }>; missing: string[]
  mp: Record<string, number>; step: number; per_scene: Record<string, number>
  installed?: boolean  // all its weights are there (the server lists these first)
  default?: boolean    // the model a new project takes
  imported?: boolean   // shots brought from remiqora-video: named on a scene, never offered
  color: string        // the shelf's ribbon and filter dots, «Настройки»'s disk bar
  speed?: Record<string, number>   // seconds of work per second of video at 16:9, by quality, on the card that shoots now (timings.py)
  measured?: number                // this card's warm shots of the model: 0 - the speed is the card's guess
}
// «По умолчанию» (Settings -> «Общие»): what a new video and a new canvas start from; "" / 0 - the studio decides
export interface OwnDefaults { video_model: string; picture_model: string; aspect: string; seconds: number; quality: string }
// phase 11: a song for a clip (app/song.py public): its parts, bars, chorus, the sung lines with their times, loudness
export interface Song {
  id: string; name: string; duration: number; bpm: number; bar_s: number; bars: number[]
  sections: { kind: string; start: number; end: number; energy: number }[]
  chorus: [number, number][]; lines: { start: number; end: number; text: string }[]
  text: string; recognised: boolean; language: string | null; peaks: number[]
}
export interface Config {
  version?: string                     // the commit the server runs (the footer)
  aspects: { id: string; ratio: number }[]
  qualities: Quality[]
  video_models: VideoModel[]
  default_video_model?: string   // the first installed one (H3, LTX 2.5, LTX 2.3, WAN): a NEW project/clip/graph shoots with it
  clip_video_model?: string   // a NEW clip from a song: the first installed one that shoots to the track (LTX 2.3), else the first installed
  no_video_model?: boolean       // not one video model is installed
  drawers?: { text: 'krea2' | 'moss' | 'flux2' | 'flux3'; ref: 'flux2' | 'flux3' }   // who draws pictures by «Настройки»: from words, by reference
  defaults?: OwnDefaults         // the user's own defaults
  gpu?: string                   // the card the models' times are of («RTX 4080», a rented card's name)
  problems: string[]
  max_prompt: number
  fps: number
  lora_dirs: string[]
  output_dir: string
}
export interface Job {
  id: string
  kind: 'scene' | 'render' | 'write' | 'rewrite' | string
  status: 'queued' | 'running' | 'done' | 'error' | 'cancelled'
  phase: string
  step: number
  steps: number
  estimate: number
  elapsed: number
  file: string | null
  error: string | null
  stop_after?: boolean
  created?: number
  started?: number | null
  finished?: number
  queue_pos?: number             // a waiting job's place in the line (1 = next), 0 otherwise
  can_retry?: boolean            // «Повторить»: a failed or cancelled job the server can run again
  params: Record<string, any>
  progress: Record<string, any>
  result?: any
}
export interface Mem { used: number; total: number; name?: string; load?: number | null; temp?: number | null }
export interface Sys {
  ram: Mem | null
  vram: Mem | null
  engine: string
  engine_ram: number | null
  engine_model?: string | null   // phase 10: whose weights sit in memory (H3, LTX 2.5...)
  where?: 'local' | 'cloud' | 'server'   // where the models run («Где работают модели»)
  busy: boolean
  llm: string | null
  procs: Record<string, number | null>
  vram_by: { key: string; gb: number }[]
}
export interface LlmModel { id: string; name: string; size_gb: number; vision: boolean }
export interface LlmList { models: LlmModel[]; default: string | null; server_ok: boolean; deploying?: string[] }
export interface Lora {
  id: string; model: string; name: string; folder: string; size_mb: number; kind: string; verdict: string; note: string
  rank: number; blocks: number; base: string; trigger: string; preview: string | null
  strength?: number   // the strength it takes when added (the «LoRA» tab of its model's card, app/lora_prefs.py)
  v2v?: V2VProfile   // a LoRA that reads a clip (app/v2v.py)
}
export interface V2VProfile { engine: string; reads: 'clip' | 'voice'; identity?: number; voice_secs?: number
  prompt: 'none' | 'optional' | 'required'; picture?: 'none' | 'optional' | 'required'; template: string; lead: string; stages: number; out: 'video' | 'matte' | 'hdr'
  scale: number; ref_down: number; max_frames: number; sound: string; note: string; own: boolean; known: boolean }
export type Scene = Record<string, any>
export type Plan = Record<string, any> & { scenes: Scene[]; cast?: Record<string, any>[] }
export interface Project {
  id: string
  name: string
  plan: Plan | null
  settings: Record<string, any>
  renders?: Record<string, any>
  [k: string]: any
}
export interface Take { file: string; poster: string | null; params: Record<string, any>; created?: string; seconds?: number }
