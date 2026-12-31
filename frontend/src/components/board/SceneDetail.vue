<script setup lang="ts">
// One scene on the whole page («Сцена подробно»; stage 3 of the creation flow): breadcrumbs
// (the video › Сценарий › Сцена N из M) with the scenes before and after; on the left what was shot - the chosen take
// playing, the takes («дубли», the chosen one goes into the video), the checks the server made after the shot (only
// the real ones: a cut, black, a freeze, a smear, a face unlike the hero, almost no motion - lib/board.ts foundOf);
// on the right the scene as the same sentence as its row in «Сценарий» (SceneSentence.vue). A scene with the user's
// own prompt keeps its own panel (SceneInspector). ← → step to the next scene, Esc goes back to «Сценарий».
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import SceneInspector from './SceneInspector.vue'
import SceneSentence from './SceneSentence.vue'
import ScenePlayer from './ScenePlayer.vue'
import CompareTakes from '../review/CompareTakes.vue'
import { P } from '../../lib/project'
import { calmOf, foundLabel, foundOf, fromOf, isRaw, moreTake, pickTake, problemsOf, takesOf, taking } from '../../lib/board'
import type { Plan, Scene } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ p: Plan; s: Scene }>()
const emit = defineEmits<{ close: [] }>()
const fileUrl = (path: string) => `/api/projects/${P.proj?.id}/files/${path}`
const go = (i: number) => { if (i >= 0 && i < props.p.scenes.length) P.sel = i }
const shooting = computed(taking)
const n = computed(() => props.p.scenes.length)

const takes = computed(() => takesOf(props.s))
const shot = computed(() => takes.value.some((x) => x.cached && x.key))
const next = computed(() => props.p.scenes.filter((x) => fromOf(props.p, x)?.index === props.s.index).map((x) => x.index + 1))
// the checks: the server's own, after the shot; none found on a shot scene - said so, nothing made up
const found = computed(() => foundOf(props.s.index))
const calm = computed(() => calmOf(props.s.index))
const writerNote = computed(() => problemsOf(props.s))
const comparing = ref(false)
const canCompare = computed(() => takes.value.filter((x) => x.cached || x.raw_cached).length > 1)

function onKey(e: KeyboardEvent) {
  if ((e.target as HTMLElement).closest?.('input, textarea, select, [contenteditable]') || e.altKey || e.ctrlKey || e.metaKey) return
  const k = e.key
  if (k === 'Escape') emit('close')
  else if (k === 'ArrowLeft') go(props.s.index - 1)
  else if (k === 'ArrowRight') go(props.s.index + 1)
  else return
  e.preventDefault()
}
onMounted(() => addEventListener('keydown', onKey))
onUnmounted(() => removeEventListener('keydown', onKey))
watch(() => props.s.index, async () => { await nextTick(); scrollTo({ top: 0 }); document.querySelector('.sdx')?.scrollTo({ top: 0 }) })
</script>

<template>
  <div class="sdx">
    <nav class="sdx-crumbs" :aria-label="t('scn.crumbs')">
      <button type="button" class="sdx-c" @click="emit('close')">{{ P.proj?.name || t('scn.video') }}</button><span aria-hidden="true">›</span>
      <button type="button" class="sdx-c" @click="emit('close')">{{ t('flow.step.script') }}</button><span aria-hidden="true">›</span>
      <b>{{ t('scn.nOfM', { n: s.index + 1, m: n }) }}</b>
      <span class="grow" />
      <button type="button" class="btn" :disabled="s.index === 0" :title="t('board.detail.prev')" @click="go(s.index - 1)"><Icon name="back" :size="14" />{{ s.index > 0 ? t('idea.sceneN', { n: s.index }) : '' }}</button>
      <button type="button" class="btn" :disabled="s.index === n - 1" :title="t('board.detail.next')" @click="go(s.index + 1)">{{ s.index < n - 1 ? t('idea.sceneN', { n: s.index + 2 }) : '' }}<Icon name="forward" :size="14" /></button>
    </nav>

    <div class="sdx-two">
      <!-- what was shot -->
      <section class="sdx-left" :aria-label="t('scn.shot')">
        <ScenePlayer :s="s" />
        <div class="sdx-h"><h3>{{ t('board.detail.takes') }}</h3><span>{{ t('scn.takesSub') }}</span>
          <button v-if="canCompare" type="button" class="btn" @click="comparing = true"><Icon name="grid" />{{ t('review.compare') }}</button></div>
        <CompareTakes v-if="comparing" :s="s" open @close="comparing = false" />
        <div class="sdx-takes">
          <button v-for="(tk, i) in takes" :key="tk.seed" type="button" class="sdx-take" :aria-pressed="tk.seed === s.seed" :title="t('board.detail.seed', { seed: tk.seed })" @click="pickTake(s, tk.seed)">
            <img v-if="tk.cached && tk.key" :src="fileUrl(`scenes/${tk.key}.png`)" alt=""><span v-else class="sdx-none">{{ t('board.takes.notShot') }}</span>
            <span class="sdx-tag">{{ t('board.detail.take', { n: i + 1 }) }}{{ tk.seed === s.seed ? ' · ' + t('scn.inVideo') : '' }}</span></button>
          <button type="button" class="sdx-take new" :disabled="shooting" @click="moreTake(s)">{{ shooting ? t('board.takes.taking') : t('scn.moreTake') }}</button>
        </div>
        <p v-if="takes.length > 1 && next.length" class="ss-note">{{ t('board.detail.pickNote') }}</p>
        <div class="sdx-check">
          <template v-if="shot">
            <span v-for="x in found" :key="x.code + x.at" class="warn">{{ foundLabel(x) }}</span>
            <span v-for="x in calm" :key="'c' + x.code" class="muted">{{ foundLabel(x) }}</span>
            <span v-if="!found.length && !calm.length" class="ok">{{ t('scn.checksNone') }}</span>
            <span class="muted">{{ t('scn.checksBy') }}</span>
          </template>
          <span v-else class="muted">{{ t('scn.checksLater') }}</span>
          <span v-if="writerNote" class="warn">{{ t('scn.writerNote', { x: writerNote }) }}</span>
        </div>
      </section>

      <!-- the scene as a sentence, top to bottom -->
      <SceneSentence v-if="!isRaw(s)" :key="`${s.index}-${s.kind}`" :p="p" :s="s" />
      <aside v-else class="sdx-raw"><SceneInspector :key="`${s.index}-raw`" :p="p" :s="s" detail /></aside>
    </div>
  </div>
</template>
