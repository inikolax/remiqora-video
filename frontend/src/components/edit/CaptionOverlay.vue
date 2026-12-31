<script setup lang="ts">
// The captions over the player: the picture libass makes of the line under the playhead, laid where the burn lays it
// (the SVG fits the frame into the stage as the <video> does). The next lines are fetched ahead.
import { computed, ref, watch } from 'vue'
import { ED } from '../../lib/edit'
import { SPRITES, cueAt, lookOf, need, spriteKey, tokens, wordAt, type Look, type Sprite } from '../../lib/captions'

const cue = computed(() => (ED.captions.on ? cueAt(ED.t) : null))
const look = computed(() => (cue.value ? lookOf(cue.value.text, wordAt(cue.value, ED.t)) : null))
const key = computed(() => (look.value ? spriteKey(look.value) : ''))
// every state of the line on screen and of the two after it
const ahead = computed(() => {
  if (!ED.captions.on) return []
  const items = ED.captions.items
  let k = items.findIndex((c) => c.end > ED.t)
  if (k < 0) return []
  const out: Look[] = []
  for (const c of items.slice(k, k + 3)) {
    const n = ED.captions.karaoke && c.t ? tokens(c.text).length : 0
    for (let i = -1; i < n; i++) out.push(lookOf(c.text, i))
  }
  return out
})
watch(() => ahead.value.map(spriteKey).join('\n'), () => need([...(look.value ? [look.value] : []), ...ahead.value].reverse()), { immediate: true })

const shown = ref<Sprite | null>(null)
let shownCue = ''
watch([key, () => SPRITES.get(key.value)], ([k, s]) => {
  const id = cue.value?.id || ''
  if (!k) shown.value = null
  else if (s !== undefined) shown.value = s
  else if (id !== shownCue) shown.value = null   // the same line's last picture stays while its next one is drawn
  shownCue = id
}, { immediate: true })
</script>

<template>
  <svg v-if="shown && ED.view" class="ep-cap" :viewBox="`0 0 ${ED.view.width} ${ED.view.height}`" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
    <image :x="shown.x" :y="shown.y" :width="shown.w" :height="shown.h" :href="shown.url" />
  </svg>
  <p v-if="cue" class="sr-only">{{ cue.text }}</p>
</template>
