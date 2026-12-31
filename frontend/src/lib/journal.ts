// The journal (app/journal.py): what ran, across restarts, and «Пока вас не было» on the home. `watchPresence` tells
// the server the user is here (an input, at most once a minute), which is what «since the last visit» is counted from.
import { reactive } from 'vue'
import { api, post } from './api'
import type { Job } from './types'

export interface Entry {
  id: string; t: number; kind: string; status: 'done' | 'error' | 'stopped'; took: number
  pid?: string; name?: string; exists?: boolean; scenes?: number; videos?: number; waits?: string; error?: string
  node?: string; actor?: string; item?: string; scene?: number
}
export interface Waiting { pid: string; name: string; why: 'ask' | 'paused' | 'script' | 'frames'; kind: string }
export interface Since {
  show: boolean; since: number; videos: number; scenes: number; failed: number; other: number; busy: number
  events: Entry[]; waiting: Waiting[]
}

export const J = reactive({ open: false, events: [] as Entry[], loaded: false, failed: '', since: null as Since | null })

export async function loadJournal() {
  try { J.events = (await api<{ events: Entry[] }>('/api/journal')).events; J.failed = '' } catch (e) { J.failed = (e as Error).message }
  J.loaded = true
}
export async function loadSince() {
  try { J.since = await api<Since>('/api/journal/since') } catch { J.since = null /* no card is better than a wrong one */ }
}
// the card hidden, or the whole journal opened: they know
export async function markSeen() {
  J.since = null
  try { await post('/api/journal/seen') } catch { /* it comes back with the next read */ }
}
export async function openJournal() {
  J.open = true
  await loadJournal()
  markSeen()
}

export function watchPresence(): () => void {
  let last = 0
  const ping = () => {
    if (document.visibilityState !== 'visible' || Date.now() - last < 60_000) return
    last = Date.now()
    post('/api/journal/here').catch(() => { last = 0 })
  }
  const events = ['pointerdown', 'pointermove', 'keydown', 'wheel']
  events.forEach((e) => window.addEventListener(e, ping, { passive: true }))
  return () => events.forEach((e) => window.removeEventListener(e, ping))
}

// a line as the queue's job, for its title and its «Открыть» (lib/queue.ts titleOf, targetOf)
export const asJob = (e: { kind: string; status?: string; pid?: string; node?: string; actor?: string; item?: string }) =>
  ({ id: '', kind: e.kind, status: e.status === 'stopped' ? 'cancelled' : e.status || 'done', progress: {},
     params: { project: e.pid, node: e.node, actor: e.actor, item: e.item } }) as unknown as Job

// which filter of the panel a kind falls under
export type KindGroup = 'video' | 'picture' | 'writer'
export const groupOf = (kind: string): KindGroup =>
  ['render', 'autopilot', 'take', 'graph', 'scene'].includes(kind) ? 'video'
    : ['write', 'rewrite', 'graph-llm', 'translate', 'describe', 'lyrics', 'places'].includes(kind) ? 'writer' : 'picture'
