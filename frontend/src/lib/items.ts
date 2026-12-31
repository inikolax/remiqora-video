// The item library's data (views/ItemEditor.vue, components/library/ItemsSection.vue): clothes and props with a photo.
import { api, post } from './api'
import { currentLocale, t } from '../i18n'
import { openZoom } from './zoom'

export interface ItemKind { id: string; ru: string; en: string; group: 'clothes' | 'props' }
export interface Item {
  id: string; name: string; kind: string; desc_ru: string; desc_en: string; created?: string
  images: Record<string, number>; group?: 'clothes' | 'props'
}
export const MAX_ITEMS = 4
export const GROUPS = ['all', 'clothes', 'props'] as const

export async function loadItems(): Promise<{ items: Item[]; kinds: ItemKind[] }> {
  return api<{ items: Item[]; kinds: ItemKind[] }>('/api/items')
}
export async function listItems(): Promise<Item[]> {
  return (await loadItems()).items
}
export async function getItem(id: string): Promise<Item | null> {
  return (await listItems()).find((a) => a.id === id) || null
}
export const createItem = (name: string, extra: Partial<Item> = {}) => post<Item>('/api/items', { name, kind: 'prop', desc_ru: '', desc_en: '', ...extra })
export async function uploadItemPhoto(id: string, file: File): Promise<Item> {
  const fd = new FormData()
  fd.append('file', file)
  return api<Item>(`/api/items/${id}/photo`, { method: 'POST', body: fd })
}
// the photo; `v` (its age from the server) keeps a redrawn one from staying cached, `bust` is the form's counter
export const itemPhoto = (a: Pick<Item, 'id' | 'images'>, bust = 0) => (a.images?.photo ? `/api/items/${a.id}/image?v=${a.images.photo}&b=${bust}` : '')
export const kindLabel = (kinds: ItemKind[], id: string) => {
  const k = kinds.find((x) => x.id === id)
  return k ? (currentLocale() === 'en' ? k.en : k.ru) : id
}
export function openItemPhoto(a: Item, bust = 0) {
  const src = itemPhoto(a, bust)
  if (src) openZoom(src, a.name || t('items.untitled'), [{ src, label: a.name || t('items.untitled') }])
}
