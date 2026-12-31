<script setup lang="ts">
// «Идеи для ролика»: the kinds of video as a filter row with their counts and «Удиви
// меня» (a random idea within the chosen kind); the stage - the chosen idea over its own poster blurred and darkened:
// its kind, its name, its words, what it needs, its format, length and look, «Снять такой же», and its picture in its own
// proportions (the video playing muted, or with controls and still under reduced motion; the poster when there is no
// video; a gradient with the kind's mark when there is neither); under it the wall of all the ideas - a contact
// sheet of justified rows, every row as wide as the wall (lay()), a tile plays its video under the pointer or the
// focus, the other kinds dim when a kind is chosen. «Снять такой же» starts nothing: useHome takeIdea fills the
// composer and the page goes back up to it. The ideas come from GET /api/ideas (lib/ideas.ts).
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { IDEAS, IDEA_KINDS, KIND_ICON, type Idea, type IdeaKind, ideaName, ideaRatio, ideaText } from '../../lib/ideas'
import { loadLooks, lookName } from '../../lib/looks'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
const list = computed(() => IDEAS.list)

// ---- the kind chosen and the idea on the stage
const kind = ref<IdeaKind | ''>('')
const curId = ref('')
const cur = computed<Idea | null>(() => list.value.find((x) => x.id === curId.value) || list.value[0] || null)
const count = (k: IdeaKind | '') => list.value.filter((x) => !k || x.kind === k).length
const kinds = computed(() => IDEA_KINDS.filter((k) => count(k) > 0))
function pickKind(k: IdeaKind | '', e?: Event) {
  kind.value = k
  // on a phone the row scrolls: bring the chosen kind into view
  ;(e?.currentTarget as HTMLElement | undefined)?.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: calm ? 'auto' : 'smooth' })
  if (k && cur.value?.kind !== k) curId.value = list.value.find((x) => x.kind === k)?.id || ''
}
function pick(x: Idea) {
  curId.value = x.id
  if (kind.value && x.kind !== kind.value) kind.value = ''
}
function surprise() {
  const pool = list.value.filter((x) => x.id !== cur.value?.id && (!kind.value || x.kind === kind.value))
  if (pool.length) curId.value = pool[Math.floor(Math.random() * pool.length)].id
}

// ---- the filter row: on a phone it scrolls sideways; its edges fade where there is more to scroll to (edges())
const kfEl = ref<HTMLElement | null>(null)
const more = ref({ l: false, r: false })
function edges() {
  const el = kfEl.value
  if (!el) return
  more.value = { l: el.scrollLeft > 2, r: el.scrollLeft + el.clientWidth < el.scrollWidth - 2 }
}

// ---- the stage's words
const secs = (s: number) => (s >= 120 ? `${Math.round(s / 60)} ${t('common.min')}` : `${s} ${t('common.s')}`)
const frameIcon = (a: string | null) => (a === '9:16' ? 'tall' : a === '1:1' ? 'square' : 'wide')
const meta = computed(() => {
  const x = cur.value
  if (!x) return []
  const out: { icon: string; text: string }[] = []
  if (x.needs) out.push({ icon: x.needs === 'song' ? 'song' : 'photo', text: t(`home3.need.${x.needs === 'song' && x.kind === 'beat' ? 'track' : x.needs}`) })
  if (x.aspect && x.kind !== 'photo') out.push({ icon: frameIcon(x.aspect), text: x.aspect })
  if (x.seconds > 0) out.push({ icon: 'time', text: secs(x.seconds) })
  if (x.look) out.push({ icon: 'look', text: lookName(x.look) })
  return out
})
const shot = computed(() => ({ '--r': cur.value ? ideaRatio(cur.value) : 16 / 9 }))

function take() {
  if (!cur.value) return
  h.takeIdea(cur.value)
  window.scrollTo({ top: 0, behavior: calm ? 'auto' : 'smooth' })
  h.ideaEl?.focus({ preventScroll: true })
}

// ---- a tile plays its video while the pointer or the focus is on it
const playing = ref('')
function play(x: Idea, e: Event) {
  if (calm || !x.video) return
  const v = (e.currentTarget as HTMLElement).querySelector('video')
  if (!v) return
  playing.value = x.id
  v.play().catch(() => {})
}
function stop(e: Event) {
  const v = (e.currentTarget as HTMLElement).querySelector('video')
  playing.value = ''
  if (v) { v.pause(); v.currentTime = 0 }
}

// ---- the wall as a justified sheet: rows of one height each, every row as wide as the wall; the row height is the
// one (near the wanted one) that leaves the last row full too
const wallEl = ref<HTMLElement | null>(null)
const sizes = ref<{ w: number; h: number }[]>([])
function lay() {
  const el = wallEl.value
  const R = list.value.map(ideaRatio)
  if (!el || !R.length) { sizes.value = []; return }
  const narrow = matchMedia('(max-width: 560px)').matches
  const W0 = el.clientWidth - 0.5, gap = narrow ? 6 : 8, want = narrow ? 78 : 108
  if (W0 <= 0) return
  const rows = (H: number) => {
    const out: number[][] = []
    let row: number[] = [], sum = 0
    R.forEach((r, i) => { row.push(i); sum += r; if (sum * H + gap * (row.length - 1) >= W0) { out.push(row); row = []; sum = 0 } })
    if (row.length) out.push(row)
    return out
  }
  const fill = (rs: number[][], H: number) => { const l = rs[rs.length - 1]; return (l.reduce((a, i) => a + R[i], 0) * H + gap * (l.length - 1)) / W0 }
  let best = want, bf = 0
  for (let H = want; H >= want * 0.72; H -= 1) {
    const f = Math.min(1, fill(rows(H), H))
    if (f > bf) { bf = f; best = H }
    if (f >= 0.97) break
  }
  const out: { w: number; h: number }[] = []
  rows(best).forEach((row, i, rs) => {
    let hh = (W0 - gap * (row.length - 1)) / row.reduce((a, j) => a + R[j], 0)
    if (i === rs.length - 1 && hh > best * 1.2) hh = best
    row.forEach((j) => { out[j] = { w: Math.floor(R[j] * hh * 100) / 100, h: Math.round(hh) } })
  })
  sizes.value = out
}
const tileStyle = (i: number, x: Idea) => (sizes.value[i] ? { width: `${sizes.value[i].w}px`, height: `${sizes.value[i].h}px`, flex: 'none' } : { '--r': ideaRatio(x) })
let ro: ResizeObserver | null = null
onMounted(() => {
  loadLooks().catch(() => {})
  if (wallEl.value && 'ResizeObserver' in window) { ro = new ResizeObserver(() => { lay(); edges() }); ro.observe(wallEl.value) }
  nextTick(() => { lay(); edges() })
})
onBeforeUnmount(() => ro?.disconnect())
watch(() => list.value.length, () => nextTick(lay))
</script>

<template>
  <div class="h3-ideas">
    <div ref="kfEl" class="h3-kf" :class="{ 'more-l': more.l, 'more-r': more.r }" @scroll.passive="edges">
      <div class="h3-kfs" role="group" :aria-label="t('home3.kindsAria')">
        <button type="button" :aria-pressed="!kind" @click="pickKind('', $event)">{{ t('home3.all') }}<i>{{ count('') }}</i></button>
        <button v-for="k in kinds" :key="k" type="button" :aria-pressed="kind === k" @click="pickKind(k, $event)"><Icon :name="KIND_ICON[k]" :size="16" />{{ t(`home3.kinds.${k}`) }}<i>{{ count(k) }}</i></button>
      </div>
      <button type="button" class="h3-sur" @click="surprise"><Icon name="shuffle" :size="16" />{{ t('home3.surprise') }}</button>
    </div>

    <div v-if="cur" class="h3-stage">
      <div class="h3-bg" :style="cur.poster ? { backgroundImage: `url(${JSON.stringify(cur.poster)})` } : undefined" aria-hidden="true" />
      <div class="h3-in">
        <div class="h3-stx" aria-live="polite">
          <span class="h3-sk"><Icon :name="KIND_ICON[cur.kind]" :size="20" />{{ t(`home3.kind.${cur.kind}`) }}</span>
          <h3>{{ ideaName(cur) }}</h3>
          <p class="h3-q">{{ ideaText(cur) }}</p>
          <div v-if="meta.length" class="h3-meta"><span v-for="m in meta" :key="m.icon"><Icon :name="m.icon" :size="16" />{{ m.text }}</span></div>
          <button type="button" class="h3-use" :title="t('home3.useTitle')" @click="take"><Icon name="step-shoot" :size="20" />{{ t('home3.use') }}</button>
        </div>
        <video v-if="cur.video" :key="`v${cur.id}`" class="h3-shot" :style="shot" :src="cur.video" :poster="cur.poster || undefined" muted loop playsinline
          :autoplay="!calm" :controls="calm" preload="metadata" :aria-label="t('home3.media', { name: ideaName(cur) })" />
        <img v-else-if="cur.poster" :key="`p${cur.id}`" class="h3-shot" :style="shot" :src="cur.poster" :alt="t('home3.media', { name: ideaName(cur) })">
        <div v-else class="h3-shot h3-none" :data-k="cur.kind" :style="shot" aria-hidden="true"><Icon :name="KIND_ICON[cur.kind]" :size="28" /></div>
      </div>
    </div>

    <div ref="wallEl" class="h3-wall" role="group" :aria-label="t('home3.wallAria')">
      <button v-for="(x, i) in list" :key="x.id" type="button" class="h3-tile" :class="{ off: kind && x.kind !== kind, narrow: ideaRatio(x) < 0.8, playing: playing === x.id }"
        :style="tileStyle(i, x)" :aria-pressed="x.id === cur?.id" :aria-label="t('home3.tile', { kind: t(`home3.kind.${x.kind}`), name: ideaName(x) })" :title="ideaText(x)"
        @click="pick(x)" @mouseenter="play(x, $event)" @mouseleave="stop" @focus="play(x, $event)" @blur="stop">
        <img v-if="x.poster" :src="x.poster" alt="" loading="lazy">
        <span v-else class="h3-none" :data-k="x.kind" aria-hidden="true"><Icon :name="KIND_ICON[x.kind]" :size="20" /></span>
        <video v-if="x.video && !calm" :src="x.video" muted loop playsinline preload="none" aria-hidden="true" tabindex="-1" />
        <span class="h3-bd" aria-hidden="true"><Icon :name="KIND_ICON[x.kind]" :size="16" /></span>
        <span class="h3-nm" aria-hidden="true">{{ ideaName(x) }}</span>
      </button>
    </div>
  </div>
</template>
