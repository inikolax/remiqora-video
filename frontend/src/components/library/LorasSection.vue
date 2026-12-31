<script setup lang="ts">
// «LoRA» in the Library: a LoRA is a thing with a purpose - a card with its type,
// model, trigger, strength and what it is attached to. The bar is the other shelves' (Актёры, Предметы): the title, a
// search, quiet type pills with their numbers, the model. Sorted LoRA come first as cards; the files found in a folder
// without a record («не разобрана») are one folded group «Не разобраны (N)» of compact rows with «Указать тип и
// триггер» - dozens of identical cards hid the sorted ones. The studio has no upload of LoRA files: «Открыть папку» of a
// model, put the file there, «Перечитать».
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import Icon from '../Icon.vue'
import LoraDialog from './LoraDialog.vue'
import { C, TYPES, fmt, loadCatalog, openFolder, rescan, type Entry, type LoraType } from '../../lib/loraCatalog'
import { loadLooks } from '../../lib/looks'
import { banner } from '../../lib/store'
import type { Actor } from '../../lib/library'

const props = defineProps<{ actors: Actor[] | null }>()
const { t } = useI18n()
const type = ref<'all' | LoraType>('all')
const model = ref('all')
const route = useRoute()
// ?q= - the header's search opened a LoRA here
const q = ref(String(route.query.q || ''))
watch(() => route.query.q, (v) => { if (v != null) q.value = String(v) })
const groupOpen = ref<boolean | null>(null)   // null: folded, unless a search finds only unsorted files
const open = ref<Entry | null>(null)
const folderMenu = ref(false)
const busy = ref(false)
const over = ref(false)
onMounted(() => { loadCatalog(true); loadLooks() })

const models = computed(() => C.families.filter((f) => C.list.some((e) => e.model === f.id)))
// the search and the model narrow both the cards and the folded group; the type pills only the sorted ones
const hits = (e: Entry) => {
  const w = q.value.trim().toLowerCase()
  return (model.value === 'all' || e.model === model.value)
    && (!w || `${e.name} ${e.file} ${e.trigger} ${e.trigger_file} ${e.model_name}`.toLowerCase().includes(w))
}
const ORDER = TYPES as string[]
const parsed = computed(() => C.list.filter((e) => e.parsed && hits(e))
  .sort((a, b) => ORDER.indexOf(a.type || 'other') - ORDER.indexOf(b.type || 'other') || a.name.localeCompare(b.name)))
const shown = computed(() => parsed.value.filter((e) => type.value === 'all' || e.type === type.value))
const unparsed = computed(() => (type.value === 'all' ? C.list.filter((e) => !e.parsed && hits(e))
  .sort((a, b) => a.model_name.localeCompare(b.model_name) || a.file.localeCompare(b.file)) : []))
const count = (k: 'all' | LoraType) => parsed.value.filter((e) => k === 'all' || e.type === k).length
const types = computed(() => TYPES.filter((k) => count(k) > 0 || type.value === k))
// a search that finds only unsorted files opens the group by itself
const groupShown = computed(() => groupOpen.value ?? (!!q.value.trim() && !shown.value.length))

// a swatch: the file's preview when it has one, else two colours from its name
function swatch(e: Entry) {
  if (e.preview) return { backgroundImage: `url(${e.preview})`, backgroundSize: 'cover', backgroundPosition: 'center' }
  let h = 0
  for (const ch of e.key) h = (h * 31 + ch.charCodeAt(0)) % 360
  return { background: `linear-gradient(135deg, hsl(${h} 45% 42%), hsl(${(h + 70) % 360} 40% 22%))` }
}
function attachedLine(e: Entry) {
  const a = e.attached[0]
  if (a) return { hi: true, text: a.kind === 'look' ? t('lora.lib.toLook', { x: a.name }) : t('lora.lib.toActor', { x: a.name }) }
  if (e.type === 'style') return { hi: false, text: t('lora.lib.canLook') }
  if (e.type === 'character') return { hi: false, text: t('lora.lib.canActor') }
  return { hi: false, text: t('lora.lib.free') }
}
async function reread() {
  busy.value = true
  try { await rescan() } catch (err) { banner((err as Error).message) } finally { busy.value = false }
}
async function openOf(m: string) {
  folderMenu.value = false
  try { await openFolder(m) } catch (err) { banner((err as Error).message) }
}
function folderClick() {
  if (model.value !== 'all') openOf(model.value)
  else folderMenu.value = !folderMenu.value
}
function dropped(ev: DragEvent) {
  over.value = false
  if ([...(ev.dataTransfer?.files || [])].length) banner(t('lora.lib.dropped'), 'info')
}
const isFileDrag = (ev: DragEvent) => [...(ev.dataTransfer?.types || [])].includes('Files')
function saved() { open.value = null; loadCatalog(true); loadLooks(true) }
</script>

<template>
  <section class="lx-sec" aria-labelledby="lib-loras-h" @dragover="(ev) => { if (isFileDrag(ev)) { ev.preventDefault(); over = true } }" @dragleave="over = false" @drop.prevent="dropped">
    <div class="aw-bar lx-bar">
      <h2 id="lib-loras-h">{{ t('lora.lib.title') }}</h2>
      <label class="lib-search"><Icon name="search" :size="16" />
        <input v-model="q" type="search" :placeholder="t('lora.lib.find')" :aria-label="t('lora.lib.findLabel')"></label>
      <div v-if="count('all')" class="aw-kinds" role="group" :aria-label="t('lora.dlg.type')">
        <button type="button" :aria-pressed="type === 'all'" @click="type = 'all'">{{ t('lora.lib.all') }}<span>{{ count('all') }}</span></button>
        <button v-for="x in types" :key="x" type="button" :aria-pressed="type === x" @click="type = x">{{ t(`lora.typeCap.${x}`) }}<span>{{ count(x) }}</span></button>
      </div>
      <label class="lx-chip"><small>{{ t('lora.lib.model') }}</small>
        <select v-model="model" :aria-label="t('lora.lib.model')"><option value="all">{{ t('lora.lib.allModels') }}</option>
          <option v-for="f in models" :key="f.id" :value="f.id">{{ f.name }}</option></select></label>
      <span class="lx-sp" />
      <span class="lx-bar-acts">
        <button type="button" class="btn lx-sm" :disabled="busy" @click="reread"><Icon name="retake" :size="14" />{{ t('lora.lib.rescan') }}</button>
        <span class="lx-menu-w">
          <button type="button" class="btn lx-sm" :aria-expanded="folderMenu" :title="t('lora.lib.addTitle')" @click="folderClick"><Icon name="folder" :size="14" />{{ t('lora.lib.open') }}</button>
          <div v-if="folderMenu" class="lx-menu" role="menu" :aria-label="t('lora.lib.which')">
            <button v-for="f in C.families" :key="f.id" type="button" role="menuitem" @click="openOf(f.id)">{{ f.name }}</button></div>
        </span>
      </span>
    </div>
    <p v-if="!C.loaded && !C.error" class="lib-note">{{ t('lora.lib.loading') }}</p>
    <p v-else-if="C.error" class="lib-note warn">{{ C.error }}</p>
    <p v-else-if="!C.list.length" class="lib-note">{{ t('lora.lib.empty') }}</p>
    <p v-else-if="!shown.length && !unparsed.length" class="lib-note">{{ t('lora.lib.nothing') }}</p>
    <div v-if="shown.length" class="lx-grid">
      <div v-for="e in shown" :key="e.key" class="lx-card">
        <i class="lx-sw" :style="swatch(e)" aria-hidden="true" />
        <div class="lx-body">
          <div class="lx-title"><b :title="e.file">{{ e.name }}</b>
            <span class="lx-kind">{{ t(`lora.type.${e.type || 'other'}`) + (e.kind === 'picture' ? ' · ' + t('lora.lib.pics') : '') }}</span></div>
          <p>{{ e.model_name }}<template v-if="e.trigger"> · {{ t('lora.trig', { x: '' }) }}<code>{{ e.trigger }}</code></template> · {{ t('lora.strength', { x: fmt(e.strength) }) }}</p>
          <p v-if="e.kind === 'picture'" class="lx-mut">{{ t('lora.lib.picsFor') }}</p>
          <p class="lx-to" :class="{ hi: attachedLine(e).hi }">{{ attachedLine(e).text }}</p>
          <p v-if="e.verdict === 'warn' && e.note" class="lx-mut warn"><Icon name="warn" :size="12" /> {{ e.note }}</p>
          <div class="lx-acts"><button type="button" class="btn lx-sm" @click="open = e">{{ t('lora.lib.edit') }}</button></div>
        </div>
      </div>
    </div>

    <section v-if="unparsed.length" class="lx-group" :class="{ open: groupShown }" aria-labelledby="lx-group-h">
      <button type="button" class="lx-group-h" :aria-expanded="groupShown" aria-controls="lx-group-list" @click="groupOpen = !groupShown">
        <span class="lx-group-t"><b id="lx-group-h">{{ t('lora.lib.group') }}</b><span class="lx-group-n">{{ unparsed.length }}</span></span>
        <small>{{ t('lora.lib.groupSub') }}</small>
        <span class="lx-group-tg">{{ groupShown ? t('lora.lib.groupHide') : t('lora.lib.groupShow') }}<Icon name="down" :size="16" /></span>
      </button>
      <div v-if="groupShown" id="lx-group-list" class="lx-un-list">
        <div v-for="e in unparsed" :key="e.key" class="lx-row lx-un">
          <div class="lx-row-t"><b :title="e.folder">{{ e.file }}</b>
            <small>{{ e.model_name }} · <template v-if="e.trigger_file">{{ t('lora.lib.trigFile', { x: '' }) }}<code>{{ e.trigger_file }}</code></template><template v-else>{{ t('lora.lib.noTrigFile') }}</template></small>
            <small v-if="e.verdict === 'warn' && e.note" class="warn"><Icon name="warn" :size="12" /> {{ e.note }}</small></div>
          <button type="button" class="btn lx-sm" @click="open = e">{{ t('lora.lib.parse') }}</button>
        </div>
      </div>
    </section>
    <div class="lx-drop" :class="{ over }">{{ t('lora.lib.drop') }}</div>
    <LoraDialog v-if="open" :entry="open" :actors="props.actors || []" @close="open = null" @saved="saved" />
  </section>
</template>
