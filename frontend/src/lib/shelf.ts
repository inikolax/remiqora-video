// The library's shelf over the videos (app/shelf.py): favourites, categories, tags, playlists, the studio's own trash.
// Every change goes to the server, then the list of videos and the shelf are read again.
import { reactive } from 'vue'
import { api, post } from './api'
import { S, banner, closeBannerText, loadProjects } from './store'
import { t } from '../i18n'

export interface Category { id: string; name: string; count: number }
export interface Playlist { id: string; name: string; items: string[]; count: number }
export type Kind = 'categories' | 'playlists'
export interface Change { fav?: boolean; cat?: string; add_tags?: string[]; remove_tags?: string[]; add_playlist?: string; remove_playlist?: string }

export const SH = reactive({
  categories: [] as Category[], playlists: [] as Playlist[], tags: [] as { name: string; count: number }[],
  favorites: 0, trash: 0, trashed: [] as string[], broken: null as string | null, loaded: false,
})

const fail = (e: unknown) => banner((e as Error).message)
export async function loadShelf() {
  try { Object.assign(SH, await api('/api/shelf'), { loaded: true }) } catch (e) { fail(e) }
}
export const reload = () => Promise.all([loadShelf(), loadProjects()])

// one request, then everything read again - also after a refusal, so the page never shows what did not happen
async function run<T>(fn: () => Promise<T>): Promise<T | null> {
  try { return await fn() } catch (e) { fail(e); return null } finally { await reload() }
}

export const change = (ids: string[], body: Change) => run(() => post('/api/shelf/videos', { ids, ...body }))
export const create = (kind: Kind, name: string) => run(() => post<{ id: string }>(`/api/shelf/${kind}`, { name }))
export const rename = (kind: Kind, id: string, name: string) => run(() => api(`/api/shelf/${kind}/${id}`, { method: 'PUT', body: { name } }))
export const drop = (kind: Kind, id: string) => run(() => api(`/api/shelf/${kind}/${id}`, { method: 'DELETE' }))
export const reorder = (kind: Kind, order: string[]) => run(() => api(`/api/shelf/${kind}`, { method: 'PUT', body: { order } }))
export const reorderItems = (id: string, items: string[]) => run(() => api(`/api/shelf/playlists/${id}/items`, { method: 'PUT', body: { items } }))

export async function restore(ids: string[]) { await run(() => post('/api/shelf/restore', { ids })) }
export async function toTrash(ids: string[]) {
  const one = ids.length === 1 ? S.projects.find((p) => p.id === ids[0])?.name : ''
  const text = one ? t('organize.trashedOne', { name: one }) : t('organize.trashedN', ids.length)
  if (!await run(() => post('/api/shelf/trash', { ids }))) return
  closeBannerText(text)   // an older one with the same words would undo something else
  banner(text, 'info', undefined, { label: t('organize.undo'), run: () => { restore(ids) } })
}

interface Purged { removed: string[]; kept: { name: string; reason: string }[]; shots_to: { id: string; name: string }[] }
const quoted = (xs: { name: string; id?: string }[]) => xs.map((x) => `«${x.name || x.id}»`).join(', ')
// for good (into the Windows Recycle Bin): the ids, null - the whole trash
export async function purge(ids: string[] | null) {
  const r = await run(() => post<Purged>(ids ? '/api/shelf/purge' : '/api/shelf/empty', ids ? { ids } : undefined))
  if (!r) return
  if (r.shots_to.length) banner(t('shelf.del.shotsTo', { names: quoted(r.shots_to) }), 'info')
  if (r.kept.length) banner(r.kept.map((x) => t('organize.kept', { name: x.name, reason: x.reason })).join('\n'))
}

export function askName(title: string, value = ''): string {
  return (prompt(title, value) || '').trim()
}
