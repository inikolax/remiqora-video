<script setup lang="ts">
// «Сравнить дубли»: 2-4 shot takes of one scene on one clock, in a grid, or two of them under a wipe; a loop, the
// sound of one; Enter takes it (lib/board.ts pickTake - the same choice as in the scene's panel). The first video is
// the clock: the others are pulled to it when they drift. A dialog of its own: its keys, focus kept inside.
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { pickTake, takesOf } from '../../lib/board'
import { P } from '../../lib/project'
import { isShot, takeKey } from '../../lib/review'
import { mmss } from '../../lib/format'
import type { Scene } from '../../lib/types'
import '../../styles/dailies.css'

const MAX = 4
const DRIFT = 0.08   // s: a video further than this from the clock is set back to it
const props = defineProps<{ s: Scene; open: boolean }>()
const emit = defineEmits<{ close: []; picked: [seed: number] }>()
const { t } = useI18n()

const shot = computed(() => takesOf(props.s).map((x, i) => ({ ...x, n: i + 1 })).filter((x) => isShot(x)))
const file = (p: string) => `/api/projects/${P.proj?.id}/files/${p}`
const shown = ref<number[]>([])     // seeds on screen
const cur = ref(0)                  // the highlighted take (its seed): Enter takes it, its sound plays
const mode = ref<'grid' | 'wipe'>('grid')
const wipe = ref(50)
const loop = ref(true)
const playing = ref(false)
const time = ref(0)
const length = ref(0)
const muted = ref(false)
const tall = computed(() => P.proj?.settings.aspect === '9:16')
const list = computed(() => {
  const on = shot.value.filter((x) => shown.value.includes(x.seed))
  if (mode.value !== 'wipe') return on
  // the wipe holds two: the highlighted one and the one in the video (or the next shown)
  const a = on.find((x) => x.seed === cur.value) || on[0]
  const b = on.find((x) => x.seed === props.s.seed && x !== a) || on.find((x) => x !== a)
  return [b, a].filter(Boolean).sort((x, y) => x!.n - y!.n) as typeof on
})

const vids = new Map<number, HTMLVideoElement>()
const setVid = (seed: number) => (el: unknown) => { if (el) vids.set(seed, el as HTMLVideoElement); else vids.delete(seed) }
const all = () => list.value.map((x) => vids.get(x.seed)).filter(Boolean) as HTMLVideoElement[]
let raf = 0
function tick() {
  const [clock, ...rest] = all()
  if (clock) {
    const ends = all().map((v) => v.duration).filter((d) => d > 0)
    if (ends.length) length.value = Math.min(...ends)
    time.value = clock.currentTime
    // the shortest take's end is the end for all
    if (playing.value && length.value && (clock.currentTime >= length.value - 0.02 || clock.ended)) {
      if (loop.value) { seek(0); all().forEach((v) => v.play().catch(() => {})) }
      else pause()
    } else {
      for (const v of rest) if (Math.abs(v.currentTime - clock.currentTime) > DRIFT && v.readyState > 1) v.currentTime = clock.currentTime
    }
  }
  raf = requestAnimationFrame(tick)
}
function play() {
  if (length.value && time.value >= length.value - 0.05) seek(0)
  playing.value = true
  all().forEach((v) => v.play().catch(() => {}))
}
function pause() { playing.value = false; all().forEach((v) => v.pause()) }
const toggle = () => (playing.value ? pause() : play())
function seek(to: number) {
  time.value = Math.max(0, Math.min(to, length.value || to))
  all().forEach((v) => { v.currentTime = time.value })
}
const step = (by: number) => { pause(); seek(time.value + by) }

function show(seed: number) {
  const on = shown.value.includes(seed)
  if (on && shown.value.length > 2) shown.value = shown.value.filter((x) => x !== seed)
  else if (!on) shown.value = [...shown.value.slice(shown.value.length >= MAX ? 1 : 0), seed]
  if (!shown.value.includes(cur.value)) cur.value = shown.value[shown.value.length - 1]
}
function pick(seed: number) {
  pickTake(props.s, seed)
  emit('picked', seed)
}
function move(by: number) {
  const on = shot.value.filter((x) => shown.value.includes(x.seed))
  const k = on.findIndex((x) => x.seed === cur.value)
  cur.value = on[(k + by + on.length) % on.length]?.seed ?? cur.value
}
// the videos drawn anew (the mode, the takes shown) join the clock where it stands
watch(() => list.value.map((x) => x.seed).join(), async () => {
  await nextTick()
  seek(time.value)
  if (playing.value) play()
})

const panel = ref<HTMLElement | null>(null)
let before: HTMLElement | null = null
function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); emit('close'); return }
  if (e.key === 'Tab' && panel.value) {
    const f = [...panel.value.querySelectorAll<HTMLElement>('button:not([disabled]), input')]
    if (e.shiftKey && (document.activeElement === f[0] || document.activeElement === panel.value)) { e.preventDefault(); f[f.length - 1]?.focus() }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0]?.focus() }
    return
  }
  e.stopPropagation()
  if (e.ctrlKey || e.metaKey || e.altKey) return
  const el = e.target as HTMLElement
  const onControl = !!el.closest?.('button, input')
  if (e.code === 'Space') { if (onControl) return; toggle() }
  else if (e.key === 'Enter') { if (onControl) return; pick(cur.value) }
  else if (el.closest?.('input[type="range"]') && /^Arrow/.test(e.key)) return
  else if (e.key === 'ArrowLeft') move(-1)
  else if (e.key === 'ArrowRight') move(1)
  else if (e.code === 'KeyK') pause()
  else if (e.code === 'KeyL') play()
  else if (e.code === 'KeyJ') step(-1)
  else if (e.code === 'Comma') step(-1 / 24)
  else if (e.code === 'Period') step(1 / 24)
  else if (e.code === 'KeyG') mode.value = 'grid'
  else if (e.code === 'KeyW') mode.value = 'wipe'
  else if (e.code === 'KeyM') muted.value = !muted.value
  else if (/^(Digit|Numpad)[1-9]$/.test(e.code)) { const x = shot.value.find((y) => y.n === +e.code.slice(-1)); if (x) { if (!shown.value.includes(x.seed)) show(x.seed); cur.value = x.seed } }
  else return
  e.preventDefault()
}

function close() {
  document.removeEventListener('keydown', onKey, true)
  document.body.classList.remove('modal-open')
  cancelAnimationFrame(raf)
  vids.clear()
  playing.value = false
  before?.focus?.()
  before = null
}
watch(() => props.open, async (on) => {
  if (!on) { if (before) close(); return }
  before = (document.activeElement as HTMLElement) || document.body
  // the chosen take and the ones after it, up to four
  const seeds = shot.value.map((x) => x.seed)
  const first = seeds.includes(props.s.seed as number) ? (props.s.seed as number) : seeds[0]
  const rest = seeds.filter((x) => x !== first).slice(-(MAX - 1))
  shown.value = seeds.filter((x) => x === first || rest.includes(x))
  cur.value = first
  mode.value = 'grid'
  time.value = 0
  length.value = 0
  document.addEventListener('keydown', onKey, true)
  document.body.classList.add('modal-open')
  await nextTick()
  panel.value?.focus()
  play()
  raf = requestAnimationFrame(tick)
}, { immediate: true })
onUnmounted(() => { if (before) close() })
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="cmp-back" @click.self="emit('close')">
      <div ref="panel" class="cmp" role="dialog" aria-modal="true" :aria-label="t('review.cmp.title', { n: s.index + 1 })" tabindex="-1">
        <header class="cmp-head">
          <h2>{{ t('review.cmp.title', { n: s.index + 1 }) }}</h2>
          <div class="cmp-modes seg" role="group" :aria-label="t('review.cmp.view')">
            <button type="button" :class="{ on: mode === 'grid' }" :aria-pressed="mode === 'grid'" @click="mode = 'grid'">{{ t('review.cmp.grid') }}</button>
            <button type="button" :class="{ on: mode === 'wipe' }" :aria-pressed="mode === 'wipe'" :disabled="shown.length < 2" @click="mode = 'wipe'">{{ t('review.cmp.wipe') }}</button>
          </div>
          <button type="button" class="hm-close cmp-x" :aria-label="t('review.cmp.close')" :title="t('review.cmp.close')" @click="emit('close')"><Icon name="close" :size="15" /></button>
        </header>

        <p v-if="shot.length < 2" class="muted cmp-few">{{ t('review.cmp.few') }}</p>

        <div v-if="shot.length > 2" class="cmp-which"><span class="lbl">{{ t('review.cmp.shown') }} <small>{{ t('review.cmp.shownHint') }}</small></span>
          <button v-for="x in shot" :key="x.seed" type="button" class="cmp-chip" :class="{ on: shown.includes(x.seed) }" :aria-pressed="shown.includes(x.seed)" @click="show(x.seed)">{{ x.n }}</button></div>

        <div v-if="mode === 'grid'" class="cmp-grid" :class="[`n${list.length}`, { tall }]">
          <figure v-for="(x, i) in list" :key="x.seed" class="cmp-cell" :class="{ cur: x.seed === cur, chosen: x.seed === s.seed }">
            <video :ref="setVid(x.seed)" :src="file(`scenes/${takeKey(x)}.mp4`)" :poster="file(`scenes/${takeKey(x)}.png`)" playsinline preload="auto"
              :muted="muted || (list.some((y) => y.seed === cur) ? x.seed !== cur : i > 0)" @click="cur = x.seed" @dblclick="pick(x.seed)" />
            <figcaption>
              <button type="button" class="cmp-name" :aria-pressed="x.seed === cur" :title="t('review.cmp.soundFrom', { n: x.n })" @click="cur = x.seed"><b>{{ t('review.take', { n: x.n }) }}</b>
                <Icon v-if="x.seed === cur && !muted" name="volume" :size="14" /></button>
              <span v-if="x.seed === s.seed" class="cmp-in"><Icon name="check" :size="13" />{{ t('review.cmp.chosen') }}</span>
              <button v-else type="button" class="btn cmp-take" :aria-label="t('review.cmp.pick', { n: x.n })" @click="pick(x.seed)">{{ t('review.cmp.take') }}</button>
            </figcaption>
          </figure>
        </div>

        <div v-else class="cmp-wipe" :class="{ tall }">
          <div class="cmp-stack">
            <video v-for="(x, i) in list" :key="x.seed" :ref="setVid(x.seed)" :src="file(`scenes/${takeKey(x)}.mp4`)" playsinline preload="auto"
              :muted="muted || (list.some((y) => y.seed === cur) ? x.seed !== cur : i > 0)" :style="i ? { clipPath: `inset(0 0 0 ${wipe}%)` } : undefined" />
            <span class="cmp-line" :style="{ left: `${wipe}%` }" aria-hidden="true" />
          </div>
          <input v-model.number="wipe" class="cmp-wipe-at" type="range" min="0" max="100" :aria-label="t('review.cmp.wipeAt')">
          <div class="cmp-sides">
            <div v-for="x in list" :key="x.seed" class="cmp-side" :class="{ cur: x.seed === cur, chosen: x.seed === s.seed }">
              <button type="button" class="cmp-name" :aria-pressed="x.seed === cur" :title="t('review.cmp.soundFrom', { n: x.n })" @click="cur = x.seed"><b>{{ t('review.take', { n: x.n }) }}</b><Icon v-if="x.seed === cur && !muted" name="volume" :size="14" /></button>
              <span v-if="x.seed === s.seed" class="cmp-in"><Icon name="check" :size="13" />{{ t('review.cmp.chosen') }}</span>
              <button v-else type="button" class="btn cmp-take" :aria-label="t('review.cmp.pick', { n: x.n })" @click="pick(x.seed)">{{ t('review.cmp.take') }}</button>
            </div>
          </div>
        </div>

        <div class="cmp-bar">
          <button type="button" class="btn cmp-play" :aria-label="playing ? t('review.pause') : t('review.play')" @click="toggle"><Icon :name="playing ? 'pause' : 'play'" :size="16" /></button>
          <span class="cmp-time">{{ mmss(time) }} / {{ mmss(length) }}</span>
          <input class="cmp-seek" type="range" min="0" :max="length || 1" step="0.01" :value="time" :aria-label="t('review.cmp.time')" @input="pause(); seek(+($event.target as HTMLInputElement).value)">
          <label class="check-row cmp-loop"><input v-model="loop" type="checkbox">{{ t('review.cmp.loop') }}</label>
        </div>
        <p class="cmp-hint">{{ t('review.cmp.hint') }}</p>
      </div>
    </div>
  </Teleport>
</template>
