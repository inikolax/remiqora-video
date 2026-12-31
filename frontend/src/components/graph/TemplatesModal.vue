<script setup lang="ts">
// «Витрина холстов» - the templates window as a gallery. Cards with a cover (a
// still of a real video of the kind, else the graph drawn), the name, one line of purpose, what to give, the models and
// the GPU time on this card; tag pills and a search above; the mouse over a card shows a bigger preview beside it; a
// click opens its details (what it does, what to give) with «Открыть холст» (home: `mode` new) or «Вставить на холст»
// (the canvas: `mode` insert). Built-in templates and the user's; a template goes out as a JSON file and comes back in
// from one («Загрузить из JSON»: it becomes the user's). Two shelves: «Готовые графы» (the home shows only these) and
// «Кусочки» (the canvas opens here); a piece says which selected node it connects to by itself (lib/tplAttach.ts).
// Templates of the shelf «hidden» are not shown; the user's own are on both shelves.
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpModal from '../help/HelpModal.vue'
import TplCover from './TplCover.vue'
import { banner } from '../../lib/store'
import { download, list, load } from '../../lib/templates'
import { TAG_ORDER, coverOf, gpuName, gpuTime, modelsOf, onShelf as onShelfOf, type GalleryTpl, type TagId } from '../../lib/tplGallery'
import { mins } from '../../lib/format'
import { api } from '../../lib/api'
import { currentLocale } from '../../i18n'

const props = defineProps<{ open: boolean; mode: 'insert' | 'new'; selected?: number; selectedType?: string; model?: string }>()
const emit = defineEmits<{ close: []; pick: [t: GalleryTpl | null]; save: []; export: [] }>()
const { t, te } = useI18n()
const all = ref<GalleryTpl[]>([])
const q = ref('')
const tag = ref<TagId | 'all' | 'own'>('all')
const shelf = ref<'graph' | 'piece'>('graph')
const fresh = ref<string | null>(null)
const fileEl = ref<HTMLInputElement | null>(null)
const busy = ref(false)
const opening = ref('')
const detail = ref<GalleryTpl | null>(null)
const rootEl = ref<HTMLElement | null>(null)
let gridScroll = 0

async function reload() { try { all.value = (await list()) as GalleryTpl[] } catch (e) { banner((e as Error).message) } }
watch(() => props.open, async (on) => {
  if (!on) return
  q.value = ''; tag.value = 'all'; detail.value = null; opening.value = ''
  shelf.value = props.mode === 'insert' ? 'piece' : 'graph'
  await reload()
  if (shelf.value === 'piece' && !all.value.some((x) => x.shelf === 'piece')) shelf.value = 'graph'   // no pieces: not an empty window
})
defineExpose({ reload })

// the two shelves; counts, pills and the search work within the one shown
const SHELVES = ['graph', 'piece'] as const
const onShelf = (s: 'graph' | 'piece') => all.value.filter((x) => onShelfOf(x, s))
const shown = computed(() => onShelf(shelf.value))
function toShelf(s: 'graph' | 'piece') {
  shelf.value = s
  if (!pills.value.some((p) => p.id === tag.value)) tag.value = 'all'
}
// the pills: only the tags some template has, «Мои» when there are own ones
const pills = computed(() => {
  const have = new Set(shown.value.flatMap((x) => x.tags || []))
  const out: { id: TagId | 'all' | 'own'; n: number }[] = [{ id: 'all', n: shown.value.length }]
  for (const id of TAG_ORDER) if (have.has(id)) out.push({ id, n: shown.value.filter((x) => x.tags?.includes(id)).length })
  const own = shown.value.filter((x) => x.own).length
  if (own) out.push({ id: 'own', n: own })
  return out
})
const cards = computed(() => {
  const w = q.value.trim().toLowerCase()
  const hit = shown.value.filter((x) => (tag.value === 'all' || (tag.value === 'own' ? x.own : x.tags?.includes(tag.value)))
    && (!w || [x.name, x.about, x.purpose, ...(x.tags || []).map((k) => t(`tplg.tag.${k}`))].join(' ').toLowerCase().includes(w)))
  return [...hit.filter((x) => x.own), ...hit.filter((x) => !x.own)]   // the user's newest first, then the built-in ones in order
})
const showEmpty = computed(() => props.mode === 'new' && !q.value && tag.value === 'all')

const purpose = (tp: GalleryTpl) => tp.purpose || tp.about
// what a piece will connect itself to, and whether the selection fits it now
const fits = (tp: GalleryTpl) => !!tp.attach && tp.attach.type === props.selectedType
function attachLine(tp: GalleryTpl) {
  if (props.mode !== 'insert' || !tp.attach) return ''
  const k = te(`tplg.attach.${tp.attach.type}.on`) ? tp.attach.type : 'other'
  return t(`tplg.attach.${k}.${fits(tp) ? 'on' : 'off'}`)
}
const NEED_ICON: Record<string, string> = { photo: 'photo', song: 'music', track: 'music', hero: 'user', idea: 'bulb', prompt: 'pen', footage: 'film', item: 'box' }
const needs = (tp: GalleryTpl) => (tp.needs || []).map((k) => ({ k, name: t(`tplg.need.${k}`), icon: NEED_ICON[k] || 'dot' }))
const samples = (tp: GalleryTpl) => (tp.sample || []).map((k) => t(`tplg.need.${k}`))
const timeOf = (tp: GalleryTpl) => {
  const v = gpuTime(tp, props.model)
  if (!v) return ''
  const s = v.total < 60 ? t('tplg.under') : mins(v.total)
  return v.perScene ? t('tplg.timeScene', { t: s }) : t('tplg.time', { t: s })
}
const timeTitle = computed(() => t('tplg.timeTitle', { gpu: gpuName() || t('tplg.thisGpu') }))
const firstTag = (tp: GalleryTpl) => (tp.own ? t('tplg.mine') : tp.tags?.[0] ? t(`tplg.tag.${tp.tags[0]}`) : '')

// ---------- the details ----------
const body = () => rootEl.value?.closest('.hm-body') as HTMLElement | null
async function show(tp: GalleryTpl) {
  gridScroll = body()?.scrollTop || 0
  detail.value = tp
  await nextTick()
  const b = body()
  if (b) b.scrollTop = 0
  rootEl.value?.querySelector<HTMLElement>('.tg-dt-back')?.focus()
}
async function back() {
  const was = detail.value?.id || ''
  detail.value = null
  await nextTick()
  const b = body()
  if (b) b.scrollTop = gridScroll
  rootEl.value?.querySelector<HTMLElement>(`[data-id="${CSS.escape(was)}"]`)?.focus()
}
function go(tp: GalleryTpl | null) {
  if (opening.value) return
  if (props.mode === 'new') opening.value = tp?.id || 'empty'   // the home makes the graph and moves to its canvas
  emit('pick', tp)
  if (props.mode === 'new') setTimeout(() => { opening.value = '' }, 8000)   // a failed create says so in a banner: the buttons come back
}
watch(all, () => { if (detail.value) detail.value = all.value.find((x) => x.id === detail.value!.id) || null })

async function onFile(e: Event) {
  const files = [...((e.target as HTMLInputElement).files || [])]
  ;(e.target as HTMLInputElement).value = ''
  busy.value = true
  for (const f of files) {
    try {
      const tpl = await load(f)
      fresh.value = tpl.id
      const d = tpl.dropped, lost = d && (d.nodes || d.edges)
        ? t('graph.tp.skipped', { what: [d.nodes && t('graph.tp.nodes', d.nodes), d.edges && t('graph.tp.edges', d.edges)].filter(Boolean).join(t('graph.tp.and')) }) : ''
      banner(t('graph.tp.loaded', { name: tpl.name, lost }), 'info')
    } catch (err) { banner((err as Error).message) }
  }
  busy.value = false
  tag.value = 'all'
  await reload()
}
async function drop(tpl: GalleryTpl) {
  if (!confirm(t('graph.tp.dropAsk', { name: tpl.name }))) return
  try { await api(`/api/graph/templates/${encodeURIComponent(tpl.id)}`, { method: 'DELETE' }); detail.value = null; await reload() } catch (e) { banner((e as Error).message) }
}
const when = (s?: number | null) => (s ? new Date(s * 1000).toLocaleDateString(currentLocale() === 'en' ? 'en-US' : 'ru-RU', { day: 'numeric', month: 'long' }) : '')
</script>

<template>
  <HelpModal :open="open" :title="mode === 'new' ? t('tplg.title') : t('tplg.titleInsert')" icon="layers" xl @close="emit('close')">
    <div ref="rootEl" class="tg">
      <!-- one template's details -->
      <section v-if="detail" class="tg-dt" :aria-label="detail.name">
        <button type="button" class="ghost tg-dt-back" @click="back"><Icon name="back" />{{ t('tplg.back') }}</button>
        <div class="tg-dt-main">
          <div class="tg-dt-pics">
            <TplCover :tp="detail" big play />
            <figure v-if="coverOf(detail)" class="tg-dt-scheme">
              <TplCover :tp="detail" big diagram-only />
              <figcaption>{{ t('tplg.sizeH') }} · {{ t('tplg.nodes', detail.size || 0) }}</figcaption>
            </figure>
          </div>
          <div class="tg-dt-text">
            <p class="tg-dt-tags"><span v-for="k in detail.tags || []" :key="k" class="tg-tag">{{ t(`tplg.tag.${k}`) }}</span><span v-if="detail.own" class="tg-tag">{{ t('tplg.mine') }}</span></p>
            <h3>{{ detail.name }}</h3>
            <p class="tg-dt-lead">{{ purpose(detail) }}</p>
            <p v-if="attachLine(detail)" class="tg-attach" :class="{ on: fits(detail) }"><Icon :name="fits(detail) ? 'merge' : 'dot'" :size="14" />{{ attachLine(detail) }}</p>
            <template v-if="detail.steps?.length">
              <h4>{{ t('tplg.whatH') }}</h4>
              <ol class="tg-dt-steps"><li v-for="(s, i) in detail.steps" :key="i">{{ s }}</li></ol>
            </template>
            <p v-else-if="detail.about && detail.about !== purpose(detail)" class="tg-dt-note">{{ detail.about }}</p>
            <h4>{{ t('tplg.needH') }}</h4>
            <p class="tg-needs big">
              <span v-for="n in needs(detail)" :key="n.k" class="tg-need"><Icon :name="n.icon" :size="14" />{{ n.name }}</span>
              <span v-if="!needs(detail).length" class="tg-need none">{{ t('tplg.needNone') }}</span>
            </p>
            <p v-if="samples(detail).length" class="tg-dt-note">{{ t('tplg.needSampleH') }}: {{ samples(detail).join(', ') }}</p>
            <dl class="tg-dt-facts">
              <div><dt>{{ t('tplg.modelsH') }}</dt><dd class="tg-models"><span v-for="m in modelsOf(detail, model)" :key="m.id" class="tg-model" :style="{ '--m': m.color }">{{ m.name }}</span></dd></div>
              <div v-if="timeOf(detail)"><dt>{{ t('tplg.timeH') }}</dt><dd :title="timeTitle">{{ timeOf(detail) }}</dd></div>
              <div><dt>{{ t('tplg.sizeH') }}</dt><dd>{{ t('tplg.nodes', detail.size || 0) }}</dd></div>
            </dl>
            <p class="tg-dt-note">{{ detail.writer ? t('tplg.writerNote') + ' ' : '' }}{{ t('tplg.videoNote') }}</p>
            <div class="tg-dt-acts">
              <button type="button" class="tg-go" :disabled="!!opening" @click="go(detail)">
                <Icon :name="mode === 'new' ? 'canvas' : 'plus'" />{{ opening === detail.id ? t('tplg.opening') : mode === 'new' ? t('tplg.open') : t('tplg.insert') }}
              </button>
              <button type="button" class="ghost" :title="detail.own ? t('graph.tp.asJson') : t('graph.tp.jsonEdit')" @click="download(detail.name, detail.about, detail.nodes, detail.edges)"><Icon name="download" />JSON</button>
              <button v-if="detail.own" type="button" class="ghost tg-del" :title="t('graph.tp.dropTitle')" @click="drop(detail)"><Icon name="trash" />{{ t('graph.tp.drop') }}</button>
            </div>
          </div>
        </div>
      </section>

      <!-- the gallery -->
      <template v-else>
        <div class="tg-top">
          <p class="tg-lead">{{ mode === 'new' ? t('tplg.lead') : shelf === 'piece' ? t('tplg.leadPiece') : t('tplg.leadInsert') }}</p>
          <div class="tg-bar">
            <label class="tg-find"><Icon name="search" />
              <input v-model="q" type="search" :placeholder="t('graph.tp.find')" :aria-label="t('graph.tp.findLabel')">
            </label>
            <button type="button" class="ghost tg-json" :disabled="busy" @click="fileEl?.click()"><Icon name="download" />{{ t('graph.tp.fromJson') }}</button>
            <input ref="fileEl" type="file" accept=".json,application/json" multiple hidden @change="onFile">
          </div>
        </div>
        <div v-if="mode === 'insert'" class="tg-shelves" role="group" :aria-label="t('tplg.shelves')">
          <button v-for="s in SHELVES" :key="s" type="button" class="tg-shelf" :class="{ on: shelf === s }" :aria-pressed="shelf === s" @click="toShelf(s)">
            {{ t(`tplg.shelf.${s}`) }}<small>{{ onShelf(s).length }}</small>
          </button>
        </div>
        <div class="tg-pills" role="group" :aria-label="t('tplg.filters')">
          <button v-for="p in pills" :key="p.id" type="button" class="tg-pill" :class="{ on: tag === p.id }" :aria-pressed="tag === p.id" @click="tag = p.id">
            {{ t(`tplg.tag.${p.id}`) }}<small>{{ p.n }}</small>
          </button>
        </div>
        <div v-if="mode === 'insert'" class="tp-sel">
          <span class="muted">{{ selected ? t('graph.tp.selected', selected) : t('graph.tp.nothingSel') }}</span>
          <button type="button" class="gm-link" @click="emit('save')"><Icon name="plus" :size="13" />{{ t('graph.tp.saveAs') }}</button>
          <button type="button" class="gm-link" @click="emit('export')"><Icon name="download" :size="13" />{{ t('graph.tp.asJson') }}</button>
        </div>

        <div class="tg-grid">
          <button v-if="showEmpty" type="button" class="tg-card tg-blank" :disabled="!!opening" @click="go(null)">
            <span class="tg-plus"><Icon name="plus" :size="22" /></span>
            <b>{{ opening === 'empty' ? t('tplg.opening') : t('tplg.empty') }}</b><span class="tg-purpose">{{ t('tplg.emptyText') }}</span>
          </button>
          <button v-for="tp in cards" :key="tp.id" :data-id="tp.id" type="button" class="tg-card" :class="{ fresh: tp.id === fresh }"
            :aria-label="t('tplg.more', { name: tp.name })" @click="show(tp)">
            <span class="tg-pic">
              <TplCover :tp="tp" diagram-only />
              <span v-if="firstTag(tp)" class="tg-badge">{{ firstTag(tp) }}</span>
              <span class="tg-count">{{ t('tplg.nodes', tp.size || 0) }}</span>
            </span>
            <span class="tg-body">
              <b>{{ tp.name }}</b>
              <span class="tg-purpose">{{ purpose(tp) }}</span>
              <span class="tg-needs">
                <span v-for="n in needs(tp)" :key="n.k" class="tg-need"><Icon :name="n.icon" :size="12" />{{ n.name }}</span>
                <span v-if="!needs(tp).length" class="tg-need none">{{ samples(tp).length ? t('tplg.sample') : t('tplg.needNone') }}</span>
              </span>
              <span v-if="attachLine(tp)" class="tg-attach" :class="{ on: fits(tp) }"><Icon :name="fits(tp) ? 'merge' : 'dot'" :size="12" />{{ attachLine(tp) }}</span>
              <span class="tg-foot">
                <span class="tg-models"><span v-for="m in modelsOf(tp, model)" :key="m.id" class="tg-model" :style="{ '--m': m.color }">{{ m.name }}</span></span>
                <span v-if="timeOf(tp)" class="tg-time" :title="timeTitle"><Icon name="clock" :size="13" />{{ timeOf(tp) }}</span>
                <span v-else-if="tp.saved" class="tg-time">{{ when(tp.saved) }}</span>
              </span>
            </span>
          </button>
        </div>
        <p v-if="!cards.length" class="muted">{{ t('graph.tp.none', { q }) }}</p>
      </template>
    </div>
    <template #foot>
      <span class="muted">{{ t('graph.tp.foot') }}</span>
    </template>
  </HelpModal>
</template>
