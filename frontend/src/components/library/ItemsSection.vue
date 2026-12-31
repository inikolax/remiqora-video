<script setup lang="ts">
// «Предметы»: a wall of photos (clothes and props), a search and the groups «Все · Одежда · Предметы» with their numbers,
// the kinds inside a group. The first tile makes a new item. A chosen item (#/library/items/<id>) is one card at the right;
// a picture dropped on the wall makes an item from it and opens the form. The same pattern as ActorsSection.vue.
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import Icon from '../Icon.vue'
import ItemCard from './ItemCard.vue'
import { banner } from '../../lib/store'
import { baseName, isImage } from '../../lib/library'
import { GROUPS, createItem, itemPhoto, loadItems, uploadItemPhoto, type Item, type ItemKind } from '../../lib/items'
import { currentLocale } from '../../i18n'

const props = defineProps<{ items: Item[] | null; unavailable?: boolean; error?: string; iid?: string }>()
const emit = defineEmits<{ reload: [] }>()
const { t } = useI18n()
const router = useRouter()

const q = ref('')
const group = ref<'all' | 'clothes' | 'props'>('all')
const kind = ref('all')
const over = ref(false)
const busy = ref(false)
const kinds = ref<ItemKind[]>([])
onMounted(() => { loadItems().then((r) => { kinds.value = r.kinds }).catch(() => {}) })

const kindName = (k: string) => { const x = kinds.value.find((y) => y.id === k); return x ? (currentLocale() === 'en' ? x.en : x.ru) : k }
const groupOf = (a: Item) => a.group || kinds.value.find((k) => k.id === a.kind)?.group || 'props'
const sorted = computed(() => [...(props.items || [])].sort((a, b) => a.name.localeCompare(b.name)))
const shown = computed(() => {
  const w = q.value.trim().toLowerCase()
  return sorted.value.filter((a) => (group.value === 'all' || groupOf(a) === group.value) && (kind.value === 'all' || a.kind === kind.value)
    && (!w || `${a.name} ${a.desc_ru} ${a.desc_en}`.toLowerCase().includes(w)))
})
const count = (g: string) => (props.items || []).filter((a) => g === 'all' || groupOf(a) === g).length
// the kinds of the chosen group that somebody has
const kindsHere = computed(() => kinds.value.filter((k) => (group.value === 'all' || k.group === group.value) && (props.items || []).some((a) => a.kind === k.id)))
watch(group, () => { kind.value = 'all' })
const chosen = computed(() => (props.items || []).find((a) => a.id === props.iid) || null)
watch(() => [props.items, props.iid] as const, ([l, id]) => {
  if (l && id && !l.some((a) => a.id === id)) { banner(t('items.gone')); router.replace('/library/items') }
}, { immediate: true })
const pick = (a: Item) => router.push(`/library/items/${a.id}`)
const closeCard = () => router.push('/library/items')
function reset() { q.value = ''; group.value = 'all'; kind.value = 'all' }

function deleted() { closeCard(); emit('reload') }
async function dropped(ev: DragEvent) {
  over.value = false
  const f = [...(ev.dataTransfer?.files || [])].find(isImage)
  if (!f || busy.value) return
  busy.value = true
  try {
    const a = await createItem(baseName(f) || t('items.untitled'))
    await uploadItemPhoto(a.id, f)
    router.push(`/library/items/${a.id}/edit`)
  } catch (e) { banner((e as Error).message) } finally { busy.value = false }
}
const isFileDrag = (ev: DragEvent) => [...(ev.dataTransfer?.types || [])].includes('Files')
function dragOver(ev: DragEvent) { if (isFileDrag(ev)) { ev.preventDefault(); over.value = true } }
</script>

<template>
  <section aria-labelledby="lib-items-h" class="aw" :class="{ 'aw-card': !!chosen }">
    <div class="aw-bar">
      <h2 id="lib-items-h">{{ t('items.title') }}</h2>
      <label class="lib-search"><Icon name="search" :size="16" />
        <input v-model="q" type="search" :placeholder="t('items.find')" :aria-label="t('items.findLabel')"></label>
      <div class="aw-kinds" role="group" :aria-label="t('items.groups')">
        <button v-for="g in GROUPS" :key="g" type="button" :aria-pressed="group === g" @click="group = g">{{ t(`items.group.${g}`) }}<span>{{ count(g) }}</span></button>
      </div>
      <div v-if="kindsHere.length > 1" class="aw-kinds" role="group" :aria-label="t('items.kinds')">
        <button type="button" :aria-pressed="kind === 'all'" @click="kind = 'all'">{{ t('items.kindAll') }}</button>
        <button v-for="k in kindsHere" :key="k.id" type="button" :aria-pressed="kind === k.id" @click="kind = k.id">{{ kindName(k.id) }}</button>
      </div>
    </div>

    <p v-if="items === null" class="lib-note">{{ t('common.loading') }}</p>
    <p v-else-if="unavailable" class="lib-empty">{{ t('items.unavailable') }}</p>
    <p v-else-if="error" class="lib-err">{{ t('library.loadFailed', { msg: error }) }}</p>
    <div v-else class="aw-stage">
      <div class="aw-main">
        <div class="aw-wall" :class="{ over }" @dragover="dragOver" @dragleave.self="over = false" @drop.prevent="dropped">
          <div v-if="over" class="lib-over">{{ t('items.dropHere') }}</div>
          <router-link class="aw-face aw-add" to="/library/items/new"><span><i aria-hidden="true">+</i>{{ t('items.new') }}<small>{{ t('items.newSub') }}</small></span></router-link>
          <button v-for="a in shown" :key="a.id" type="button" class="aw-face" :aria-current="a.id === iid ? 'true' : undefined" :aria-label="`${a.name}, ${kindName(a.kind)}${itemPhoto(a) ? '' : ', ' + t('items.lackPhoto')}`" @click="pick(a)">
            <img v-if="itemPhoto(a)" :src="itemPhoto(a)" alt="" loading="lazy">
            <span v-else class="aw-noface" aria-hidden="true"><Icon name="box" :size="34" /></span>
            <span v-if="!itemPhoto(a)" class="aw-lack">{{ t('items.lackPhoto') }}</span>
            <span class="aw-nm">{{ a.name }}<small>{{ kindName(a.kind) }}</small></span>
          </button>
        </div>
        <div v-if="!shown.length" class="lib-empty" style="margin-top: 12px">
          <template v-if="!items.length">{{ t('items.empty') }}</template>
          <template v-else>{{ t('items.nothing') }} <button type="button" class="btn lib-btn-sm" @click="reset">{{ t('library.resetFilters') }}</button></template>
        </div>
        <p class="lib-note" style="margin-top: 12px">{{ t('items.dropHint') }}</p>
      </div>
      <ItemCard v-if="chosen" :key="chosen.id" :item="chosen" :kinds="kinds" @close="closeCard" @deleted="deleted" />
    </div>
  </section>
</template>
