<script setup lang="ts">
// The Library's actors as a list to pick from (the «@» popover, the «Актёр» button's list and the «+» menu share it):
// a round face, the name, the kind; an actor without a picture is dimmed and cannot be picked. States as the song list's:
// loading, error, none in the Library (one row «Создать актёра»), nothing found. The caller owns the search and the keys.
import { nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import type { Actor } from '../../lib/library'
import { injectHome } from '../../lib/useHome'

const props = defineProps<{ items: Actor[]; active?: number; idp?: string; note?: boolean }>()
const emit = defineEmits<{ pick: [a: Actor]; hover: [i: number] }>()
const h = injectHome()
const { t } = useI18n()
const router = useRouter()
const id = (i: number) => `${props.idp || 'hv-act'}-${i}`
const kind = (a: Actor) => (['person', 'animal', 'robot', 'creature'].includes(a.kind) ? t(`homemodes.actKind.${a.kind}`) : '')
const create = () => router.push('/library/actors/new')
// the active row stays in sight when the keys move it
watch(() => props.active, (i) => { if (i != null && i >= 0) nextTick(() => document.getElementById(id(i))?.scrollIntoView({ block: 'nearest' })) })
</script>

<template>
  <p v-if="h.actorsState === 'loading'" class="hv-mu"><i class="spin" /> {{ t('home.loading') }}</p>
  <p v-else-if="h.actorsState === 'error'" class="hv-mu">{{ t('homemodes.actErr') }}</p>
  <template v-else-if="!h.actors.length">
    <p v-if="note" class="hv-mu">{{ t('homemodes.actEmpty') }}</p>
    <button type="button" class="hv-o" @click="create"><Icon name="plus" :size="16" /><span class="hv-ell">{{ t('homemodes.actCreate') }}</span></button>
  </template>
  <p v-else-if="!items.length" class="hv-mu">{{ t('homemodes.actNone') }}</p>
  <div v-else :id="`${idp || 'hv-act'}-list`" class="hv-libl" role="listbox" :aria-label="t('homemodes.actTitle')">
    <button v-for="(a, i) in items" :id="id(i)" :key="a.id" type="button" class="hv-o hv-ac" role="option" tabindex="-1"
      :class="{ act: i === active, dim: !h.actorOk(a) }" :aria-selected="i === active" :aria-checked="h.castIds.includes(a.id)" :aria-disabled="!h.actorOk(a) || undefined"
      @mousedown.prevent @click="emit('pick', a)" @mousemove="h.actorOk(a) && emit('hover', i)">
      <img v-if="h.actorFace(a)" class="hv-face" :src="h.actorFace(a)" alt="" loading="lazy"><span v-else class="hv-face"><Icon name="user" :size="16" /></span>
      <span class="hv-ell">{{ a.name }}</span><small>{{ h.actorOk(a) ? kind(a) : t('homemodes.actNoPhoto') }}</small></button>
  </div>
</template>
