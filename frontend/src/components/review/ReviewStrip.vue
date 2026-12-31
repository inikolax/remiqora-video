<script setup lang="ts">
// The strip of scenes under the player: each with its last frame, number, takes and mark; the one on screen in view.
import { nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { shotPng, takesOf } from '../../lib/board'
import { isShot, notesOf, stateOf } from '../../lib/review'
import type { Scene } from '../../lib/types'

const props = defineProps<{ scenes: Scene[]; cur: number; busy: Record<string, string>; tall: boolean }>()
const emit = defineEmits<{ pick: [i: number] }>()
const { t } = useI18n()
const box = ref<HTMLElement | null>(null)
watch(() => props.cur, async () => {
  await nextTick()
  const el = box.value?.children[props.cur] as HTMLElement | undefined
  if (!el || !box.value) return
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches
  box.value.scrollTo({ left: el.offsetLeft - box.value.clientWidth / 2 + el.clientWidth / 2, behavior: still ? 'auto' : 'smooth' })
}, { immediate: true })
const count = (s: Scene) => takesOf(s).filter((x) => isShot(x)).length
const word = (s: Scene) => t(`review.st.${stateOf(s) || 'none'}`)
</script>

<template>
  <div ref="box" class="rv-strip" role="group" :aria-label="t('review.stripLabel')">
    <button v-for="(s, i) in scenes" :key="s.id || i" type="button" class="rv-thumb" :class="[`is-${stateOf(s) || 'none'}`, { cur: i === cur, tall, run: busy[s.id || ''] === 'running' }]"
      :aria-current="i === cur" :aria-label="t('review.stripItem', { n: i + 1, state: word(s) })" :title="t('review.stripItem', { n: i + 1, state: word(s) })" @click="emit('pick', i)">
      <img v-if="shotPng(i)" :src="shotPng(i)!" alt="" loading="lazy"><span v-else class="rv-noimg"><Icon name="film" :size="18" /></span>
      <b>{{ i + 1 }}</b>
      <span v-if="count(s) > 1" class="rv-takes-n">×{{ count(s) }}</span>
      <span v-if="notesOf(s).length" class="rv-has-note"><Icon name="note" :size="11" /></span>
      <span class="rv-badge" aria-hidden="true"><Icon v-if="stateOf(s) === 'keep'" name="check" :size="12" /><Icon v-else-if="stateOf(s) === 'redo'" name="retake" :size="12" />
        <Icon v-else-if="stateOf(s) === 'drop'" name="close" :size="12" /></span>
    </button>
  </div>
</template>
