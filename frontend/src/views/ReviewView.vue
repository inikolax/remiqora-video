<script setup lang="ts">
// «Просмотр» (#/p/<id>/review): all the scenes of a video in one go. The player and under it the strip of scenes, on
// the right the scene on screen: its takes, checks and notes and the three marks; at the foot the totals, what a
// reshoot takes and its one button. Everything has a key (the «?» sheet); ↑↓ only shows another take - «1» takes it.
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../components/Icon.vue'
import HelpModal from '../components/help/HelpModal.vue'
import ReviewStage from '../components/review/ReviewStage.vue'
import ReviewStrip from '../components/review/ReviewStrip.vue'
import CompareTakes from '../components/review/CompareTakes.vue'
import { S, banner, onJobEnd } from '../lib/store'
import { post } from '../lib/api'
import { P, flushSave, liveRender, lastRender, liveWriter, loadEstimate, openProject, reloadProject } from '../lib/project'
import { calmOf, foundLabel, foundOf, pickTake, problemsOf, rewriteScene, takesOf, taking } from '../lib/board'
import { R, addNote, dropped, isShot, loadReview, markOf, notesOf, redoScenes, refreshCost, removeNote, reshoot, saveDrop, saveMark, sid, stateOf, takeOf, videoOf } from '../lib/review'
import { mins, mmss } from '../lib/format'
import type { Scene } from '../lib/types'
import '../styles/dailies.css'

const props = defineProps<{ id: string }>()
const router = useRouter()
const { t } = useI18n()
const loaded = ref(false)
const scenes = computed<Scene[]>(() => P.proj?.plan?.scenes || [])
const cur = ref(0)
const s = computed<Scene | undefined>(() => scenes.value[Math.min(cur.value, scenes.value.length - 1)])
const tall = computed(() => P.proj?.settings.aspect === '9:16')

// ---- the take on screen: the chosen one until ↑↓
const view = ref(0)
watch(() => [s.value && sid(s.value), s.value?.seed], () => { view.value = (s.value?.seed as number) || 0 }, { immediate: true })
const takes = computed(() => (s.value ? takesOf(s.value) : []))
const takeNo = computed(() => Math.max(0, takes.value.findIndex((x) => x.seed === view.value)) + 1)
const video = computed(() => (s.value ? videoOf(s.value, view.value) : null))
const playable = (x: Scene) => !dropped(x) && !!videoOf(x, x.seed as number)
function nextFrom(i: number, ok: (x: Scene) => boolean, wrap = false): number {
  const n = scenes.value.length
  for (let k = 1; k < n; k++) {
    const j = i + k
    if (j >= n && !wrap) return -1
    if (ok(scenes.value[j % n])) return j % n
  }
  return -1
}
const ahead = computed(() => { const j = nextFrom(cur.value, playable); return j < 0 ? '' : videoOf(scenes.value[j], scenes.value[j].seed as number)!.src })
const stage = ref<InstanceType<typeof ReviewStage> | null>(null)
function go(i: number) { if (i >= 0 && i < scenes.value.length) { cur.value = i; noting.value = false } }
function onEnded() { const j = nextFrom(cur.value, playable); if (j >= 0) go(j); else stage.value?.pause() }
function otherTake(by: number) {
  const list = takes.value
  if (list.length < 2) return
  const k = list.findIndex((x) => x.seed === view.value)
  view.value = list[(k + by + list.length) % list.length].seed
}

// ---- marks
const autonext = ref(localStorage.getItem('review-autonext') !== '0')
watch(autonext, (v) => localStorage.setItem('review-autonext', v ? '1' : '0'))
const undo: (() => void)[] = []
function advance() {
  if (!autonext.value) return
  const j = nextFrom(cur.value, (x) => !stateOf(x) && !!videoOf(x, x.seed as number), true)
  if (j >= 0) { go(j); stage.value?.play() } else stage.value?.pause()
}
function remember(x: Scene) {
  const id = sid(x), was = markOf(x), seed = x.seed as number, off = dropped(x), at = cur.value
  undo.push(async () => {
    const y = scenes.value.find((z) => sid(z) === id)
    if (!y) return
    go(at)
    if (dropped(y) !== off) await saveDrop(y, off)
    const z = scenes.value.find((q) => sid(q) === id)!
    if (z.seed !== seed) pickTake(z, seed)
    saveMark(z, was)
  })
}
function undoLast() { const f = undo.pop(); if (f) f(); else banner(t('review.nothingUndo'), 'info') }

async function keep() {
  const x = s.value
  if (!x) return
  if (!isShot(takeOf(x, view.value))) { banner(t('review.keepNotShot'), 'info'); return }
  const off = dropped(x)
  if (!off && markOf(x) === 'keep' && view.value === x.seed) { remember(x); saveMark(x, null); return }   // pressed again
  remember(x)
  const seed = view.value
  if (off) await saveDrop(x, false)
  const y = scenes.value.find((z) => sid(z) === sid(x))!
  pickTake(y, seed)
  saveMark(y, 'keep')
  advance()
}
async function redo() {
  const x = s.value
  if (!x) return
  const off = dropped(x)
  if (!off && markOf(x) === 'redo') { remember(x); saveMark(x, null); return }
  remember(x)
  if (off) await saveDrop(x, false)
  saveMark(scenes.value.find((z) => sid(z) === sid(x))!, 'redo')
  advance()
}
async function drop() {
  const x = s.value
  if (!x) return
  const off = dropped(x), n = x.index + 1
  remember(x)
  const back = undo[undo.length - 1]
  await saveDrop(x, !off)
  const y = scenes.value.find((z) => sid(z) === sid(x))
  if (off || !y || !dropped(y)) return   // brought back, or the server refused (the last scene)
  banner(t('review.droppedNews', { n }), 'info', undefined, { label: t('review.restore'), run: () => { const k = undo.indexOf(back); if (k >= 0) undo.splice(k, 1); back() } })
  advance()
}

// ---- notes: at the second the player stands on
const noting = ref(false)
const noteText = ref('')
const noteAt = ref(0)
const noteEl = ref<HTMLInputElement | null>(null)
async function startNote() {
  if (!video.value) return
  stage.value?.pause()
  noteAt.value = stage.value?.at() || 0
  noteText.value = ''
  noting.value = true
  await nextTick()
  noteEl.value?.focus()
}
function saveNote() {
  const text = noteText.value.trim()
  if (text && s.value) addNote(s.value, view.value, noteAt.value, text)
  closeNote()
}
function closeNote() { noting.value = false; (document.activeElement as HTMLElement | null)?.blur() }
const notes = computed(() => (s.value ? notesOf(s.value) : []))
const takeName = (seed: number) => { const k = takes.value.findIndex((x) => x.seed === seed); return k < 0 ? t('review.noteOldTake') : t('review.noteOtherTake', { n: k + 1 }) }
function seekNote(at: number, seed: number) {
  if (takes.value.some((x) => x.seed === seed)) view.value = seed
  stage.value?.pause()
  nextTick(() => stage.value?.seek(at))
}
// the writer takes the notes as the user's wish for the scene (POST /rewrite with `note`) - only from this button
const writer = computed(() => liveWriter(props.id))
const canImprove = computed(() => !!s.value && !!notes.value.length && (s.value.raw === undefined || s.value.raw === null) && !P.proj?.plan?.manual)
function improve() { if (s.value) rewriteScene(s.value, 'improve', notes.value.map((n) => `${mmss(n.t)} ${n.text}`).join('; ').slice(0, 900)) }

// ---- the scene's facts
const part = computed(() => {
  const x = s.value as (Record<string, any> | undefined)
  const k = x?.chorus ? 'chorus' : x?.part
  return P.proj?.plan?.clip && k ? (['intro', 'groove', 'break', 'drop', 'outro', 'chorus'].includes(k) ? t(`idea.part.${k}`) : k) : ''
})
const seconds = computed(() => (s.value ? Math.round(Number(s.value.end) - Number(s.value.start)) || Number(s.value.seconds) || 5 : 0))
const found = computed(() => (s.value ? [...(problemsOf(s.value) ? [problemsOf(s.value)] : []), ...foundOf(s.value.index).map(foundLabel)] : []))
const calm = computed(() => (s.value ? calmOf(s.value.index).map(foundLabel) : []))
const followers = computed(() => {
  const out: number[] = []
  for (let i = cur.value + 1; i < scenes.value.length && scenes.value[i].kind === 'continue' && scenes.value[i].chain === s.value?.chain; i++) out.push(i + 1)
  return out
})

// ---- the shooting going on, the last one's failure
const job = computed(() => liveRender(props.id))
const busy = computed<Record<string, string>>(() => Object.fromEntries((job.value?.progress?.scenes || []).map((r: any) => [r.id, r.status])))
const doneNow = computed(() => (job.value?.progress?.scenes || []).filter((r: any) => r.status === 'done' || r.status === 'cached').length)
watch(doneNow, (n, was) => { if (n > (was || 0)) reloadProject() })
const failed = computed(() => { const j = lastRender(props.id); return !job.value && j?.status === 'error' ? j.error || '' : '' })
const sceneState = computed(() => { const st = s.value && busy.value[sid(s.value)]; return st === 'running' ? t('review.shooting') : st === 'queued' ? t('review.queued') : '' })
const blocked = computed(() => (job.value ? '' : taking() ? t('review.takeGoing') : writer.value ? t('review.busyWriter') : ''))
async function renderAgain() {
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${props.id}/render`, { quality: null })] } catch (e) { banner((e as Error).message) }
}

// ---- totals and the price
const totals = computed(() => {
  const c = { keep: 0, redo: 0, drop: 0, none: 0 }
  for (const x of scenes.value) c[stateOf(x) || 'none']++
  return c
})
let timer: ReturnType<typeof setTimeout> | undefined
watch(() => [loaded.value, redoScenes.value.map(sid).join(), P.est], () => { clearTimeout(timer); timer = setTimeout(refreshCost, 200) })
const list = (a: number[]) => a.map((i) => i + 1).join(', ')
async function startReshoot() {
  const n = redoScenes.value.length
  stage.value?.pause()
  if (await reshoot()) banner(t('review.started') + `: ${n}`, 'info')
}
const anyShot = computed(() => scenes.value.some((x) => !!videoOf(x, x.seed as number) || takesOf(x).some((tk) => isShot(tk))))

// ---- keys
const comparing = ref(false)
const keys = ref(false)
const shotTakes = computed(() => takes.value.filter((x) => isShot(x)).length)
const sheet = computed(() => [
  { g: 'play', rows: [['space', t('review.k.spaceKey')], ['j', 'J'], ['k', 'K'], ['l', 'L'], ['frame', ', / .'], ['scene', '← / →'], ['m', 'M']] },
  { g: 'judge', rows: [['one', '1'], ['two', '2'], ['three', '3'], ['take', '↑ / ↓'], ['v', 'V'], ['c', 'C'], ['z', 'Z']] },
  { g: 'other', rows: [['help', '?']] },
])
function onKey(e: KeyboardEvent) {
  if (!loaded.value || e.altKey || comparing.value || keys.value || document.querySelector('[aria-modal="true"]')) return
  const el = e.target as HTMLElement
  if (el.closest?.('input, textarea, select, [contenteditable]')) return
  if (e.ctrlKey || e.metaKey) { if (e.code === 'KeyZ' && !e.shiftKey) { e.preventDefault(); undoLast() } return }
  // Space and Enter on a focused button or link are that button's
  if ((e.code === 'Space' || e.key === 'Enter') && el.closest?.('button, a')) return
  const num = /^(Digit|Numpad)([123])$/.exec(e.code)
  if (num) { if (!e.repeat) [keep, redo, drop][+num[2] - 1]() }
  else if (e.code === 'Space') { if (!e.repeat) stage.value?.toggle() }
  else if (e.code === 'KeyK') stage.value?.pause()
  else if (e.code === 'KeyL') { if (!e.repeat) stage.value?.forward() }
  else if (e.code === 'KeyJ') stage.value?.step(-1)
  else if (e.code === 'Comma') stage.value?.step(-1 / 24)
  else if (e.code === 'Period') stage.value?.step(1 / 24)
  else if (e.key === 'ArrowLeft') go(cur.value - 1)
  else if (e.key === 'ArrowRight') go(cur.value + 1)
  else if (e.key === 'ArrowUp') otherTake(-1)
  else if (e.key === 'ArrowDown') otherTake(1)
  else if (e.key === 'Home') go(0)
  else if (e.key === 'End') go(scenes.value.length - 1)
  else if (e.code === 'KeyC') startNote()
  else if (e.code === 'KeyV') { if (shotTakes.value > 1) { stage.value?.pause(); comparing.value = true } }
  else if (e.code === 'KeyZ') undoLast()
  else if (e.code === 'KeyM') { if (stage.value) stage.value.muted = !stage.value.muted }
  else if (e.key === '?') keys.value = true
  else return
  e.preventDefault()
}
// a mouse click does not leave the focus on a button: the next Space must play, not press it again
function noFocus(e: MouseEvent) { if ((e.target as HTMLElement).closest('button')) e.preventDefault() }
function picked(seed: number) { view.value = seed; if (s.value) saveMark(s.value, 'keep') }

let off: (() => void) | undefined
let alive = true
onMounted(async () => {
  addEventListener('keydown', onKey)
  off = onJobEnd((j) => { if (alive && loaded.value && j.params?.project === props.id) reloadProject() })
  try {
    await openProject(props.id)
    if (P.proj?.plan) await loadReview(props.id)
    if (!P.est) await loadEstimate()
  } catch (e) { if (alive) { banner((e as Error).message); router.push('/') } return }
  if (!alive || P.proj?.id !== props.id) return
  // start at the first scene not seen yet
  const first = scenes.value.findIndex((x) => !stateOf(x) && !!videoOf(x, x.seed as number))
  cur.value = first >= 0 ? first : Math.max(0, scenes.value.findIndex(playable))
  loaded.value = true
})
onUnmounted(() => { alive = false; clearTimeout(timer); off?.(); removeEventListener('keydown', onKey); flushSave() })
</script>

<template>
  <div v-if="!loaded" class="screen"><main class="main"><div class="empty-state" role="status"><span class="busy-note"><i class="spin" />{{ t('review.loading') }}</span></div></main></div>

  <div v-else class="rv" @mousedown="noFocus">
    <header class="rv-head">
      <router-link class="ghost" :to="{ path: `/p/${id}`, query: { step: 'shoot' } }"><Icon name="back" />{{ t('review.back') }}</router-link>
      <h1>{{ t('review.title') }}</h1>
      <span class="rv-name" :title="P.proj!.name">{{ P.proj!.name }}</span>
      <span class="grow" />
      <label v-if="anyShot" class="check-row rv-auto"><input v-model="autonext" type="checkbox">{{ t('review.autonext') }}</label>
      <button v-if="anyShot" type="button" class="ghost" aria-haspopup="dialog" @click="keys = true"><Icon name="help" />{{ t('review.keys') }} <kbd>?</kbd></button>
    </header>

    <div v-if="!scenes.length || !anyShot" class="empty-state rv-none">
      <Icon name="film" :size="28" />
      <span>{{ !scenes.length ? t('review.noBoard') : job ? t('review.renderGoing', { done: doneNow, all: job.progress?.scenes?.length || scenes.length }) : t('review.noShots') }}</span>
      <div v-if="failed" class="warn-line"><Icon name="warn" :size="14" /><span>{{ t('review.renderFailed', { msg: failed }) }}</span></div>
      <router-link class="btn" :to="{ path: `/p/${id}`, query: { step: scenes.length ? 'shoot' : 'script' } }">{{ scenes.length ? t('review.noShotsBtn') : t('review.noBoardBtn') }}</router-link>
    </div>

    <template v-else-if="s">
      <div class="rv-body">
        <div class="rv-main">
          <ReviewStage ref="stage" :video="video" :next="ahead" :tall="tall" :notes="notes.filter((n) => n.seed === view)" :state="sceneState"
            :empty="view === s.seed ? t('review.notShot') : t('review.takeNotShot')" :empty-sub="view === s.seed ? t('review.notShotSub') : ''" @ended="onEnded" />
          <form v-if="noting" class="rv-note-form" @submit.prevent="saveNote" @keydown.esc.stop.prevent="closeNote" @mousedown.stop>
            <label for="rv-note">{{ t('review.noteAt', { at: mmss(noteAt) }) }}</label>
            <input id="rv-note" ref="noteEl" v-model="noteText" class="field-in" maxlength="500" autocomplete="off" :placeholder="t('review.notePh')">
            <button type="submit" class="btn">{{ t('review.noteSave') }}</button>
            <button type="button" class="ghost" @click="closeNote">{{ t('review.noteCancel') }}</button>
          </form>
        </div>

        <aside class="rv-side" :aria-label="t('review.scene', { n: cur + 1 })">
          <div class="rv-title" aria-live="polite">
            <h2>{{ t('review.sceneOf', { n: cur + 1, all: scenes.length }) }}</h2>
            <p><span v-if="part">{{ part }}</span><span>{{ seconds }} {{ t('common.s') }}</span><span>{{ t('review.takeOf', { n: takeNo, all: takes.length }) }}</span>
              <span class="rv-st" :class="`is-${stateOf(s) || 'none'}`">{{ t(`review.st.${stateOf(s) || 'none'}`) }}</span></p>
            <p v-if="s.ru" class="rv-text" :title="s.ru">{{ s.ru }}</p>
          </div>

          <div class="rv-marks">
            <button type="button" class="rv-mark is-keep" :class="{ on: stateOf(s) === 'keep' && view === s.seed }" :aria-pressed="stateOf(s) === 'keep' && view === s.seed" aria-keyshortcuts="1" :disabled="!isShot(takeOf(s, view))" @click="keep"><Icon name="check" /><span>{{ t('review.keep') }}</span><kbd>1</kbd></button>
            <button type="button" class="rv-mark is-redo" :class="{ on: stateOf(s) === 'redo' }" :aria-pressed="stateOf(s) === 'redo'" aria-keyshortcuts="2" @click="redo"><Icon name="retake" /><span>{{ t('review.redo') }}</span><kbd>2</kbd></button>
            <button type="button" class="rv-mark is-drop" :class="{ on: stateOf(s) === 'drop' }" :aria-pressed="stateOf(s) === 'drop'" aria-keyshortcuts="3" @click="drop"><Icon :name="stateOf(s) === 'drop' ? 'reset' : 'close'" /><span>{{ stateOf(s) === 'drop' ? t('review.restore') : t('review.drop') }}</span><kbd>3</kbd></button>
          </div>
          <p v-if="dropped(s)" class="muted rv-small">{{ t('review.droppedHint') }} {{ P.proj!.plan!.clip ? t('review.droppedClip') : '' }}</p>

          <section v-if="takes.length > 1" class="rv-block">
            <h3>{{ t('review.takes') }} <small>↑ ↓</small></h3>
            <div class="rv-takes">
              <button v-for="(tk, i) in takes" :key="tk.seed" type="button" class="rv-take" :class="{ on: tk.seed === view, chosen: tk.seed === s.seed }" :aria-pressed="tk.seed === view" @click="view = tk.seed">
                {{ i + 1 }}<small v-if="tk.seed === s.seed">{{ t('review.chosen') }}</small></button>
              <button v-if="shotTakes > 1" type="button" class="btn rv-compare" aria-keyshortcuts="V" @click="stage?.pause(); comparing = true"><Icon name="grid" :size="14" />{{ t('review.compare') }}</button>
            </div>
            <p v-if="view !== s.seed" class="muted rv-small">{{ t('review.otherTake') }}</p>
            <p v-if="view !== s.seed && followers.length" class="warn-line rv-small"><Icon name="warn" :size="14" /><span>{{ t('review.followers', { list: followers.join(', ') }) }}</span></p>
          </section>

          <section class="rv-block">
            <h3>{{ t('review.checks') }}</h3>
            <p v-if="!video" class="muted rv-small">—</p>
            <ul v-else-if="found.length" class="rv-found"><li v-for="x in found" :key="x"><Icon name="warn" :size="13" />{{ x }}</li></ul>
            <p v-else class="muted rv-small">{{ t('review.clean') }}</p>
            <p v-if="calm.length" class="muted rv-small">{{ calm.join('; ') }}</p>
            <p v-if="view !== s.seed && found.length" class="muted rv-small">{{ t('review.checksChosen') }}</p>
          </section>

          <section class="rv-block">
            <h3>{{ t('review.notes') }}<button type="button" class="ghost" :disabled="!video" aria-keyshortcuts="C" @click="startNote"><Icon name="plus" :size="13" />{{ t('review.addNote') }} <kbd>C</kbd></button></h3>
            <ul v-if="notes.length" class="rv-notes">
              <li v-for="n in notes" :key="n.id" :class="{ other: n.seed !== view }">
                <button type="button" class="rv-at" :aria-label="t('review.noteSeek', { at: mmss(n.t) })" @click="seekNote(n.t, n.seed)">{{ mmss(n.t) }}</button>
                <span>{{ n.text }}<small v-if="n.seed !== view"> · {{ takeName(n.seed) }}</small></span>
                <button type="button" class="ghost rv-x" :aria-label="t('review.noteRemove')" :title="t('review.noteRemove')" @click="removeNote(n)"><Icon name="close" :size="12" /></button>
              </li>
            </ul>
            <p v-else class="muted rv-small">{{ t('review.noNotes') }}</p>
            <button v-if="canImprove" type="button" class="btn" :disabled="!!writer || !!job" :title="t('review.improveTitle')" @click="improve"><Icon name="spark" />{{ writer ? t('review.improving') : t('review.improve') }}</button>
          </section>
        </aside>
      </div>

      <ReviewStrip :scenes="scenes" :cur="cur" :busy="busy" :tall="tall" @pick="go" />

      <footer class="rv-foot">
        <div class="rv-sum">
          <p class="rv-totals" aria-live="polite">
            <span class="is-keep"><Icon name="check" :size="13" />{{ t('review.total.keep', { n: totals.keep }) }}</span>
            <span class="is-redo"><Icon name="retake" :size="13" />{{ t('review.total.redo', { n: totals.redo }) }}</span>
            <span class="is-drop"><Icon name="close" :size="13" />{{ t('review.total.drop', { n: totals.drop }) }}</span>
            <span>{{ totals.none ? t('review.total.none', { n: totals.none }) : t('review.allSeen') }}</span>
          </p>
          <p v-if="job" class="rv-small busy" role="status"><i class="spin" />{{ job.status === 'queued' ? t('review.renderQueued') : t('review.renderGoing', { done: doneNow, all: job.progress?.scenes?.length || scenes.length }) }}</p>
          <p v-else-if="failed" class="warn-line rv-small" role="alert"><Icon name="warn" :size="14" /><span>{{ t('review.renderFailed', { msg: failed }) }} <button type="button" class="link-btn" @click="renderAgain">{{ t('review.renderAgain') }}</button></span></p>
          <p v-else-if="blocked" class="rv-small muted">{{ blocked }}</p>
          <p v-else-if="totals.redo && R.cost" class="rv-small muted">
            <template v-if="R.cost.follow.length">{{ t('review.follow', { list: list(R.cost.follow) }) }}. </template>
            <template v-if="R.cost.other.length">{{ t('review.other', { list: list(R.cost.other) }) }}. </template>{{ t('review.assemble') }}</p>
        </div>
        <button type="button" class="primary rv-go" :disabled="!totals.redo || !!job || !!blocked || R.starting" @click="startReshoot">
          <Icon name="clapper" :size="18" />{{ !totals.redo ? t('review.reshoot') : R.cost && !R.costBusy ? t('review.reshootBtn', { n: totals.redo, time: mins(R.cost.seconds) }) : t('review.reshootCount', { n: totals.redo }) }}</button>
        <span v-if="!totals.redo" class="muted rv-small rv-gohint">{{ t('review.reshootNone') }}</span>
      </footer>

      <CompareTakes :s="s" :open="comparing" @close="comparing = false" @picked="picked" />
    </template>

    <HelpModal :open="keys" :title="t('review.k.title')" @close="keys = false">
      <div class="km">
        <section v-for="g in sheet" :key="g.g">
          <h3>{{ t(`review.k.groups.${g.g}`) }}</h3>
          <div class="km-grid">
            <div v-for="[a, k] in g.rows" :key="a" class="km-row"><span>{{ t(`review.k.${a}`) }}</span><span class="km-keys"><kbd>{{ k }}</kbd></span></div>
          </div>
        </section>
      </div>
    </HelpModal>
  </div>
</template>
