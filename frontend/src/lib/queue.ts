// The queue panel (QueuePanel.vue, opened from the header's GPU pill): the history of recent jobs, the panel's two
// browser settings (open by itself on a new job; tell when a job ends while the tab is hidden), where a job's
// «Открыть» leads, and the browser notification itself.
import { reactive, watch } from 'vue'
import { api, post } from './api'
import { t } from '../i18n'
import { S, banner, jobKindName, live, onJobEnd, pollJobs, projectName, stageKind } from './store'
import type { Job } from './types'

const KEY = 'remiqora_video_queue'
const saved = (() => { try { return JSON.parse(localStorage.getItem(KEY) || '{}') } catch { return {} } })()

export const Q = reactive({
  open: false,
  autoOpen: !!saved.autoOpen,   // a new job opens the panel (off by default)
  notify: !!saved.notify,       // a browser notification when a job ends while the tab is hidden
  rows: [] as Job[],            // GET /api/jobs/history while the panel is open
  loaded: false,
})
const keepQ = () => { try { localStorage.setItem(KEY, JSON.stringify({ autoOpen: Q.autoOpen, notify: Q.notify })) } catch { /* private window */ } }

// --- the history: polled only while the panel is open ---
let timer: number | undefined
export async function loadHistory() {
  try { Q.rows = await api<Job[]>('/api/jobs/history?n=50'); Q.loaded = true } catch { /* the server is restarting */ }
}
watch(() => Q.open, (on) => {
  clearInterval(timer)
  if (on) { loadHistory(); timer = window.setInterval(loadHistory, 1500) }
})

// --- what a row says ---
const KINDS = ['render', 'take', 'graph', 'graph-llm', 'scene', 'voice', 'draw', 'frame', 'place', 'places', 'lyrics', 'write', 'rewrite',
  'translate', 'describe', 'autopilot', 'actor_photo', 'actor_sheet', 'actor_tries', 'cast_tries', 'item_photo', 'unlike']
export const titleOf = (j: Job) => {
  const k = j.kind === 'autopilot' ? 'autopilot' : j.kind === 'write' || j.kind === 'rewrite' || j.kind === 'graph-llm' || j.kind === 'translate' || j.kind === 'describe' ? j.kind : stageKind(j)
  return KINDS.includes(k) ? t(`queue.kind.${k}`) : jobKindName(j)
}
// the project's (or the song's) name, the scene, the model
export function whereOf(j: Job): string {
  const p = j.params || {}, out: string[] = []
  if (p.project) out.push(`«${projectName(p.project)}»`)
  else if (p.name) out.push(`«${p.name}»`)
  if (p.scene != null && typeof p.scene === 'number') out.push(t('queue.sceneN', { n: p.scene + 1 }))
  const model = p.model_name || (j.kind === 'graph-llm' || j.kind === 'describe' || j.kind === 'translate' ? '' : p.model)
  if (model && typeof model === 'string') out.push(model)
  return out.join(' · ')
}
// a duration in words: 45 с, 3 мин 10 с, 1 ч 05 мин
export function dur(s: number): string {
  s = Math.max(0, Math.round(s))
  if (s < 60) return t('queue.durS', { s })
  if (s < 3600) return t('queue.durM', { m: Math.floor(s / 60), s: s % 60 })
  return t('queue.durH', { h: Math.floor(s / 3600), m: String(Math.floor((s % 3600) / 60)).padStart(2, '0') })
}
export const clock = (ts?: number | null) => (ts ? new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '')

// where «Открыть» leads: the project (its video for a render), the graph with the node, the lab, the actor, the item
export function targetOf(j: Job): string | null {
  const p = j.params || {}, pid = p.project as string | undefined
  if (pid) {
    if (j.kind === 'graph' || j.kind === 'graph-llm') {
      const node = p.node || p.targets?.[0] || p.ids?.[0]
      return `/g/${pid}${node ? `?node=${encodeURIComponent(node)}` : ''}`
    }
    if (j.kind === 'release') return `/${p.canvas ? 'g' : 'p'}/${pid}/release`
    return `/p/${pid}${j.kind === 'render' || (j.kind === 'autopilot' && j.status === 'done') ? '/video' : ''}`
  }
  if (j.kind === 'scene') return '/lab'
  if (p.actor) return `/library/actors/${p.actor}`
  if (p.item) return `/library/items/${p.item}`
  if (j.kind === 'lyrics') return '/library/songs'
  return null
}

// --- the actions ---
export async function toFront(j: Job) {
  try { await post(`/api/jobs/${j.id}/front`); await Promise.all([pollJobs(), loadHistory()]) } catch (e) { banner((e as Error).message) }
}
export async function retry(j: Job) {
  try {
    const n = await post<Job>(`/api/jobs/${j.id}/retry`)
    S.jobs = [...S.jobs, n]
    banner(t('queue.retried', { what: titleOf(j) }), 'info')
    await Promise.all([pollJobs(), loadHistory()])
  } catch (e) { banner((e as Error).message) }
}
export async function unqueue(j: Job) {
  try { await post(`/api/jobs/${j.id}/cancel`); await Promise.all([pollJobs(), loadHistory()]) } catch (e) { banner((e as Error).message) }
}

// --- the settings ---
export const notifySupported = () => typeof window !== 'undefined' && 'Notification' in window
export const notifyBlocked = () => notifySupported() && Notification.permission === 'denied'
export function setAutoOpen(on: boolean) { Q.autoOpen = on; keepQ() }
// the permission is asked only here, by the user's own click on the toggle
export async function setNotify(on: boolean) {
  if (!on) { Q.notify = false; keepQ(); return }
  if (!notifySupported()) { banner(t('queue.notifyNone'), 'info'); return }
  let p = Notification.permission
  if (p === 'default') { try { p = await Notification.requestPermission() } catch { p = 'denied' } }
  if (p !== 'granted') { banner(t('queue.notifyDenied'), 'info'); return }
  Q.notify = true
  keepQ()
}

// --- the hooks: set up once by the header (StatusBar) ---
let hooked = false
export function hookQueue(go: (to: string) => void) {
  if (hooked) return
  hooked = true
  // a job's end while the tab is hidden: a notification; a click brings the tab forward and opens the result
  onJobEnd((j) => {
    if (!Q.notify || !document.hidden || !notifySupported() || Notification.permission !== 'granted') return
    if (j.status === 'cancelled') return
    const where = whereOf(j)
    const title = j.status === 'error' ? t('queue.nFailed', { what: titleOf(j) }) : t('queue.nDone', { what: titleOf(j) })
    const stop = j.kind === 'graph' && j.result?.stopped   // «Сделать ролик» waits for the user
    const body = [where, stop ? t(`graph.make.stopped.${stop}`) : '', j.status === 'error' ? j.error || t('misc.jobFailed') : ''].filter(Boolean).join('\n')
    try {
      const icon = (document.querySelector('link[rel="icon"]') as HTMLLinkElement | null)?.href
      const n = new Notification(title, { body, tag: `rv-job-${j.id}`, ...(icon ? { icon } : {}) })
      n.onclick = () => { window.focus(); const to = targetOf(j); if (to) go(to); Q.open = true; n.close() }
    } catch { /* a phone's browser wants a service worker for notifications: none then */ }
  })
  // a new job seen: the panel opens by itself when asked to (the jobs on the page's load do not count)
  const known = new Set(S.jobs.map((j) => j.id)), since = Date.now() / 1000 - 30
  watch(() => S.jobs.map((j) => j.id).join(','), () => {
    let fresh = false
    for (const j of S.jobs) { if (!known.has(j.id)) { known.add(j.id); if (live(j) && (j.created || 0) > since) fresh = true } }
    if (fresh && Q.autoOpen) Q.open = true
  })
}
