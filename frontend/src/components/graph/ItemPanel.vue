<script setup lang="ts">
// The «Предмет» node's item (app/items.py): pick one from the Library (tiles with the photo, a search box), see its photo,
// name, kind and description, change it, open it in the Library. The node keeps only the id (data.item); the server gives
// the photo, the kind and the English words (graph.Ctx -> items.node_data).
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { GE, touch } from '../../lib/graphDoc'
import { banner } from '../../lib/store'
import { openZoom } from '../../lib/zoom'
import { type Item, type ItemKind, itemPhoto, kindLabel, loadItems } from '../../lib/items'

const props = defineProps<{ data: Record<string, any>; nodeId: string }>()
const { t: tx } = useI18n()
const list = ref<Item[]>([])
const kinds = ref<ItemKind[]>([])
const loaded = ref(false)
const q = ref('')
const picking = ref(false)
const info = computed(() => GE.state?.nodes[props.nodeId]?.item)   // what the server says about the chosen item
const shown = computed(() => {
  const s = q.value.trim().toLowerCase()
  return list.value.filter((a) => !s || [a.name, a.desc_ru, a.desc_en].some((x) => (x || '').toLowerCase().includes(s)))
})

async function refresh() {
  try { const r = await loadItems(); list.value = r.items; kinds.value = r.kinds } catch (e) { banner((e as Error).message) }
  loaded.value = true
}
onMounted(refresh)
watch(() => props.nodeId, () => { picking.value = false; q.value = '' })

// a title nobody typed (empty, or «Предмет»/«Item», maybe numbered) follows the item's name; a title the person typed stays
const DEFAULT_TITLE = /^(предмет|item)(\s*\d+)?$/i
function use(a: Item) {
  props.data.item = a.id
  const cur = String(props.data.title ?? '').trim()
  if (a.name?.trim() && (!cur || DEFAULT_TITLE.test(cur))) props.data.title = a.name.trim()
  picking.value = false; touch(50)
}
const zoom = () => info.value?.image && openZoom(info.value.image, info.value.name, [{ src: info.value.image, label: info.value.name }])
</script>

<template>
  <div class="item-box">
    <div v-if="!data.item || picking" class="item-pick">
      <div class="ni-row">
        <b class="grow">{{ tx('items.node.pick') }}</b>
        <a class="btn" href="#/library/items/new"><Icon name="plus" />{{ tx('items.node.add') }}</a>
      </div>
      <input v-model="q" class="field-in" type="search" :placeholder="tx('items.node.find')" :aria-label="tx('items.node.find')">
      <p v-if="!loaded" class="muted small">{{ tx('items.node.loading') }}</p>
      <p v-else-if="!list.length" class="muted small">{{ tx('items.node.none') }}</p>
      <p v-else-if="!shown.length" class="muted small">{{ tx('items.nothing') }}</p>
      <div class="item-grid">
        <button v-for="a in shown" :key="a.id" type="button" class="item-tile" :class="{ on: a.id === data.item }" @click="use(a)">
          <img v-if="itemPhoto(a)" :src="itemPhoto(a)" alt="">
          <span v-else class="item-nophoto">?</span>
          <b>{{ a.name }}</b>
          <span class="muted">{{ kindLabel(kinds, a.kind) }}</span>
        </button>
      </div>
    </div>

    <template v-if="data.item">
      <p v-if="!info" class="muted small warn">{{ tx('items.node.gone') }}</p>
      <template v-else>
        <img v-if="info.image" class="ni-img zoomable" :src="info.image" alt="" :title="tx('zoom.open')" tabindex="0" role="button" @keydown.enter.space.prevent="($event.currentTarget as HTMLElement).click()" @click="zoom">
        <p v-else class="muted small warn">{{ tx('items.node.noPhoto') }}</p>
        <div class="ni-row"><b class="grow">{{ info.name }}</b><span class="muted small">{{ tx('items.node.kind') }}: {{ info.kind_ru }}</span></div>
        <p v-if="info.desc_ru" class="small">{{ info.desc_ru }}</p>
      </template>
      <div class="ni-row">
        <button type="button" class="btn" @click="picking = !picking"><Icon name="layers" />{{ tx('items.node.other') }}</button>
        <a class="btn" :href="`#/library/items/${data.item}`"><Icon name="image" />{{ tx('items.node.open') }}</a>
      </div>
    </template>
    <div class="muted small">
      <p>{{ tx('items.node.hint') }}</p>
      <ul><li>{{ tx('items.node.hintL1') }}</li><li>{{ tx('items.node.hintL2') }}</li><li>{{ tx('items.node.hintL3') }}</li></ul>
    </div>
  </div>
</template>

<style scoped>
.item-box { display: flex; flex-direction: column; gap: 8px; padding: 10px; border: 1px solid var(--line, #4443); border-radius: 10px; }
.item-pick { display: flex; flex-direction: column; gap: 6px; }
.item-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(88px, 1fr)); gap: 6px; max-height: 260px; overflow: auto; }
.item-tile { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 4px; border: 1px solid var(--line, #4443); border-radius: 8px; background: none; color: inherit; cursor: pointer; font-size: 12px; }
.item-tile.on { border-color: var(--accent); }
.item-tile img, .item-nophoto { width: 100%; aspect-ratio: 1; object-fit: cover; border-radius: 6px; background: #000; display: flex; align-items: center; justify-content: center; }
.item-tile b { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
ul { margin: 2px 0 0; padding-left: 18px; }
</style>
