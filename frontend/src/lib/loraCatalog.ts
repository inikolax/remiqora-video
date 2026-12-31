// The LoRA catalogue (app/lora_catalog.py): every LoRA file of this PC's folders a video or a picture can take, parsed
// (name, type, trigger, «вставлять самой») or «не разобрана», with the model its folder says and what it is attached to.
// The one picker everywhere (LoraChip + LoraAdd) is fed from here: only the LoRA of the family that draws there, the
// recommended strength as the default, the type and the trigger beside the name.
import { reactive } from 'vue'
import { api, post } from './api'
import { S } from './store'
import type { Lib } from '../components/LoraAdd.vue'

export type Family = 'h3' | 'ltx23' | 'ltx25' | 'wan5b' | 'krea' | 'moss' | 'flux2'
export type LoraType = 'style' | 'character' | 'motion' | 'other'
export const TYPES: LoraType[] = ['style', 'character', 'motion', 'other']
// the one strength scale (lora_catalog.LO / HI): slider LoRAs take a minus or more than 1.5; dragging a chip covers 0-1.5,
// the typed number the rest
export const SCALE = { min: -5, max: 5, step: 0.05, drag: 1.5 }
export interface Attached { kind: 'look' | 'actor'; id: string; name: string; strength: number }
export interface Entry {
  key: string; id: string; model: Family; model_name: string; kind: 'video' | 'picture'; file: string; folder: string
  parsed: boolean; name: string; type: LoraType | ''; trigger: string; trigger_file: string; insert_trigger: boolean; insert_default: boolean
  strength: number; verdict: string; note: string; preview: string | null; attached: Attached[]
}
export interface Attach { model: string; id: string; strength: number }   // a look's / an actor's `loras`
export interface Pick { id: string; name: string; strength: number }

export const C = reactive({ list: [] as Entry[], families: [] as { id: Family; name: string; kind: string }[], loaded: false, error: '' })

let loading: Promise<void> | null = null
export function loadCatalog(force = false): Promise<void> {
  if (C.loaded && !force) return Promise.resolve()
  if (loading && !force) return loading
  loading = api<{ loras: Entry[]; families: typeof C.families }>('/api/lora-catalog').then((r) => {
    C.list = r.loras; C.families = r.families; C.loaded = true; C.error = ''
  }).catch((e) => { C.error = (e as Error).message }).finally(() => { loading = null })
  return loading
}
export async function rescan() {
  const r = await post<{ loras: Entry[] }>('/api/lora-catalog/rescan', {})
  C.list = r.loras
}

// a video card's id -> its LoRA family (rq_ imports shoot as theirs, FastWan takes WAN's)
export const familyOf = (model: string): Family => {
  const m = (model || 'h3').replace(/^rq_/, '')
  return (m.startsWith('wan5b') ? 'wan5b' : m) as Family
}
// whose LoRA the pictures from words take (portraits, places): the model's chosen in «Настройки»; none with FLUX.3
export type PicFam = 'krea' | 'moss' | 'flux2'
const TEXT_FAMS: Record<string, PicFam[]> = { krea2: ['krea'], moss: ['moss'], flux2: ['flux2'], flux3: [] }
export const textFams = (): PicFam[] => TEXT_FAMS[S.cfg?.drawers?.text || 'krea2'] || ['krea']
// every picture family of a video: the portraits' and places', then the scene frames' (FLUX.2), each once
export const picFams = (): PicFam[] => [...new Set<PicFam>([...textFams(), 'flux2'])]
// FLUX.2 draws the portraits too: its LoRA are one list for both
export const fluxBoth = () => textFams().includes('flux2')
export const familyName = (f: string) => C.families.find((x) => x.id === f)?.name || f
export const entryOf = (model: string, id: string) => C.list.find((e) => e.model === familyOf(model) && e.id === id)
export const forFamily = (f: string) => C.list.filter((e) => e.model === familyOf(f))

// the picker's list (LoraAdd): the family's LoRA, parsed first, each with its type and trigger
export function catalogLib(f: string, t: (k: string, p?: any) => string, only?: LoraType): Lib[] {
  return forFamily(f).filter((e) => !only || e.type === only || !e.parsed).map((e) => ({
    id: e.id, name: e.name, strength: e.strength,
    badge: e.parsed ? (e.type ? t(`lora.type.${e.type}`) : '') : t('lora.unparsed'),
    hint: e.trigger ? t('lora.trig', { x: e.trigger }) : '', warn: !e.parsed,
  }))
}
export const pickOf = (l: Lib): Pick => ({ id: l.id, name: l.name, strength: l.strength ?? 0.8 })
export const fmt = (v: number) => (+v).toFixed(2)
export const clampStrength = (v: number) => Math.round(Math.min(SCALE.max, Math.max(SCALE.min, v)) / SCALE.step) * SCALE.step

// the look's / the actor's LoRA as rows (name and type from the catalogue)
export const attachedRows = (items: Attach[] | undefined) => (items || []).map((a) => {
  const e = entryOf(a.model, a.id)
  return { ...a, name: e?.name || a.id.split('/').pop()!.replace(/\.safetensors$/, ''), type: e?.type || '', trigger: e?.trigger || '', model_name: familyName(a.model), entry: e }
})

export interface RecordBody { model: string; id: string; name: string; type: LoraType; trigger: string; insert_trigger: boolean; strength: number; attach?: { kind: 'none' | 'look' | 'actor'; id: string } }
export async function saveRecord(b: RecordBody): Promise<Entry> {
  const e = await api<Entry>('/api/lora-catalog', { method: 'PUT', body: b })
  const i = C.list.findIndex((x) => x.key === e.key)
  if (i >= 0) C.list[i] = e
  return e
}
export const forgetRecord = (model: string, id: string) => post('/api/lora-catalog/forget', { model, id }).then(() => loadCatalog(true))
export const openFolder = (model: string) => post('/api/lora-catalog/open/' + encodeURIComponent(model), {})
export const putActorLoras = (aid: string, loras: Attach[]) =>
  api(`/api/actors/${encodeURIComponent(aid)}/loras`, { method: 'PUT', body: { loras } })

// «LoRA в этом ролике» (GET /api/projects/{pid}/loras)
export interface VRow {
  key: string; id: string; model: Family; model_name: string; name: string; type: LoraType | ''; trigger: string; insert: boolean; strength: number
  origin: { kind: 'look' | 'actor' | 'manual' | 'scene' | 'scene_own'; name?: string; i?: number; n?: number }; applies: boolean; off?: boolean; foreign?: boolean
}
export interface VideoLoras { model: Family; model_name: string; video: VRow[]; pictures: VRow[]; scenes: VRow[] }
export const videoLoras = (pid: string) => api<VideoLoras>(`/api/projects/${encodeURIComponent(pid)}/loras`)
