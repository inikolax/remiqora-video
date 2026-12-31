<script setup lang="ts">
// «6 ракурсов» of a scene's first frame (app/angles.py): the viewpoints to draw as chips, one FLUX.2 Klein job, then the
// pictures - each becomes the scene's first frame or a new scene after it. Shown under the first frame in the scene's
// panel (SceneInspector) and in «Сцена подробно» (SceneSentence); `open` is the button's, the offer stays shown.
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import { S, banner } from '../../lib/store'
import { post } from '../../lib/api'
import { P, projectCall } from '../../lib/project'
import { vZoom } from '../../lib/zoom'
import { ANGLES } from '../../lib/consts'
import type { Scene } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ s: Scene; open: boolean }>()
const pid = computed(() => P.proj?.id || '')
const keys = ref<string[]>(Object.keys(ANGLES))
const toggle = (k: string) => { keys.value = keys.value.includes(k) ? keys.value.filter((x) => x !== k) : Object.keys(ANGLES).filter((x) => x === k || keys.value.includes(x)) }
const drawing = computed(() => S.jobs.some((j) => j.kind === 'frame' && j.params?.angles && (j.status === 'running' || j.status === 'queued') && j.params?.project === pid.value && j.params?.scene === props.s.index))
const offer = computed(() => (props.s.angles || []) as { key: string; file: string }[])
async function draw() {
  try { S.jobs = [...S.jobs, await post(`/api/projects/${pid.value}/scenes/${props.s.index}/angles`, { angles: keys.value })] } catch (e) { banner((e as Error).message) }
}
const pick = (file: string, to: 'start' | 'scene') => projectCall('POST', `/scenes/${props.s.index}/angles/pick`, { file, to })
const url = (f: string) => `/api/projects/${pid.value}/files/${f}`
</script>

<template>
  <div v-if="open || offer.length" class="stack angle-box">
    <span class="lbl">{{ t('board.angles.lbl') }} <HelpQ id="inspector" term="6 ракурсов" /> <small>{{ t('board.angles.sub') }}</small></span>
    <div class="angle-keys" role="group" :aria-label="t('board.angles.lbl')">
      <button v-for="(v, k) in ANGLES" :key="k" type="button" class="chip" :class="{ on: keys.includes(k) }" :aria-pressed="keys.includes(k)" @click="toggle(k)">{{ v }}</button></div>
    <div class="acts"><button type="button" class="btn" :disabled="drawing || keys.length < 2" :title="keys.length < 2 ? t('board.angles.pickTwo') : t('board.angles.btnTitle')" @click="draw"><Icon name="spark" />{{ drawing ? t('board.angles.drawing') : t('board.angles.draw', { n: keys.length }) }}</button>
      <button v-if="offer.length" type="button" class="btn" @click="projectCall('DELETE', `/scenes/${s.index}/angles`)"><Icon name="close" />{{ t('board.angles.clear') }}</button></div>
    <div v-if="offer.length" class="angle-grid">
      <figure v-for="x in offer" :key="x.file" class="angle-pic">
        <img v-zoom :src="url(x.file)" :alt="ANGLES[x.key] || x.key">
        <figcaption>{{ ANGLES[x.key] || x.key }}</figcaption>
        <div class="angle-acts"><button type="button" class="link" :title="t('board.angles.asStartTitle')" @click="pick(x.file, 'start')">{{ t('board.angles.asStart') }}</button>
          <button type="button" class="link" :title="t('board.angles.asSceneTitle')" @click="pick(x.file, 'scene')">{{ t('board.angles.asScene') }}</button></div>
      </figure></div>
  </div>
</template>
