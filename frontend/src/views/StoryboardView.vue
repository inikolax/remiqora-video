<script setup lang="ts">
// «Раскадровка перед съёмкой» (#/p/<id>/storyboard): every start frame on one screen before the shooting. The scene's frame
// large, its marks on the right, all the scenes under it; then the studio's remarks and what the shooting goes with; at the
// foot the totals and the one button that shoots. The sibling of «Просмотр» (ReviewView.vue), which is about shot scenes.
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../components/Icon.vue'
import HelpModal from '../components/help/HelpModal.vue'
import ReviewStage from '../components/review/ReviewStage.vue'
import ShootSettings from '../components/storyboard/ShootSettings.vue'
import StoryRemarks from '../components/storyboard/StoryRemarks.vue'
import StoryStage from '../components/storyboard/StoryStage.vue'
import StoryStrip from '../components/storyboard/StoryStrip.vue'
import { S, banner, live, onJobEnd } from '../lib/store'
import { P, dirtyScenes, flushSave, liveAuto, liveRender, liveWriter, loadEstimate, openProject, reloadProject } from '../lib/project'
import { moreTake } from '../lib/board'
import { B, applyMarks, closeOffer, counts, drawFrames, file, loadBoard, makeAnimatic, markOf, openOffers, pickFrame, refresh, refreshCost, saveMark, shoot, sid, toApply, variants, type Mark } from '../lib/storyboard'
import { clock } from '../lib/queue'
import { mins, mmss } from '../lib/format'
import { promise, queueSecs } from '../lib/resume'
import LeftAsk from '../components/LeftAsk.vue'
import type { Scene } from '../lib/types'
import '../styles/dailies.css'
import '../styles/storyboard.css'

const props = defineProps<{ id: string }>()
const router = useRouter()
const { t, tm, rt } = useI18n()
const loaded = ref(false)
const rows = computed(() => B.scenes)
const cur = ref(0)
const row = computed(() => rows.value[Math.min(cur.value, rows.value.length - 1)])
const s = computed<Scene | undefined>(() => (row.value ? P.proj?.plan?.scenes.find((x) => sid(x) === row.value.id) : undefined))
const mark = computed(() => (row.value ? markOf(row.value.id) : null))
const tall = computed(() => P.proj?.settings.aspect === '9:16')
const part = (x?: Scene) => {
  const k = x?.chorus ? 'chorus' : x?.part
  return P.proj?.plan?.clip && k ? (['intro', 'groove', 'break', 'drop', 'outro', 'chorus'].includes(k) ? t(`idea.part.${k}`) : String(k)) : ''
}
const partOf = computed(() => rows.value.map((r) => part(P.proj?.plan?.scenes.find((x) => sid(x) === r.id))))
const parts = computed(() => partOf.value.map((p, i) => (p !== partOf.value[i - 1] ? p : '')))
const nums = (a: number[]) => a.map((i) => i + 1).join(', ')

function go(i: number) {
  if (i < 0 || i >= rows.value.length) return
  if (film.value) { player.value?.seek(rows.value[i].at + 0.01); cur.value = i; return }
  if (i !== cur.value) { wording.value = false; look.value = 0; reopened.value = '' }
  cur.value = i
}

// picked in the list below: on a phone the frame may be out of sight
const mainEl = ref<HTMLElement | null>(null)
function show(i: number) {
  go(i)
  if ((mainEl.value?.getBoundingClientRect().top || 0) < 0) mainEl.value!.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}

// ---- the offer on screen: 0 - the frame the scene has, then the others
const reopened = ref('')   // a scene whose choice was made, looked at again
const offer = computed(() => {
  const o = row.value?.file ? B.offers[row.value.id] : undefined
  return o && (!o.done || reopened.value === row.value.id) ? o : null
})
const look = ref(0)
function otherVariant(by: number) { if (offer.value) { const n = offer.value.items.length + 1; look.value = (look.value + by + n) % n } }
const picking = ref(false)
async function take(name: string) {
  const r = row.value
  if (!r || picking.value) return
  const was = r.file, id = r.id, at = cur.value
  picking.value = true
  try { if (!(await pickFrame(id, name))) return } finally { picking.value = false }
  look.value = 0
  reopened.value = ''
  undo.push(async () => { cur.value = at; reopened.value = id; if (was && await pickFrame(id, was)) { const y = rows.value.find((x) => x.id === id); if (y) saveMark(y, null) } })
  advance()
}

// ---- marks
const autonext = ref(localStorage.getItem('storyboard-autonext') !== '0')
watch(autonext, (v) => localStorage.setItem('storyboard-autonext', v ? '1' : '0'))
const undo: (() => void)[] = []
function undoLast() { const f = undo.pop(); if (f) f(); else banner(t('storyboard.nothingUndo'), 'info') }
function advance() {
  if (!autonext.value) return
  const n = rows.value.length
  for (let k = 1; k < n; k++) {
    const j = (cur.value + k) % n
    if (!markOf(rows.value[j].id)) { go(j); return }
  }
}
function set(m: Mark | null, note = '') {
  const r = row.value
  if (!r) return
  const was = B.marks[r.id], at = cur.value
  undo.push(() => { const y = rows.value.find((x) => x.id === r.id); if (y) { cur.value = at; saveMark(y, was?.mark || null, was?.note || '') } })
  saveMark(r, m, note)
  if (m) advance()
}
function keep() {
  if (offer.value && look.value > 0) { take(offer.value.items[look.value - 1].file); return }
  const again = mark.value === 'keep' && !offer.value
  reopened.value = ''
  set(again ? null : 'keep')
}
const why = computed(() => (!row.value || row.value.redraw ? '' : t(`storyboard.noRedraw.${row.value.state === 'cont' ? 'cont' : 'text'}`)))
function redraw() { if (why.value) banner(why.value, 'info'); else set(mark.value === 'redraw' ? null : 'redraw') }
function drop() { set(mark.value === 'drop' ? null : 'drop') }
function markStale(list: number[]) {
  const was = list.map((i) => rows.value[i]).filter((r) => r?.redraw).map((r) => ({ id: r.id, m: B.marks[r.id] }))
  undo.push(() => { for (const w of was) { const y = rows.value.find((x) => x.id === w.id); if (y) saveMark(y, w.m?.mark || null, w.m?.note || '') } })
  for (const w of was) saveMark(rows.value.find((x) => x.id === w.id)!, 'redraw')
}

const wording = ref(false)
const wordsText = ref('')
const wordsEl = ref<HTMLTextAreaElement | null>(null)
async function words() {
  if (!row.value) return
  if (!row.value.words) { banner(t('storyboard.noWords'), 'info'); return }
  wordsText.value = B.marks[row.value.id]?.note || ''
  wording.value = true
  await nextTick()
  wordsEl.value?.focus()
}
function saveWords() {
  const text = wordsText.value.trim()
  closeWords()
  if (text) set('words', text)
  else if (mark.value === 'words') set(null)
}
function closeWords() { wording.value = false; (document.activeElement as HTMLElement | null)?.blur() }

// ---- the animatic: played by the review's player, the strip follows it
const film = ref(false)
const player = ref<InstanceType<typeof ReviewStage> | null>(null)
let beat: ReturnType<typeof setInterval> | undefined
async function watchAll() {
  if (film.value && B.animatic.state === 'ready') { player.value?.toggle(); return }
  if (B.animatic.too_long || B.busy) return
  if (!(await makeAnimatic()) || !alive) return
  film.value = true
  wording.value = false
  await nextTick()
  player.value?.seek(row.value?.at || 0)
  player.value?.play()
  clearInterval(beat)
  beat = setInterval(() => {
    const at = (player.value?.at() || 0) + 0.02
    let i = 0
    while (i + 1 < rows.value.length && rows.value[i + 1].at <= at) i++
    cur.value = i
  }, 120)
}
function closeFilm() { clearInterval(beat); film.value = false; look.value = 0 }

// ---- what is going on
const render = computed(() => liveRender(props.id))
const auto = computed(() => (render.value ? undefined : liveAuto(props.id)))
const frameJob = computed(() => S.jobs.find((j) => j.kind === 'frame' && live(j) && j.params?.project === props.id))
const writer = computed(() => liveWriter(props.id))
const trial = computed(() => S.jobs.find((j) => j.kind === 'take' && live(j) && j.params?.project === props.id))
const rendered = computed(() => (render.value?.progress?.scenes || []).filter((r: any) => r.status === 'done' || r.status === 'cached').length)
const news = computed(() => {
  const r = render.value, f = frameJob.value
  if (r) return r.status === 'queued' ? t('storyboard.renderQueued') : t('storyboard.renderGoing', { done: rendered.value, all: r.progress?.scenes?.length || rows.value.length })
  if (auto.value) return t('storyboard.autoGoing')
  if (writer.value) return t('storyboard.writing')
  if (f) return f.status === 'queued' ? t('storyboard.drawingQueued') : t('storyboard.drawing', { done: f.progress?.done || 0, all: f.progress?.total || f.params?.scenes || 1 })
  return trial.value ? t('storyboard.takeGoing') : ''
})
const drawing = computed(() => (frameJob.value?.status === 'running' && typeof frameJob.value.progress?.scene === 'number' ? frameJob.value.progress.scene as number : null))
const working = computed(() => !!news.value)

// ---- totals and the price
const count = ref(variants.get())
watch(count, (n) => variants.set(n))
const totals = computed(() => ({ ...counts.value, offer: openOffers.value.length, none: rows.value.filter((r) => !markOf(r.id) && !(B.offers[r.id] && !B.offers[r.id].done)).length }))
let timer: ReturnType<typeof setTimeout> | undefined
watch(() => [loaded.value, count.value, P.proj?.updated, Object.entries(B.marks).map(([k, m]) => k + m.mark).join()], () => {
  clearTimeout(timer)
  timer = setTimeout(async () => { await refreshCost(count.value); clearTimeout(timer); timer = setTimeout(() => refreshCost(count.value, true), 900) }, 200)
})
const now = ref(Date.now())
const tick = setInterval(() => { now.value = Date.now() }, 20000)
// the shooting waits for the jobs before it in the line
const readyAt = computed(() => {
  if (!B.cost) return ''
  return clock(now.value / 1000 + queueSecs() + B.cost.seconds + B.cost.spare)
})
const allShot = computed(() => !!B.cost && !B.cost.to_shoot && B.cost.scenes > 0)
const applyTime = computed(() => (B.cost ? B.cost.draw_seconds + B.cost.words_seconds : 0))
const dirty = computed(() => dirtyScenes())
const canApply = computed(() => toApply.value + dirty.value.length > 0)

// ---- the two questions
const ask = ref<'' | 'drop' | 'shoot'>('')
const dropAt = computed(() => rows.value.flatMap((r, i) => (markOf(r.id) === 'drop' ? [i] : [])))
const orphans = computed(() => rows.value.flatMap((r, i) => (r.state === 'cont' && markOf(r.id) !== 'drop' && i && markOf(rows.value[i - 1].id) === 'drop' ? [i] : [])))
function apply() { if (canApply.value && !working.value) { if (dropAt.value.length) ask.value = 'drop'; else doApply() } }
async function doApply() {
  ask.value = ''
  closeFilm()
  if (!(await applyMarks(count.value))) return
  undo.length = 0
  cur.value = Math.min(cur.value, Math.max(0, rows.value.length - 1))
}
function start() {
  if (canApply.value || openOffers.value.length || B.missing.length) ask.value = 'shoot'
  else doShoot()
}
async function doShoot() {
  ask.value = ''
  player.value?.pause()
  if ((await shoot()) === 'auto') router.push({ path: `/p/${props.id}`, query: { step: 'shoot' } })
}
// a continuation can't be shot without the scene it goes on from
const trialAt = computed(() => (row.value?.state === 'cont' ? row.value.from ?? 0 : Math.min(cur.value, rows.value.length - 1)))
let tried = ''
async function tryOne() {
  const x = P.proj?.plan?.scenes[trialAt.value]
  if (!x) return
  const before = new Set(S.jobs.map((j) => j.id))
  await moreTake(x)
  tried = S.jobs.find((j) => j.kind === 'take' && !before.has(j.id))?.id || ''
}

// ---- keys
const keys = ref(false)
const sheet = computed(() => [
  { g: 'go', rows: [['scene', '← / →'], ['ends', 'Home / End'], ['space', t('storyboard.k.spaceKey')], ['esc', 'Esc']] },
  { g: 'mark', rows: [['one', '1'], ['two', '2'], ['three', '3'], ['x', 'X'], ['variant', '↑ / ↓'], ['z', 'Z']] },
  { g: 'other', rows: [['help', '?']] },
])
const tips = computed(() => (tm('storyboard.help.li') as unknown[]).map((x) => rt(x as string)))
function onKey(e: KeyboardEvent) {
  if (!loaded.value || !row.value || e.altKey || document.querySelector('[aria-modal="true"]')) return
  const el = e.target as HTMLElement
  if (el.closest?.('input, textarea, select, [contenteditable]')) return
  if (e.ctrlKey || e.metaKey) { if (e.code === 'KeyZ' && !e.shiftKey) { e.preventDefault(); undoLast() } return }
  if ((e.code === 'Space' || e.key === 'Enter') && el.closest?.('button, a')) return
  const num = /^(Digit|Numpad)([123])$/.exec(e.code)
  if (num) { if (!e.repeat) [keep, redraw, words][+num[2] - 1]() }
  else if (e.code === 'KeyX') { if (!e.repeat) drop() }
  else if (e.code === 'Space') { if (!e.repeat) watchAll() }
  else if (e.key === 'ArrowLeft') go(cur.value - 1)
  else if (e.key === 'ArrowRight') go(cur.value + 1)
  else if (e.key === 'ArrowUp' && offer.value && !film.value) otherVariant(-1)
  else if (e.key === 'ArrowDown' && offer.value && !film.value) otherVariant(1)
  else if (e.key === 'Home') go(0)
  else if (e.key === 'End') go(rows.value.length - 1)
  else if (e.key === 'Escape' && film.value) closeFilm()
  else if (e.code === 'KeyZ') undoLast()
  else if (e.key === '?') keys.value = true
  else return
  e.preventDefault()
}
// a mouse click does not leave the focus on a button: the next Space must play, not press it again
function noFocus(e: MouseEvent) { if ((e.target as HTMLElement).closest('button')) e.preventDefault() }

let off: (() => void) | undefined
let alive = true
watch(() => P.proj?.updated, () => { if (loaded.value) refresh() })
// pictures appear as they are drawn
watch(() => [frameJob.value?.id, frameJob.value?.progress?.done], async ([, n], [, was]) => { if (loaded.value && n && n !== was) { await reloadProject(); await refresh() } })
onMounted(async () => {
  addEventListener('keydown', onKey)
  off = onJobEnd(async (j) => {
    if (!alive || !loaded.value || j.params?.project !== props.id) return
    if (j.id === tried && j.status === 'done') banner(t('storyboard.trialDone'), 'info', `/p/${props.id}/review`)
    await reloadProject()
    await refresh()
  })
  try {
    await openProject(props.id)
    await loadBoard(props.id)
    if (!P.est && P.proj?.plan) await loadEstimate()
  } catch (e) { if (alive) { banner((e as Error).message); router.push('/') } return }
  if (!alive || P.proj?.id !== props.id) return
  const first = rows.value.findIndex((r) => !markOf(r.id))
  cur.value = Math.max(0, openOffers.value.length ? rows.value.findIndex((r) => r.id === openOffers.value[0]) : first)
  loaded.value = true
})
onUnmounted(() => { alive = false; clearTimeout(timer); clearInterval(tick); clearInterval(beat); off?.(); removeEventListener('keydown', onKey); flushSave() })
</script>

<template>
  <div v-if="!loaded" class="screen"><main class="main"><div class="empty-state" role="status"><span class="busy-note"><i class="spin" />{{ t('storyboard.loading') }}</span></div></main></div>

  <div v-else class="rv sb" @mousedown="noFocus">
    <header class="rv-head">
      <router-link class="ghost" :to="`/p/${id}`"><Icon name="back" />{{ t('storyboard.back') }}</router-link>
      <h1>{{ t('storyboard.title') }}</h1>
      <span class="rv-name" :title="P.proj!.name">{{ P.proj!.name }}</span>
      <span class="grow" />
      <template v-if="row">
        <label class="check-row rv-auto"><input v-model="autonext" type="checkbox">{{ t('storyboard.autonext') }}</label>
        <button type="button" class="ghost" aria-haspopup="dialog" @click="keys = true"><Icon name="help" />{{ t('storyboard.keys') }} <kbd>?</kbd></button>
      </template>
    </header>

    <div v-if="!row" class="empty-state rv-none">
      <Icon name="film" :size="28" />
      <span v-if="writer || auto" class="busy"><i class="spin" />{{ news }}</span>
      <template v-else><span>{{ t('storyboard.noScenes') }}</span>
        <router-link class="btn" :to="{ path: `/p/${id}`, query: { step: 'script' } }">{{ t('storyboard.noScenesBtn') }}</router-link></template>
    </div>

    <template v-else>
      <div v-if="allShot && !render" class="sb-note"><Icon name="check" /><span>{{ t('storyboard.allShot') }}</span></div>
      <div v-else-if="B.missing.length && !working" class="sb-note wait"><Icon name="image" />
        <span>{{ t('storyboard.missing', { x: t('storyboard.ofScenes', { n: B.missing.length }, B.missing.length) }) }}<template v-if="B.draw_problem"> {{ B.draw_problem }}</template></span>
        <button type="button" class="btn" :disabled="!!B.draw_problem || !!B.busy" @click="drawFrames(B.missing)"><Icon name="spark" />{{ t('storyboard.drawMissing', { x: t('storyboard.frames', { n: B.missing.length }, B.missing.length), time: mins(B.missing_seconds) }) }}</button></div>

      <div class="rv-body">
        <div ref="mainEl" class="rv-main">
          <template v-if="film">
            <ReviewStage ref="player" :video="{ src: file(B.animatic.file || ''), poster: '', old: false }" next="" :tall="tall" :notes="[]" empty="" @ended="player?.pause()" />
            <p class="rv-small sb-filmnote"><span v-if="B.animatic.state === 'ready'" class="muted">{{ t('storyboard.animaticNote') }}</span>
              <span v-else class="warn-line"><Icon name="warn" :size="14" />{{ t('storyboard.animaticStale') }} <button type="button" class="link-btn" :disabled="!!B.busy" @click="watchAll">{{ B.busy === 'animatic' ? t('storyboard.animaticMaking') : t('storyboard.animaticAgain') }}</button></span>
              <button type="button" class="btn" @click="closeFilm"><Icon name="image" :size="14" />{{ t('storyboard.animaticClose') }}</button></p>
          </template>
          <template v-else>
            <StoryStage :row="row" :n="cur + 1" :offer="offer" :at="look" :tall="tall" :mark="mark" :state="drawing === cur ? t('storyboard.drawing', { done: frameJob?.progress?.done || 0, all: frameJob?.progress?.total || 1 }) : ''"
              :busy="picking" :text="s?.ru || ''" @look="look = $event" @take="take" />
            <p class="rv-small sb-filmnote"><span v-if="offer || B.animatic.too_long" class="muted">{{ offer ? t('storyboard.offerHint') : t('storyboard.animaticLong') }}</span>
              <button v-if="offer" type="button" class="btn" @click="closeOffer(row.id)"><Icon name="close" :size="14" />{{ t('storyboard.offerClose') }}</button>
              <button v-else-if="B.offers[row.id]" type="button" class="btn" @click="reopened = row.id"><Icon name="grid" :size="14" />{{ t('storyboard.offerShow', { n: B.offers[row.id].items.length }) }}</button>
              <button type="button" class="btn" :disabled="!!B.busy || B.animatic.too_long" aria-keyshortcuts="Space" @click="watchAll"><i v-if="B.busy === 'animatic'" class="spin" /><Icon v-else name="play" :size="14" />{{ B.busy === 'animatic' ? t('storyboard.animaticMaking') : B.animatic.sound ? t('storyboard.animatic') : t('storyboard.animaticSilent') }}</button></p>
          </template>
        </div>

        <aside class="rv-side" :aria-label="t('storyboard.sceneOf', { n: cur + 1, all: rows.length })">
          <div class="rv-title" aria-live="polite">
            <h2>{{ t('storyboard.sceneOf', { n: cur + 1, all: rows.length }) }}</h2>
            <p><span v-if="partOf[cur]">{{ partOf[cur] }}</span><span>{{ mmss(row.at) }}–{{ mmss(row.at + row.seconds) }}</span>
              <span class="rv-st" :class="`is-${mark === 'redraw' || mark === 'words' ? 'redo' : mark || (offer ? 'redo' : 'none')}`">{{ t(`storyboard.st.${mark || (offer ? 'offer' : 'none')}`) }}</span></p>
          </div>
          <p v-if="s?.ru" class="sb-text">{{ s.ru }}</p>

          <div class="rv-marks sb-marks">
            <button type="button" class="rv-mark is-keep" :class="{ on: mark === 'keep' }" :aria-pressed="mark === 'keep'" aria-keyshortcuts="1" :disabled="picking" @click="keep"><Icon name="check" /><span>{{ offer && look ? t('storyboard.offerTake') : t('storyboard.mark.keep') }}</span><kbd>1</kbd></button>
            <button type="button" class="rv-mark is-redo" :class="{ on: mark === 'redraw' }" :aria-pressed="mark === 'redraw'" aria-keyshortcuts="2" :disabled="!!why" :title="why || undefined" @click="redraw"><Icon name="retake" /><span>{{ t('storyboard.mark.redraw') }}</span><kbd>2</kbd></button>
            <button type="button" class="rv-mark is-redo" :class="{ on: mark === 'words' }" :aria-pressed="mark === 'words'" aria-keyshortcuts="3" :disabled="!row.words" :title="row.words ? undefined : t('storyboard.noWords')" @click="words"><Icon name="pen" /><span>{{ t('storyboard.mark.words') }}</span><kbd>3</kbd></button>
            <button type="button" class="rv-mark is-drop" :class="{ on: mark === 'drop' }" :aria-pressed="mark === 'drop'" aria-keyshortcuts="X" @click="drop"><Icon name="close" /><span>{{ t('storyboard.mark.drop') }}</span><kbd>X</kbd></button>
          </div>

          <form v-if="wording" class="sb-words" @submit.prevent="saveWords" @keydown.esc.stop.prevent="closeWords" @mousedown.stop>
            <label for="sb-words">{{ t('storyboard.wordsLabel') }}</label>
            <textarea id="sb-words" ref="wordsEl" v-model="wordsText" class="field-in" rows="3" maxlength="500" :placeholder="t('storyboard.wordsPh')" @keydown.enter.exact.prevent="saveWords" />
            <div><button type="submit" class="btn">{{ t('storyboard.wordsSave') }}</button><button type="button" class="ghost" @click="closeWords">{{ t('storyboard.cancel') }}</button></div>
          </form>
          <template v-else-if="mark === 'words'">
            <button type="button" class="sb-quote" :title="t('storyboard.mark.words')" @click="words"><Icon name="pen" :size="13" /><span>{{ B.marks[row.id].note }}</span></button>
            <p class="rv-small muted">{{ row.redraw ? t('storyboard.wordsHint') : t('storyboard.wordsHintCont') }}</p>
          </template>
          <p v-else-if="mark === 'redraw'" class="rv-small muted">{{ row.state === 'drawn' || row.state === 'own' ? t('storyboard.redrawHint', { x: t('storyboard.variants', { n: count }, count) }) : t('storyboard.redrawHint', { x: t('storyboard.variants', { n: 1 }, 1) }) }}</p>
          <p v-else-if="mark === 'drop'" class="rv-small muted">{{ t('storyboard.dropHint') }}</p>
          <p v-else-if="why" class="rv-small muted">{{ why }}</p>
          <StoryRemarks v-if="B.remarks.length" :remarks="B.remarks" :cur="cur" @go="show" @redraw="markStale" />
        </aside>
      </div>

      <StoryStrip :rows="rows" :parts="parts" :cur="cur" :tall="tall" :drawing="drawing" @pick="show" />

      <ShootSettings :count="count" :locked="!!render || !!auto || !!B.busy" @count="count = $event" />

      <footer class="rv-foot sb-foot">
        <div class="rv-sum">
          <p class="rv-totals" aria-live="polite">
            <span v-if="totals.keep" class="is-keep"><Icon name="check" :size="13" />{{ t('storyboard.total.keep', { n: totals.keep }) }}</span>
            <span v-if="totals.offer" class="is-redo"><Icon name="grid" :size="13" />{{ t('storyboard.total.offer', { n: totals.offer }) }}</span>
            <span v-if="totals.redraw" class="is-redo"><Icon name="retake" :size="13" />{{ t('storyboard.total.redraw', { n: totals.redraw }) }}</span>
            <span v-if="totals.words" class="is-redo"><Icon name="pen" :size="13" />{{ t('storyboard.total.words', { n: totals.words }) }}</span>
            <span v-if="totals.drop" class="is-drop"><Icon name="close" :size="13" />{{ t('storyboard.total.drop', { n: totals.drop }) }}</span>
            <span v-if="totals.none" class="muted">{{ t('storyboard.total.none', { n: totals.none }) }}</span>
          </p>
          <p v-if="news" class="rv-small busy" role="status"><i class="spin" />{{ news }}</p>
          <p v-else-if="B.cost" class="rv-small sb-plan">
            <span v-if="B.cost.redraw">{{ t('storyboard.redraw', { x: t('storyboard.frames', { n: B.cost.redraw }, B.cost.redraw), time: mins(B.cost.draw_seconds) }) }}</span>
            <span v-if="B.cost.to_shoot">{{ t('storyboard.shooting', { x: t('storyboard.inScenes', { n: B.cost.to_shoot }, B.cost.to_shoot), time: promise(B.cost.seconds, B.cost.spare, B.cost.rough, false), at: readyAt }) }}</span>
            <span v-if="B.cost.cached">{{ t('storyboard.cached', { n: B.cost.cached }) }}</span></p>
        </div>
        <div class="sb-acts">
          <button v-if="B.cost && !allShot" type="button" class="btn" :disabled="!!render || !!auto || !!trial || !!B.busy" :title="t('storyboard.trialTitle')" @click="tryOne"><Icon name="camera" :size="15" />{{ t('storyboard.trial', { n: trialAt + 1, time: mins(B.cost.per_scene) }) }}</button>
          <button type="button" class="btn sb-apply" :class="{ on: canApply }" :disabled="!canApply || working || !!B.busy" @click="apply"><i v-if="B.busy === 'apply'" class="spin" /><Icon v-else name="spark" :size="15" />{{ canApply && applyTime && !B.costBusy ? t('storyboard.applyTime', { time: mins(applyTime) }) : t('storyboard.apply') }}</button>
          <router-link v-if="allShot || render" class="primary rv-go" :to="`/p/${id}/review`"><Icon name="play" :size="18" />{{ t('storyboard.toReview') }}</router-link>
          <button v-else type="button" class="primary rv-go" :disabled="!!auto || !!trial || !!B.busy || !B.cost" @click="start"><Icon name="clapper" :size="18" />{{ readyAt ? t('storyboard.shootAt', { at: readyAt }) : t('storyboard.shoot') }}</button>
        </div>
      </footer>
    </template>

    <LeftAsk />
    <HelpModal :open="ask === 'drop'" narrow icon="warn" :title="t('storyboard.ask.dropTitle')" @close="ask = ''">
      <p>{{ t('storyboard.ask.drop', { list: nums(dropAt) }, dropAt.length) }}</p>
      <p v-if="P.proj?.plan?.clip">{{ t('storyboard.ask.dropClip') }}</p>
      <p v-if="orphans.length">{{ t('storyboard.ask.dropCont', { list: nums(orphans) }) }}</p>
      <template #foot><span class="grow" /><button type="button" class="ghost" @click="ask = ''">{{ t('storyboard.cancel') }}</button><button type="button" class="btn danger" @click="doApply">{{ t('storyboard.ask.dropYes') }}</button></template>
    </HelpModal>
    <HelpModal :open="ask === 'shoot'" narrow icon="warn" :title="t('storyboard.ask.shootTitle')" @close="ask = ''">
      <ul class="sb-list">
        <li v-if="toApply">{{ t('storyboard.ask.marks', { n: toApply }) }}</li>
        <li v-if="openOffers.length">{{ t('storyboard.ask.offers', { list: nums(rows.flatMap((r, i) => (openOffers.includes(r.id) ? [i] : []))) }) }}</li>
        <li v-if="dirty.length">{{ t('storyboard.ask.dirty', { list: nums(dirty) }) }}</li>
        <li v-if="B.missing.length">{{ t('storyboard.ask.missing', { list: nums(B.missing) }) }}</li>
      </ul>
      <template #foot><button type="button" class="ghost" @click="doShoot">{{ t('storyboard.ask.anyway') }}</button><span class="grow" />
        <button v-if="canApply && !working" type="button" class="btn acc" @click="ask = ''; apply()">{{ t('storyboard.ask.first') }}</button>
        <button v-else type="button" class="btn" @click="ask = ''">{{ t('storyboard.ask.look') }}</button></template>
    </HelpModal>
    <HelpModal :open="keys" :title="t('storyboard.k.title')" @close="keys = false">
      <section class="sb-help"><h3>{{ t('storyboard.help.title') }}</h3><p>{{ t('storyboard.help.lead') }}</p><ul class="sb-list"><li v-for="x in tips" :key="x">{{ x }}</li></ul></section>
      <div class="km">
        <section v-for="g in sheet" :key="g.g">
          <h3>{{ t(`storyboard.k.groups.${g.g}`) }}</h3>
          <div class="km-grid">
            <div v-for="[a, k] in g.rows" :key="a" class="km-row"><span>{{ t(`storyboard.k.${a}`) }}</span><span class="km-keys"><kbd>{{ k }}</kbd></span></div>
          </div>
        </section>
      </div>
    </HelpModal>
  </div>
</template>
