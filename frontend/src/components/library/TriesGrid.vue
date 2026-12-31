<script setup lang="ts">
// The actor's tries as cards: a pair (a face and a full-length figure of one look and seed) is one card with both
// pictures side by side, a single try is a card with its one picture. One «Взять» per card, a trash and a zoom on each picture.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import ZoomPic from './ZoomPic.vue'
import { lookName } from '../../lib/looks'
import { tryImg, type Actor, type Try } from '../../lib/library'

const props = defineProps<{ actor: Actor; bust: number; busy: boolean }>()
defineEmits<{ pick: [file: string]; del: [file: string]; open: [file: string] }>()
const { t } = useI18n()

interface Card { key: string; look: string; pics: Try[] }
const cards = computed<Card[]>(() => {
  const out: Card[] = []
  const byPair = new Map<string, Card>()
  for (const x of props.actor.tries || []) {
    if (x.pair && byPair.has(x.pair)) { byPair.get(x.pair)!.pics.push(x); continue }
    const c: Card = { key: x.pair || x.file, look: x.look, pics: [x] }
    if (x.pair) byPair.set(x.pair, c)
    out.push(c)
  }
  for (const c of out) c.pics.sort((a, b) => (a.frame === 'body' ? 1 : 0) - (b.frame === 'body' ? 1 : 0))   // the face first
  return out
})
const frameName = (x: Try) => t(`library.frame.${x.frame === 'body' ? 'body' : 'face'}`)
const alt = (x: Try) => t('library.tryAlt', { look: lookName(x.look), frame: frameName(x) })
</script>

<template>
  <div class="tc-grid">
    <div v-for="c in cards" :key="c.key" class="tc" :class="{ pair: c.pics.length > 1 }">
      <div class="tc-pics">
        <div v-for="x in c.pics" :key="x.file" class="tc-pic" :class="x.frame === 'body' ? 'body' : 'face'">
          <ZoomPic :src="tryImg(actor, x.file, bust)" :alt="alt(x)" @open="$emit('open', x.file)" />
          <button type="button" class="del" :disabled="busy" :aria-label="`${t('library.delTry')}: ${alt(x)}`" :title="t('library.delTry')" @click="$emit('del', x.file)"><Icon name="trash" :size="14" /></button>
        </div>
      </div>
      <div class="tc-foot"><span>{{ lookName(c.look) }}</span>
        <button type="button" class="take" :disabled="busy" @click="$emit('pick', c.pics[0].file)">{{ t('library.takeTry') }}</button></div>
    </div>
  </div>
</template>
