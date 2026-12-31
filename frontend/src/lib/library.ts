// The library's data (views/LibraryView.vue, views/ActorEditor.vue): actors, songs, heroes of past videos, and a job
// waited for. The server side of «used», «candidates», the photo check, translate and describe arrives with its own
// branch: every call here says «not available» (a 404) in a value, never as a crash.
import { api, post } from './api'
import { S } from './store'
import { currentLocale, t } from '../i18n'
import { lookName } from './looks'
import type { Job } from './types'

export type Kind = 'person' | 'animal' | 'robot' | 'creature'
export const KINDS: Kind[] = ['person', 'animal', 'robot', 'creature']
export interface Used { project: string; name: string }
export interface Try { file: string; look: string; seed: number; frame?: 'face' | 'body'; pair?: string }
export interface Actor {
  id: string; name: string; kind: string; look: string; created?: string
  look_en: string; look_ru: string; outfit_en: string; outfit_ru: string; voice_en: string; voice_ru?: string
  images: Record<string, number>; tries?: Try[]
  used?: Used[]; has_sheet?: boolean; has_photo?: boolean; photo_drawn?: boolean
  loras?: { model: string; id: string; strength: number }[]   // the character LoRA (ActorLoras)
  pic_loras?: PicLoras   // the LoRA the actor's own pictures are drawn with (the form's «LoRA для …»)
}
// per picture model: "krea" - Krea 2 (the photo drawn from the look), "flux2" - FLUX.2 Klein (the sheet, the tries, the photo)
export interface PicLoras { krea?: { id: string; name: string; strength: number }[]; moss?: { id: string; name: string; strength: number }[]; flux2?: { id: string; name: string; strength: number }[] }
export interface Song { id: string; title: string; duration: number; created: number | string; has_lyrics: boolean; used: Used[] }
export interface Candidate {
  project: string; project_name: string; node: string | null; cast: number | null; name: string; kind: string
  look_ru: string; look_en: string; image: string; updated?: number | string
}
export interface CheckNote { level: 'ok' | 'warn'; text: string }
export interface Check { w: number; h: number; faces: number; face_px: number; ok: boolean; notes: CheckNote[] }

export const isMissing = (e: unknown) => (e as { status?: number })?.status === 404 || (e as { status?: number })?.status === 405

// The picture of an actor; `v` (its age from the server) keeps a redrawn one from staying cached.
export const picUrl = (a: Pick<Actor, 'id' | 'images'>, which: 'face' | 'photo' | 'turn' | 'original') =>
  a.images?.[which] ? `/api/actors/${a.id}/image/${which}?v=${a.images[which]}` : ''
// the face on a card: the sheet's face, else the photo
export const faceUrl = (a: Pick<Actor, 'id' | 'images'>) => picUrl(a, 'face') || picUrl(a, 'photo')
// what an actor brings into a video (the card's line): a picture to play from, the sheet, a voice, a character LoRA
export const hasFace = (a: Actor) => !!(a.has_photo ?? a.images?.photo) || !!a.images?.face || !!a.images?.ref
export const hasVoice = (a: Actor) => !!((a.voice_ru || '').trim() || (a.voice_en || '').trim())
export const hasSheet = (a: Actor) => a.has_sheet ?? !!a.images?.turn
export const hasPhoto = (a: Actor) => a.has_photo ?? !!a.images?.photo

export async function listActors(): Promise<Actor[]> {
  const r = await api<Actor[] | { actors: Actor[] }>('/api/actors')
  return Array.isArray(r) ? r : r.actors
}
export async function getActor(id: string): Promise<Actor | null> {
  return (await listActors()).find((a) => a.id === id) || null
}
export const listSongs = () => api<Song[]>('/api/songs')
export const listCandidates = () => api<Candidate[]>('/api/actors/candidates')

// the route of the video a project id belongs to (a graph project has its own canvas)
export const projectRoute = (id: string) => (S.projects.find((p) => p.id === id)?.kind === 'graph' ? `/g/${id}` : `/p/${id}`)

// the studio's queue: a job polled each second until it ends. `tick` hears each state; the result is the finished job
// (null when the page asked to stop waiting). A failed job comes back with its status, not as an exception.
export async function waitJob(first: Job, tick: (j: Job) => void, alive: () => boolean = () => true): Promise<Job | null> {
  let j = first, fails = 0
  tick(j)
  while (j.status === 'queued' || j.status === 'running') {
    await new Promise((ok) => setTimeout(ok, 1000))
    if (!alive()) return null
    // one lost poll (the server restarting, a network blink) is not the end of the wait: three in a row are
    try { j = await api<Job>(`/api/jobs/${j.id}`); fails = 0 } catch { if (++fails >= 3) return null; continue }
    tick(j)
  }
  return j
}

// A new actor with only a name (the server wants one); the editor fills the rest.
export async function createActor(name: string, extra: Partial<Actor> = {}): Promise<Actor> {
  return post<Actor>('/api/actors', { name, kind: 'person', look_en: '', look_ru: '', outfit_en: '', outfit_ru: '', voice_en: '', voice_ru: '', look: '', ...extra })
}
export async function uploadPhoto(id: string, file: File): Promise<Actor & { check?: Check }> {
  const fd = new FormData()
  fd.append('file', file)
  return api(`/api/actors/${id}/photo`, { method: 'POST', body: fd })
}
export const IMAGE_RE = /\.(png|jpe?g|webp)$/i
export const isImage = (f: File) => f.type.startsWith('image/') || IMAGE_RE.test(f.name)
export const baseName = (f: File) => f.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').trim()

// a date from the server (seconds, milliseconds or an ISO string) in the interface's language
export function dateOf(v: number | string | undefined): string {
  if (v === undefined || v === '') return ''
  const d = typeof v === 'number' ? new Date(v < 1e12 ? v * 1000 : v) : new Date(v)
  if (isNaN(+d)) return ''
  return d.toLocaleDateString(currentLocale() === 'en' ? 'en-US' : 'ru-RU', { day: 'numeric', month: 'short', year: 'numeric' })
}

// ---- the actor's pictures in the global viewer (lib/zoom.ts) ----
// One list per actor, in this order: photo, face, sheet, the original (when the server says it has one), the tries.
// `bust` is the editor's counter that keeps a redrawn picture from coming out of the browser's cache.
import { openZoom, type Pic } from './zoom'
export type ActorPicKey = 'photo' | 'face' | 'turn' | 'original' | `try:${string}`
export function actorImg(a: Pick<Actor, 'id' | 'images'>, which: 'photo' | 'face' | 'turn' | 'original', bust = 0) {
  const v = a.images?.[which]
  return v ? `/api/actors/${a.id}/image/${which}?v=${v}&b=${bust}` : ''
}
export const tryImg = (a: Pick<Actor, 'id'>, file: string, bust = 0) => `/api/actors/${a.id}/tries/${file}?b=${bust}`
export function actorPics(a: Actor, bust = 0): (Pic & { key: ActorPicKey })[] {
  const nm = a.name || t('library.untitled')
  const out: (Pic & { key: ActorPicKey })[] = []
  const add = (key: 'photo' | 'face' | 'turn' | 'original', label: string) => { const src = actorImg(a, key, bust); if (src) out.push({ key, src, label: `${nm} · ${label}` }) }
  add('photo', t('library.photo')); add('face', t('library.face')); add('turn', t('library.sheet')); add('original', t('library.original'))
  for (const x of a.tries || []) {
    const fr = t(`library.frame.${x.frame === 'body' ? 'body' : 'face'}`)
    out.push({ key: `try:${x.file}`, src: tryImg(a, x.file, bust), label: `${nm} · ${t('library.tryOf', { look: lookName(x.look), frame: fr })}` })
  }
  return out
}
export function openActorPic(a: Actor, key: ActorPicKey, bust = 0) {
  const list = actorPics(a, bust), p = list.find((x) => x.key === key)
  if (p) openZoom(p.src, p.label, list)
}
