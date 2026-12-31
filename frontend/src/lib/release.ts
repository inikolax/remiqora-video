// «Выпуск» (app/publish.py): the view's types, the platforms' safe zones and the small helpers of its parts.

export interface Stale { reason: 'gone' | 'other' | 'remade' | 'loud'; file: string | null }
export interface Made { url: string; size_mb: number; stale: Stale | null }
export interface Words { title: string; description: string; hashtags: string }
export interface Mark { at: number; kind: 'drop' | 'part' | 'beat' | 'even' }
export interface Video { url: string; file: string; sig: string; width: number; height: number; fps: number; seconds: number; size_mb: number; hdr: boolean; audio: boolean; codec: string }
export interface Loudness { has_sound: boolean; lufs: number | null; peak: number | null; sig: string }
export interface ReleaseView {
  id: string; kind: 'graph' | 'board'; node: string | null; name: string
  video: Video | null
  copy: Words & { from_node: boolean; stale: Stale | null; suggestion: Words | null }
  cover: (Made & { at: number }) | null
  cover_default: number
  marks: Mark[]
  phone: (Made & { max_mb: number; width: number; height: number; from: 'original' | 'loud' }) | null
  loud: (Made & { from: number; to: number }) | null
  busy: { phone?: { since: number }; loud?: { since: number }; suggest?: { since: number; job: string; queued: boolean } }
  errors: { phone?: string; loud?: string; suggest?: string }
  phone_mb: number
  lufs: number
  lufs_slack: number
  cost: { phone: number; loud: number; suggest: number }
  removed?: boolean
}

export type Platform = 'tiktok' | 'reels' | 'shorts' | 'all'
export interface Zone { top: number; bottom: number; left: number; right: number }

// The one table of the platforms' safe zones: how many pixels of a 1080x1920 frame their own interface covers (the
// name and search on top, the caption at the bottom, the buttons on the right). APPROXIMATE: the platforms publish no
// firm numbers, third-party guides differ by tens of pixels, and the apps change their layout; the page says so.
export const FRAME = { w: 1080, h: 1920 }
export const SAFE: Record<Exclude<Platform, 'all'>, Zone> = {
  tiktok: { top: 150, bottom: 480, left: 60, right: 140 },
  reels: { top: 220, bottom: 420, left: 60, right: 120 },
  shorts: { top: 180, bottom: 390, left: 60, right: 150 },
}
// «все сразу»: the worst of the three on every side
export function zoneOf(p: Platform): Zone {
  if (p !== 'all') return SAFE[p]
  const z = Object.values(SAFE)
  const max = (k: keyof Zone) => Math.max(...z.map((x) => x[k]))
  return { top: max('top'), bottom: max('bottom'), left: max('left'), right: max('right') }
}
// the zones are of a vertical 9:16 frame: on any other shape the platform adds bars and its interface lands elsewhere
export const isVertical = (v: { width: number; height: number }) => !!v.width && Math.abs(v.width / v.height - 9 / 16) < 0.02

// the video itself is already a phone's file: H.264 up to 1080p within the size - a copy would only be encoded anew
export const fitsPhone = (v: Video, maxMb: number) => v.codec === 'h264' && !v.hdr && Math.max(v.width, v.height) <= 1920 && v.size_mb <= maxMb

export const SHORTS_MAX_S = 180   // approximate as well: the platforms' length limits change

export async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true } catch { /* not a secure context (the page by LAN address) */ }
  const a = document.createElement('textarea')
  a.value = text
  a.style.position = 'fixed'
  a.style.opacity = '0'
  document.body.appendChild(a)
  a.select()
  const ok = document.execCommand('copy')
  a.remove()
  return ok
}

export const allText = (w: Words) => [w.title, w.description, w.hashtags].map((x) => x.trim()).filter(Boolean).join('\n\n')

// a file name for a download: the video's name without the characters Windows refuses
export const fileName = (name: string, suffix: string) => `${name.replace(/[\\/:*?"<>|]+/g, ' ').trim().slice(0, 80) || 'video'}${suffix}`
