<script setup lang="ts">
// The review's player: one video at a time (the next scene's file is fetched ahead, hidden), its own bar with the
// notes as marks on it. The view drives it by keys; `want` - the user asked for playback, so the next scene plays on.
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { mmss } from '../../lib/format'
import type { Note } from '../../lib/review'

const props = defineProps<{ video: { src: string; poster: string; old: boolean } | null; next: string; tall: boolean; notes: Note[]; empty: string; emptySub?: string; state?: string }>()
const emit = defineEmits<{ ended: [] }>()
const { t } = useI18n()

const vid = ref<HTMLVideoElement | null>(null)
const want = ref(false)
const playing = ref(false)
const time = ref(0)
const length = ref(0)
const rate = ref(1)
const muted = ref(false)
const src = computed(() => props.video?.src || '')

function play() { want.value = true; const v = vid.value; if (v) { v.playbackRate = rate.value; v.play().catch(() => { want.value = false }) } }
function pause() { want.value = false; rate.value = 1; vid.value?.pause() }
const toggle = () => (playing.value ? pause() : play())
// «L»: play; pressed again while playing - twice as fast, and back
function forward() {
  if (playing.value) { rate.value = rate.value === 1 ? 2 : 1; if (vid.value) vid.value.playbackRate = rate.value }
  else play()
}
function seek(to: number) {
  const v = vid.value
  if (!v) return
  v.currentTime = time.value = Math.max(0, Math.min(to, v.duration || to))
}
function step(by: number) { pause(); seek(time.value + by) }
const at = () => vid.value?.currentTime || 0
function ended() { playing.value = false; if (want.value) emit('ended') }
watch(src, async () => {
  time.value = 0
  length.value = 0
  playing.value = false
  await nextTick()
  if (want.value) play()
})

function scrub(e: PointerEvent) {
  const bar = e.currentTarget as HTMLElement
  const go = (ev: PointerEvent) => { const r = bar.getBoundingClientRect(); seek(((ev.clientX - r.left) / r.width) * length.value) }
  e.preventDefault()
  bar.setPointerCapture(e.pointerId)
  go(e)
  const up = () => { bar.removeEventListener('pointermove', go); bar.removeEventListener('pointerup', up) }
  bar.addEventListener('pointermove', go)
  bar.addEventListener('pointerup', up)
}
const pct = (s: number) => `${length.value ? Math.min(100, (s / length.value) * 100) : 0}%`
defineExpose({ play, pause, toggle, forward, seek, step, at, muted, want })
</script>

<template>
  <div class="rv-stage">
    <div class="rv-screen" :class="{ tall }">
      <video v-if="video" ref="vid" :key="src" :src="src" :poster="video.poster || undefined" playsinline preload="auto" :muted="muted" :aria-label="t('review.playerLabel')"
        @click="toggle" @play="playing = true" @pause="playing = false" @ended="ended" @timeupdate="vid && (time = vid.currentTime)" @loadedmetadata="length = vid!.duration" />
      <div v-else class="rv-empty"><Icon name="film" :size="28" /><b>{{ empty }}</b><span v-if="emptySub">{{ emptySub }}</span></div>
      <span v-if="video?.old" class="rv-flag warn"><Icon name="warn" :size="13" />{{ t('review.old') }}</span>
      <span v-if="state" class="rv-flag busy" role="status">{{ state }}</span>
      <span v-if="rate !== 1" class="rv-rate">{{ rate }}×</span>
      <video v-if="next" :key="next" class="rv-ahead" :src="next" preload="auto" muted aria-hidden="true" tabindex="-1" />
    </div>
    <div class="rv-bar">
      <button type="button" class="btn rv-play" :disabled="!video" :aria-label="playing ? t('review.pause') : t('review.play')" @click="toggle"><Icon :name="playing ? 'pause' : 'play'" :size="15" /></button>
      <span class="rv-time">{{ mmss(time) }} / {{ mmss(length) }}</span>
      <div class="rv-line" :class="{ off: !video }" role="group" :aria-label="t('review.timeline')" @pointerdown="video && scrub($event)">
        <i class="rv-fill" :style="{ width: pct(time) }" />
        <button v-for="n in notes" :key="n.id" type="button" class="rv-pin" :style="{ left: pct(n.t) }" :title="t('review.noteMark', { at: mmss(n.t), text: n.text })" :aria-label="t('review.noteMark', { at: mmss(n.t), text: n.text })"
          @pointerdown.stop @click="pause(); seek(n.t)" />
      </div>
      <button type="button" class="btn rv-mute" :class="{ on: muted }" :aria-pressed="muted" :aria-label="t('review.mute')" :title="t('review.mute')" @click="muted = !muted"><Icon name="volume" :size="15" /></button>
    </div>
  </div>
</template>
