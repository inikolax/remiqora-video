<script setup lang="ts">
// The Library's items as a list to pick from (the «Предмет» button's list and the «@» popover's second group): the
// photo, the name, the kind, under the group headers «Одежда» / «Предметы»; an item without a photo is dimmed and cannot
// be picked. States as ActorRows': loading, error, none in the Library (a link «Новый предмет»), nothing found. The
// caller owns the search and the keys; `active` is the id of the row the keys stand on.
import { computed, nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import type { Item } from '../../lib/items'
import { injectHome } from '../../lib/useHome'

const props = defineProps<{ items: Item[]; active?: string; idp?: string; note?: boolean; head?: boolean }>()
const emit = defineEmits<{ pick: [a: Item]; hover: [id: string] }>()
const h = injectHome()
const { t } = useI18n()
const router = useRouter()
const id = (a: Item) => `${props.idp || 'hv-item'}-${a.id}`
const groups = computed(() => (['clothes', 'props'] as const).map((g) => ({ g, rows: props.items.filter((a) => (a.group || 'props') === g) })).filter((x) => x.rows.length))
const create = () => router.push('/library/items/new')
// the active row stays in sight when the keys move it
watch(() => props.active, (x) => { if (x) nextTick(() => document.getElementById(`${props.idp || 'hv-item'}-${x}`)?.scrollIntoView({ block: 'nearest' })) })
</script>

<template>
  <div v-if="head" class="hv-gp">{{ t('homemodes.itemTitle') }}</div>
  <p v-if="h.itemsState === 'loading'" class="hv-mu"><i class="spin" /> {{ t('home.loading') }}</p>
  <p v-else-if="h.itemsState === 'error'" class="hv-mu">{{ t('homemodes.itemErr') }}</p>
  <template v-else-if="!h.itemsAll.length">
    <p v-if="note" class="hv-mu">{{ t('homemodes.itemEmpty') }}</p>
    <button type="button" class="hv-o" @click="create"><Icon name="plus" :size="16" /><span class="hv-ell">{{ t('homemodes.itemCreate') }}</span></button>
  </template>
  <p v-else-if="!items.length" class="hv-mu">{{ t('homemodes.itemNone') }}</p>
  <div v-else :id="`${idp || 'hv-item'}-list`" class="hv-libl" role="listbox" :aria-label="t('homemodes.itemTitle')">
    <template v-for="x in groups" :key="x.g">
      <div class="hv-gp" role="presentation">{{ t(`items.group.${x.g}`) }}</div>
      <button v-for="a in x.rows" :id="id(a)" :key="a.id" type="button" class="hv-o hv-ac" role="option" tabindex="-1"
        :class="{ act: a.id === active, dim: !h.itemOk(a) }" :aria-selected="a.id === active" :aria-checked="h.itemIds.includes(a.id)" :aria-disabled="!h.itemOk(a) || undefined"
        @mousedown.prevent @click="emit('pick', a)" @mousemove="h.itemOk(a) && emit('hover', a.id)">
        <img v-if="h.itemPic(a)" class="hv-face hv-thumb" :src="h.itemPic(a)" alt="" loading="lazy"><span v-else class="hv-face hv-thumb"><Icon name="box" :size="16" /></span>
        <span class="hv-ell">{{ a.name || t('items.untitled') }}</span><small>{{ h.itemOk(a) ? h.itemKind(a.kind) : t('homemodes.itemNoPhoto') }}</small></button>
    </template>
  </div>
</template>
