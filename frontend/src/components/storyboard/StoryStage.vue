<script setup lang="ts">
// The scene's picture, large, on grey: its frame; for a continuation the frame its chain starts from, dimmed and said so;
// or what the scene has instead. With an offer - the frame it has and the other pictures side by side, each with «Взять».
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { file, type Mark, type Offer, type Row } from '../../lib/storyboard'

const props = defineProps<{ row: Row; n: number; offer: Offer | null; at: number; tall: boolean; mark: Mark | null; state: string; busy: boolean; text: string }>()
const emit = defineEmits<{ look: [i: number]; take: [file: string] }>()
const { t } = useI18n()
const tiles = computed(() => [{ file: props.row.file!, face: props.row.face }, ...(props.offer?.items || [])])
// said only when the check scored them all
const likest = computed(() => {
  const f = tiles.value.map((x) => x.face)
  return f.length > 1 && f.every((x) => typeof x === 'number') ? f.indexOf(Math.max(...(f as number[]))) : -1
})
const from = computed(() => (props.row.from ?? 0) + 1)
const warn = computed(() => (props.row.stale ? t('storyboard.stale') : props.row.unlike ? t('storyboard.unlike') : ''))
const flag = computed(() => (props.row.state === 'cont' ? t('storyboard.contFlag', { n: from.value }) : props.row.state === 'portrait' ? t('storyboard.portrait') : props.row.state === 'own' ? t('storyboard.ownFlag') : ''))
const empty = computed(() => (props.row.state === 'cont' ? [t('storyboard.contEmpty', { n: from.value }), t('storyboard.contSub')]
  : props.row.state === 'text' ? [t('storyboard.textTitle'), t('storyboard.textSub')] : [t('storyboard.noneTitle'), t('storyboard.noneSub')]))
</script>

<template>
  <div class="rv-stage sb-stage">
    <div v-if="offer" class="sb-tiles" :class="[tall ? 'tall' : 'wide', `n${tiles.length}`]" role="group" :aria-label="t('storyboard.offerTitle')">
      <figure v-for="(x, i) in tiles" :key="x.file" class="sb-tile" :class="{ cur: i === at, now: i === 0 }">
        <button type="button" class="sb-tile-pic" :aria-pressed="i === at" :aria-label="i ? t('storyboard.offerN', { n: i }) : t('storyboard.offerNow')" @click="emit('look', i)"><img :src="file(x.file)" alt=""></button>
        <figcaption>
          <span>{{ i ? t('storyboard.offerN', { n: i }) : t('storyboard.offerNow') }}<small v-if="i === likest"> · {{ t('storyboard.offerLike') }}</small></span>
          <button v-if="i" type="button" class="btn" :disabled="busy" @click="emit('take', x.file)">{{ t('storyboard.offerTake') }}</button>
          <small v-else class="sb-in"><Icon name="check" :size="12" />{{ t('storyboard.offerTaken') }}</small>
        </figcaption>
      </figure>
    </div>
    <div v-else class="rv-screen" :class="{ tall, cont: row.state === 'cont', gone: mark === 'drop' }">
      <img v-if="row.file" :key="row.file" :src="file(row.file)" :alt="t('storyboard.alt', { n })">
      <div v-else class="rv-empty"><Icon :name="row.state === 'cont' ? 'link' : row.state === 'text' ? 'text' : 'image'" :size="28" /><b>{{ empty[0] }}</b><span>{{ empty[1] }}</span></div>
      <p v-if="row.state === 'cont' && row.file && text" class="sb-over">{{ text }}</p>
      <span v-if="warn" class="rv-flag warn"><Icon name="warn" :size="13" />{{ warn }}</span>
      <span v-else-if="row.file && flag" class="rv-flag"><Icon :name="row.state === 'cont' ? 'link' : 'image'" :size="13" />{{ flag }}</span>
      <span v-if="state" class="rv-flag busy" role="status"><i class="spin" />{{ state }}</span>
      <span v-else-if="mark === 'drop'" class="rv-flag sb-low"><Icon name="close" :size="13" />{{ t('storyboard.dropped') }}</span>
    </div>
  </div>
</template>
