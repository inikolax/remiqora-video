<script setup lang="ts">
// The video's own screen (stage 2 of the creation flow): its name and its line (Формат,
// Длина, Вид, Модель, Качество - ProjectHead.vue), the ribbon of the six steps with their states and the one main
// button (VideoFlow.vue), and under it the panel of the step pressed - the address keeps it (?step=script|cast|places|
// frames|shoot|edit; ?step=video - the montage when the video is built, else the shooting). The panels are the
// screens the project had before, moved under their steps:
//   Сценарий - the scenes as sentences (SceneRows, the default since stage 3: Кто · Где · что происходит · Как снято),
//     or as the cutting table: how they are shown chosen above them - a contact sheet of all by episode
//     (BoardGrid, the default), the frame of one (BoardFrame), the script of all (BoardScript), a clip's skeleton - the
//     selected scene or the picked ones (GroupPanel) on the right, the video's track at the bottom
//     (BoardTrack). A scene opens on the whole page (SceneDetail.vue) by a double click, Enter or ⤢; the address keeps
//     it (?scene=N), so «Назад» in the browser closes it. ← → step through the scenes, Esc drops the picked ones;
//   Состав - the casting (LookCard); Места - PlacesCard; Кадры - every scene's first frame (FramesPanel);
//   Съёмка - how it is shot (ShootPanel: LoRA, music, output) and the shots (ShotsPanel);
//   Монтаж - the assembled video, its download and the cutting room (FinalPanel).
// An autopilot stop is the step's own screen: the step it waits at is opened and marked «ждёт вас», its question
// (AutoAsk) or the word «шаг готов» on top of the panel.
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../components/Icon.vue'
import SidePanel from '../components/SidePanel.vue'
import AutoAsk from '../components/AutoAsk.vue'
import LeftAsk from '../components/LeftAsk.vue'
import StoryStop from '../components/project/StoryStop.vue'
import LookCard from '../components/board/LookCard.vue'
import PlacesCard from '../components/board/PlacesCard.vue'
import BoardFrame from '../components/board/BoardFrame.vue'
import BoardGrid from '../components/board/BoardGrid.vue'
import BoardScript from '../components/board/BoardScript.vue'
import ClipSkeleton from '../components/board/ClipSkeleton.vue'
import BoardTrack from '../components/board/BoardTrack.vue'
import GroupPanel from '../components/board/GroupPanel.vue'
import SceneInspector from '../components/board/SceneInspector.vue'
import SceneDetail from '../components/board/SceneDetail.vue'
import ScenePeek from '../components/board/ScenePeek.vue'
import ShootPanel from '../components/board/ShootPanel.vue'
import WriterThinking from '../components/WriterThinking.vue'
import ProjectHead from '../components/project/ProjectHead.vue'
import VideoFlow from '../components/project/VideoFlow.vue'
import FramesPanel from '../components/project/FramesPanel.vue'
import ShotsPanel from '../components/project/ShotsPanel.vue'
import FinalPanel from '../components/project/FinalPanel.vue'
import SceneRows from '../components/project/SceneRows.vue'
import ClipSong from '../components/project/ClipSong.vue'
import { SING_RULES, hasChorus, sceneAt, setSingRule, singRule } from '../lib/clipScene'
import FlowCostAsk from '../components/project/FlowCostAsk.vue'
import { S, banner, onJobEnd, stageKind } from '../lib/store'
import { promise } from '../lib/resume'
import { sceneList } from '../lib/shoot'
import { post } from '../lib/api'
import { P, flushSave, liveAuto, liveWriter, openProject, projectCall, reloadProject, rewrite, scheduleSave, unsaved } from '../lib/project'
import { TL, needsTranslation } from '../lib/textLang'
import { dec } from '../lib/format'
import { lenOf, peek, shotPng } from '../lib/board'
import { FLOW_IDS, type FlowStep, flowOfStage } from '../lib/flow'
import { useProjectFlow } from '../lib/projectFlow'

const { t } = useI18n()
const props = defineProps<{ id: string }>()
const router = useRouter()
const route = useRoute()
const loaded = ref(false)
const p = computed(() => P.proj?.plan || null)
const F = useProjectFlow()
const job = computed(() => (P.proj ? liveWriter(P.proj.id) : undefined))
// the writer's thinking (WriterThinking.vue): the live writer's, else the last finished one's as «Подумал 41 с ▸»
const thinkJob = computed(() => job.value || (P.proj ? S.jobs.filter((j) => (j.kind === 'write' || j.kind === 'rewrite') && j.params?.project === P.proj!.id
  && j.status === 'done' && j.progress?.thinking?.text).sort((a, b) => (b.finished || 0) - (a.finished || 0))[0] : undefined))
// «Сделать ролик» (app/autopilot.py): its job (the writer's thinking while it writes)
const auto = computed(() => (P.proj ? liveAuto(P.proj.id) : undefined))
const scene = computed(() => p.value && p.value.scenes[Math.min(P.sel, p.value.scenes.length - 1)])
const unlocked = computed(() => (p.value ? p.value.scenes.filter((s) => !s.locked).length : 0))
const locked = computed(() => (p.value ? p.value.scenes.length - unlocked.value : 0))
// scenes in another language than the texts' (app/i18n.py): «Перевести на …» has work
const english = computed(() => (p.value ? p.value.scenes.filter((s) => needsTranslation(s)).length : 0))
// the writer rewrites every scene without a lock: more than three - it asks first
function rewriteUnlocked() {
  const n = unlocked.value
  if (n > 3 && !confirm(t('board.rewriteAsk', { scenes: t('board.scenesAcc', n), locked: locked.value }))) return
  rewrite('unlocked')
}
const busyText = computed(() => {
  const j = job.value
  if (!j) return ''
  if (j.params?.how === 'ru') return t('board.busy.ru', { step: j.step || 0, steps: j.steps || english.value, lang: TL.name })
  const k = stageKind(j)   // a clip's job goes on after the storyboard: the places, the singer, the frames
  if (k !== 'write' && j.kind === 'write') return `${t(`board.busy.${k}`, { done: j.progress?.done || 0, all: j.progress?.total || '…' })}…`
  return `${j.kind === 'write' ? t('board.busy.write') : j.params?.how === 'looks' ? t('board.busy.looks')
    : j.params?.how === 'describe' ? t('board.busy.describe') : t('board.busy.rewrite')}…`
})

// no storyboard and no writer at work: the writer failed - its error, and «Расписать ещё раз» with the same idea and
// settings (POST /write; a clip starts again from the home screen)
const failed = computed(() => (P.proj ? S.jobs.filter((j) => j.kind === 'write' && j.params?.project === P.proj!.id && j.status === 'error')
  .sort((a, b) => (b.created || 0) - (a.created || 0))[0] : undefined))
const canRewrite = computed(() => !!P.proj && !P.proj.settings.clip && !!(P.proj.settings.idea || '').trim())
const retrying = ref(false)
async function writeAgain() {
  retrying.value = true
  try { const r = await post(`/api/projects/${P.proj!.id}/write`, { model: S.llm }); S.jobs = [...S.jobs, r.job] }
  catch (e) { banner((e as Error).message) } finally { retrying.value = false }
}

// «+ Сцена» / «+ Эпизод» (the grid's end of an episode, «Добавить сцену» in the script): an empty scene after scene
// `after` - a continuation in its episode or a new episode; in a clip it takes the second half of that scene's time,
// so the song stays under the others (POST /scenes/{i}/insert). The writer fills it.
async function addScene(after = P.sel, kind: 'continue' | 'new' = 'continue') {
  const pl = p.value!, s = pl.scenes[after]
  if (pl.clip && s) {   // the numbers first: the scene before gives half its time, and a shot one is shot again
    const len = lenOf(s), num = (x: number) => dec((Math.round(x * 10) / 10).toFixed(1))
    const ask = [t('board.grid.clipAsk', { n: after + 1, a: num(len / 2), b: num(len / 2) }), shotPng(after) ? t('board.grid.clipAskShot', { n: after + 1 }) : '', t('board.grid.clipAskGo')]
    if (!confirm(ask.filter(Boolean).join('\n\n'))) return
  }
  if (!(await projectCall('POST', `/scenes/${after}/insert`, { kind }))) return
  P.picked = []
  P.sel = after + 1
  if (!p.value!.manual) rewrite('fill', [after + 1])
}

// a scene moved in the script (a line dragged onto another)
function move(f: number, to: number) {
  const pl = p.value!
  const [moved] = pl.scenes.splice(f, 1)
  pl.scenes.splice(f < to ? to - 1 : to, 0, moved)
  P.picked = []
  P.sel = pl.scenes.indexOf(moved)
  scheduleSave()
}
// «Сценарий»'s centre: all the scenes in a grid (by default), the frame of the selected one, the script, a clip's
// skeleton (where a clip with scenes nobody wrote yet opens) or its song
const unwritten = computed(() => (p.value?.scenes || []).filter((s) => !(s.beats_en || []).some((b: string) => (b || '').trim())).length)
// (a clip's song is the strip over its rows since stage 5: the older «song» view opens the rows)
const view = computed<'rows' | 'grid' | 'frame' | 'script' | 'clip'>(() => (P.view === 'song' || (P.view === 'clip' && !p.value?.clip) ? 'rows'
  : P.view || (p.value?.clip && unwritten.value ? 'clip' : 'rows')))
// a clip's «Сценарий»: the song's strip over the rows, the scene under its playhead lit, a row's time plays from there
const songEl = ref<InstanceType<typeof ClipSong> | null>(null)
const playing = ref(-1)
const playScene = (i: number) => { const pl = p.value; if (pl?.scenes[i]) { P.sel = i; songEl.value?.playAt(sceneAt(pl, pl.scenes[i])) } }
const singNow = computed(() => (p.value?.clip ? singRule(p.value) : ''))
const singRules = computed(() => SING_RULES.filter((r) => r !== 'chorus' || (p.value && hasChorus(p.value))))

// ---- the step whose panel is open: the address keeps it
const isStep = (s: unknown): s is FlowStep => FLOW_IDS.includes(s as FlowStep)
const videoStep = (): FlowStep => (F.facts.value.edit?.state === 'done' ? 'edit' : 'shoot')
function openStep(s: FlowStep) {
  P.tab = s
  if (route.query.step !== s) router.replace({ query: { ...route.query, step: s } })
}
function stepFromRoute() {
  const q = route.query.step
  if (q === 'video') { openStep(videoStep()); return true }
  if (isStep(q)) { P.tab = q; return true }
  return false
}
watch(() => route.query.step, () => { if (loaded.value) stepFromRoute() })
// the step the autopilot waits at (a pause of «на каждом шаге», a key stop's question) opens by itself
const waitStep = computed<FlowStep | null>(() => F.askStep.value)
watch(waitStep, (s, was) => { if (s && s !== was && loaded.value) openStep(s) })
// the step to open first: the one waiting, the finished video, a shoot going on, else the script
function firstStep(): FlowStep {
  if (waitStep.value) return waitStep.value
  if (F.runStep.value === 'shoot' || F.runStep.value === 'edit') return F.runStep.value
  if (F.facts.value.edit?.state === 'done') return 'edit'
  return 'script'
}

// the scene on the whole page: ?scene=N in the address; stepping to another scene there rewrites N in place
const detail = computed(() => route.query.scene !== undefined)
const openDetail = (i = P.sel) => { P.sel = i; router.push({ query: { ...route.query, step: 'script', scene: String(i + 1) } }) }
const closeDetail = () => { const { scene: _, ...q } = route.query; router.push({ query: q }) }
watch(() => route.query.scene, (n) => { const i = Number(n) - 1; if (n !== undefined && p.value && i >= 0 && i < p.value.scenes.length) P.sel = i })
watch(() => P.sel, (i) => { if (loaded.value && detail.value && route.query.scene !== String(i + 1)) router.replace({ query: { ...route.query, scene: String(i + 1) } }) })
// a scene card elsewhere (the frames, the casting) opens it under «Сценарий»
const toScene = (i: number) => { P.picked = []; P.sel = i; openStep('script') }
// Enter on the storyboard (not in a field) opens the selected scene, Space shows it big in a window
function onKey(e: KeyboardEvent) {
  if (!loaded.value || detail.value || e.altKey || e.ctrlKey || e.metaKey || !p.value || P.tab !== 'script') return
  if ((e.target as HTMLElement).closest?.('input, textarea, select, button, a, video, [contenteditable]')) return
  const n = p.value.scenes.length
  if (e.key === 'Enter') openDetail()
  else if (e.key === ' ') peek.value = P.sel
  else if (e.key === 'ArrowLeft' && P.sel > 0) { P.picked = []; P.sel-- }
  else if (e.key === 'ArrowRight' && P.sel < n - 1) { P.picked = []; P.sel++ }
  else if (e.key === 'Escape' && P.picked.length) P.picked = []
  else return
  e.preventDefault()
}

// a clip's job saves the storyboard, then each place and frame, before it ends: the board shows them as they come
// (edits not saved yet stay on top of what comes - lib/project.ts adopt)
watch(() => (job.value?.kind === 'write' ? `${job.value.progress?.stage}:${job.value.progress?.done}` : ''),
  (v, was) => { if (v && was && v !== was) reloadProject() })
// «Сделать ролик» likewise, through its stages (the script, the portrait, the places, the frames, the scenes shot)
watch(() => { const pr = (auto.value as any)?.progress; return pr ? `${pr.auto?.stage}:${pr.auto?.stage === 'render' ? '' : `${pr.stage}:${pr.done}`}` : '' },
  (v, was) => { if (v !== was && was) reloadProject() })

// pictures the autopilot could not draw and went on without (clip_api.note), as long as they are still missing (a clip
// draws its first hero alone, the singer)
const undrawn = computed(() => {
  const n = { ...(P.proj as any)?.autopilot?.notes, ...p.value?.clip } as Record<string, string>, f = F.facts.value.frames
  const cast = p.value?.cast || [], places = (p.value?.places || []) as Record<string, any>[]
  return [
    { id: 'script', why: n.lyrics_error || '' },
    { id: 'hero', pic: true, why: (p.value?.clip ? cast.slice(0, 1) : cast).some((c) => !c.photo) ? n.draw_error : '' },
    { id: 'places', pic: true, why: !places.length || places.some((x) => !x.photo) ? n.places_error : '' },
    { id: 'frames', pic: true, why: !f || f.n > f.drawn ? n.frames_error : '' },
    { id: 'extend', why: n.extend_error || '' },
    { id: 'faces', why: n.faces_error || '' },
  ].filter((x) => x.why)
})
// the autopilot's error, said over the panels (its «Продолжить» is the main button)
const autoError = computed(() => (P.flow && !P.flow.finished && P.flow.error && !auto.value ? P.flow.error : ''))
// the storyboard's stop: what the shooting takes, in words
const shootTime = computed(() => { const e = P.est?.[P.proj?.settings.quality || 'draft']; return e ? promise(e.seconds, e.spare || 0, !!e.rough) : '' })
// the scenes that could not be shot, by their reasons («Переснять эти» is the main button)
const failures = computed(() => {
  const by = new Map<string, number[]>()
  for (const x of F.failed.value) by.set(x.why, [...(by.get(x.why) || []), x.index])
  return [...by].map(([why, at]) => ({ why, list: sceneList(at), n: at.length }))
})
const panelHead = computed(() => (P.tab === 'script' ? '' : t(`flow.step.${P.tab}`)))
// «Шаг 2 из 6» over a step's panel: where the user is in the video's six steps
const stepOf = computed(() => t('flow5.stepOf', { n: FLOW_IDS.indexOf(P.tab as FlowStep) + 1, all: FLOW_IDS.length }))

// a job of this project ended: show what it did - a shoot too, it writes the scenes' seeds, takes and camera
let off: () => void
let alive = true   // false once the screen is left: a late answer is not for it
const leave = () => { if (unsaved()) flushSave() }
onMounted(async () => {
  // listeners and the job hook first: leaving during the load must not leave them behind
  addEventListener('keydown', onKey)
  addEventListener('beforeunload', leave)
  off = onJobEnd((j) => { if (alive && loaded.value && j.params?.project === props.id) reloadProject() })
  try { await openProject(props.id) } catch (e) { if (alive) { banner((e as Error).message); router.push('/') } return }
  if (!alive || P.proj?.id !== props.id) return
  if (route.query.scene !== undefined && p.value) P.sel = Math.min(Math.max(Number(route.query.scene) - 1 || 0, 0), p.value.scenes.length - 1)
  if (!stepFromRoute()) P.tab = firstStep()
  loaded.value = true
})
onUnmounted(() => { alive = false; off?.(); removeEventListener('beforeunload', leave); removeEventListener('keydown', onKey) })
onBeforeRouteLeave(() => flushSave())
</script>

<template>
  <!-- the project being read: a spinner, not a blank black screen -->
  <div v-if="!loaded" class="screen"><main class="main"><div class="empty-state" role="status"><span class="busy-note"><i class="spin" />{{ t('board.loading') }}</span></div></main></div>

  <SceneDetail v-else-if="p && scene && detail" :p="p" :s="scene" @close="closeDetail" />

  <div v-else-if="P.proj" class="bv pv">
    <div class="pv-top">
      <ProjectHead :p="p" :busy="!!job" />
      <VideoFlow :p="p" @open="openStep" />
    </div>

    <div v-if="autoError || (waitStep && waitStep === P.tab)" class="pv-notes">
      <div v-if="autoError" class="pv-banner warn" role="alert"><Icon name="warn" :size="16" /><div><b>{{ t('flow.v.errH', { step: t(`flow.step.${flowOfStage(P.flow?.stage) || 'script'}`) }) }}</b><p>{{ autoError }}</p></div></div>
      <AutoAsk v-else-if="F.ask.value" :pid="P.proj.id" :ask="F.ask.value" />
      <StoryStop v-else-if="P.flow?.stage === 'storyboard'" :time="shootTime" />
      <div v-else class="pv-banner" role="status"><Icon name="check" :size="16" /><div><b>{{ t('flow.v.waitH') }}</b><p>{{ t('flow.v.waitP') }}</p></div></div>
    </div>

    <div v-if="undrawn.length && !auto" class="pv-notes">
      <div class="pv-banner warn" role="status"><Icon name="warn" :size="16" /><div><b>{{ t(undrawn.every((x) => x.pic) ? 'flow.v.undrawnH' : 'resume.without') }}</b>
        <p v-for="x in undrawn" :key="x.id">{{ t(x.pic ? `flow.v.undrawn.${x.id}` : `resume.note.${x.id}`) }}: {{ x.why }}</p></div></div>
    </div>

    <div v-if="failures.length && !F.jobs.value.length" class="pv-notes">
      <div class="pv-banner warn" role="status"><Icon name="warn" :size="16" /><div><b>{{ t('resume.failH', { k: p!.scenes.length - F.failed.value.length, n: p!.scenes.length }) }}</b>
        <p v-for="x in failures" :key="x.why">{{ t('resume.failText', { list: x.list, why: x.why }, x.n) }}</p>
        <p>{{ t(p?.clip || P.proj.settings.track_sync ? 'resume.failStill' : 'resume.failCut') }}</p></div></div>
    </div>

    <!-- 1. Сценарий -->
    <template v-if="P.tab === 'script'">
      <WriterThinking v-if="thinkJob" class="bv-note" :job="thinkJob" :title="job ? busyText : undefined" />
      <div v-if="!p" class="pv-panel"><div class="empty-state pv-empty">
        <span v-if="job || auto">{{ t('board.canClose') }}</span>
        <template v-else><span>{{ t('board.noBoard') }}</span>
          <div v-if="failed?.error" class="warn-line board-err"><Icon name="warn" :size="14" /><span>{{ failed.error }}</span></div>
          <div class="acts"><button v-if="canRewrite" type="button" class="primary" :disabled="retrying" @click="writeAgain"><Icon name="spark" :size="16" />{{ t('board.writeAgain') }}</button>
            <router-link class="btn" to="/">{{ t('board.backToIdea') }}</router-link></div></template>
      </div></div>
      <!-- the scenes as sentences: the default, the whole width -->
      <div v-else-if="scene && view === 'rows'" class="pv-panel sr-panel">
        <div class="pv-ph"><div class="pv-pht"><span class="pv-step">{{ stepOf }}</span><h2>{{ t('flow.step.script') }}</h2><span class="muted">{{ p.clip ? t('scn.clip.ph') : t('scn.ph') }}</span></div>
          <span class="grow" />
          <button type="button" class="btn" :title="t('board.bar.gridTitle')" @click="P.view = 'grid'"><Icon name="grid" :size="14" />{{ t('scn.showGrid') }}</button>
          <button v-if="!p.manual && unlocked" type="button" class="btn" :disabled="!!job" @click="rewriteUnlocked"><Icon name="spark" />{{ t('scn.rewriteFree') }}</button></div>
        <template v-if="p.clip">
          <ClipSong ref="songEl" :p="p" @cur="playing = $event" />
          <div v-if="p.mode !== 'none'" class="csg-opts"><span class="csg-opt" id="csg-sing-l">{{ t('scn.clip.singRule') }}</span>
            <span class="seg csg-seg" role="group" aria-labelledby="csg-sing-l">
              <button v-for="r in singRules" :key="r" type="button" :class="{ on: singNow === r }" :aria-pressed="singNow === r" @click="setSingRule(p, r)">{{ t(`scn.clip.rule.${r}`) }}</button></span>
            <span class="muted csg-optnote">{{ singNow ? t('scn.clip.ruleNote') : t('scn.clip.ruleMixed') }}</span></div>
        </template>
        <SceneRows :p="p" :cur="playing" @open="openDetail" @add="addScene" @move="move" @play="playScene" />
      </div>
      <template v-else-if="scene">
        <div class="screen bv-body">
          <SidePanel id="board" class="side right" :label="t('board.sidePanel')" :width="380">
            <GroupPanel v-if="P.picked.length > 1" :p="p" />
            <SceneInspector v-else :key="`${P.sel}-${scene.kind}-${'raw' in scene}`" :p="p" :s="scene" @expand="openDetail()" />
          </SidePanel>
          <main class="main bv-center">
            <!-- how the scenes are shown: their own choice, above them -->
            <div class="bv-tools"><span>{{ view === 'grid' ? t('board.bar.viewAll') : view === 'frame' ? t('board.bar.viewFrame') : view === 'clip' ? t('board.skel.title') : t('board.bar.viewScript') }}</span>
              <span class="grow" /><span class="bv-show">{{ t('board.bar.show') }}</span>
              <nav class="seg bb-view" :aria-label="t('board.bar.show')">
                <button type="button" :aria-pressed="false" :title="t('scn.rowsTitle')" @click="P.view = 'rows'"><Icon name="lines" :size="14" />{{ t('scn.rows') }}</button>
                <button type="button" :class="{ on: view === 'grid' }" :aria-pressed="view === 'grid'" :title="t('board.bar.gridTitle')" @click="P.view = 'grid'"><Icon name="grid" :size="14" />{{ t('board.bar.grid') }}</button>
                <button type="button" :class="{ on: view === 'frame' }" :aria-pressed="view === 'frame'" :title="t('board.bar.frameTitle')" @click="P.view = 'frame'"><Icon name="play" :size="13" />{{ t('board.bar.frame') }}</button>
                <button type="button" :class="{ on: view === 'script' }" :aria-pressed="view === 'script'" :title="t('board.bar.scriptTitle')" @click="P.view = 'script'"><Icon name="text" :size="15" />{{ t('board.bar.script') }}</button>
                <button v-if="p.clip" type="button" :class="{ on: view === 'clip' }" :aria-pressed="view === 'clip'" :title="t('board.skel.viewTitle')" @click="P.view = 'clip'"><Icon name="music" :size="14" />{{ t('board.skel.view') }}</button>
                <router-link :to="`/p/${P.proj!.id}/graph`" :title="t('board.bar.graphTitle')"><Icon name="arrange" :size="15" />{{ t('board.bar.graph') }}</router-link>
              </nav></div>
            <BoardGrid v-if="view === 'grid'" :p="p" @open="openDetail" @add="addScene" />
            <BoardFrame v-else-if="view === 'frame'" :p="p" :s="scene" @open="openDetail()" />
            <ClipSkeleton v-else-if="view === 'clip'" :p="p" />
            <BoardScript v-else :p="p" :busy="!!job" :english="english" :unlocked="unlocked"
              @open="openDetail" @add="addScene" @rewrite="rewriteUnlocked" @translate="rewrite('ru')" @move="move" />
          </main>
        </div>
        <BoardTrack :p="p" :mini="view === 'grid'" @open="openDetail" />
      </template>
    </template>

    <!-- 2-6: the other steps, each its screen as before -->
    <div v-else class="pv-panel" role="tabpanel" :aria-label="panelHead">
      <div class="pv-ph"><div class="pv-pht"><span class="pv-step">{{ stepOf }}</span><h2>{{ panelHead }}</h2><span class="muted">{{ t(`flow.v.ph.${P.tab}`) }}</span></div></div>
      <p v-if="!p" class="muted">{{ t('board.noBoard') }}</p>
      <template v-else-if="P.tab === 'cast'">
        <LookCard v-if="!p.manual" :p="p" no-frames />
        <p v-else class="muted">{{ t('flow.v.nobody') }}</p></template>
      <template v-else-if="P.tab === 'places'">
        <PlacesCard v-if="!p.manual" :p="p" />
        <p v-else class="muted">{{ t('flow.v.noPlaces') }}</p></template>
      <FramesPanel v-else-if="P.tab === 'frames'" :p="p" @scene="toScene" />
      <div v-else-if="P.tab === 'shoot'" class="pv-shoot">
        <ShootPanel class="pv-shoot-set" :p="p" in-flow />
        <ShotsPanel :p="p" />
      </div>
      <FinalPanel v-else :p="p" />
    </div>
  </div>

  <!-- a scene big in a window over the board: ⤢ on a card, Space -->
  <ScenePeek v-if="loaded && p && !detail" @open="openDetail" />
  <FlowCostAsk />
  <LeftAsk />
</template>
