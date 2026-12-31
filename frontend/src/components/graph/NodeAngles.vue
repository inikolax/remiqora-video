<script setup lang="ts">
// «6 ракурсов» of a canvas picture («Картинка» drawn, or a «Фото»; app/angles.py): the viewpoints as chips, one FLUX.2
// Klein job; the pictures come back in the job's result and stay on the node (`angles`). One becomes a «Фото» beside it,
// or takes the picture's place in all its links.
import { computed, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import { GE, addNode, fileUrl, flush, link, nodeOf, touch, typeTitle } from '../../lib/graphDoc'
import { S, banner, onJobEnd } from '../../lib/store'
import { post } from '../../lib/api'
import { openZoom } from '../../lib/zoom'
import { ANGLES } from '../../lib/consts'
import type { Job } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ id: string; file: string }>()
const d = computed(() => (nodeOf(props.id)?.data || {}) as Record<string, any>)
const open = ref(false)
const keys = ref<string[]>(Object.keys(ANGLES))
const toggle = (k: string) => { keys.value = keys.value.includes(k) ? keys.value.filter((x) => x !== k) : Object.keys(ANGLES).filter((x) => x === k || keys.value.includes(x)) }
const drawing = computed(() => S.jobs.some((j) => j.kind === 'frame' && j.params?.node === props.id && j.params?.project === GE.id && (j.status === 'running' || j.status === 'queued')))
const offer = computed(() => (d.value.angles || []) as { key: string; file: string }[])
const name = (k: string) => ANGLES[k] || k

async function draw() {
  try {
    await flush()
    S.jobs = [...S.jobs, await post<Job>(`/api/projects/${GE.id}/nodes/angles`, { node: props.id, file: props.file, angles: keys.value })]
  } catch (e) { banner((e as Error).message) }
}
// the result goes on its node even when another node is selected by then
const off = onJobEnd((j) => {
  const r = (j as any).result
  if (j.kind !== 'frame' || !j.params?.angles || j.params?.node !== props.id || j.params?.project !== GE.id || j.status !== 'done' || !r?.node) return
  const x = nodeOf(r.node)
  if (x) { Object.assign(x.data as any, { angles: r.angles, angles_job: j.id }); touch() }
})
onUnmounted(() => off())
// a job that ended while another node was selected: its pictures are taken when this node is shown again
const last = [...S.jobs].filter((j) => j.kind === 'frame' && j.params?.node === props.id && j.params?.project === GE.id && j.status === 'done' && (j as any).result?.angles)
  .sort((a, b) => (b.created || 0) - (a.created || 0))[0]
if (last && d.value.angles_job !== last.id) { Object.assign(d.value, { angles: (last as any).result.angles, angles_job: last.id }); touch() }
function clear() { delete d.value.angles; touch() }
function pick(file: string, key: string, replace: boolean) {
  const src = nodeOf(props.id)!
  const out = GE.edges.filter((e) => e.source === props.id && e.sourceHandle === 'image').map((e) => ({ target: e.target, targetHandle: e.targetHandle }))
  const ph = addNode('photo', src.position.x + 320, src.position.y, { file, title: `${d.value.title || typeTitle(String(d.value.t || 'picture'))} · ${name(key)}` })
  if (replace) {
    GE.edges = GE.edges.filter((e) => !(e.source === props.id && e.sourceHandle === 'image'))
    for (const o of out) link({ source: ph.id, sourceHandle: 'image', target: o.target, targetHandle: o.targetHandle })
  }
  banner(t('board.angles.done'), 'info')
}
</script>

<template>
  <button type="button" class="btn" :aria-expanded="open" :title="t('board.angles.btnTitle')" @click="open = !open"><Icon name="retake" />{{ t('board.angles.btn') }}</button>
  <div v-if="open || offer.length" class="stack angle-box">
    <span class="lbl">{{ t('board.angles.lbl') }} <HelpQ id="inspector" term="6 ракурсов" /> <small>{{ t('board.angles.sub') }}</small></span>
    <div class="angle-keys" role="group" :aria-label="t('board.angles.lbl')">
      <button v-for="(v, k) in ANGLES" :key="k" type="button" class="chip" :class="{ on: keys.includes(k) }" :aria-pressed="keys.includes(k)" @click="toggle(k)">{{ v }}</button></div>
    <div class="ni-row"><button type="button" class="btn" :disabled="drawing || keys.length < 2" :title="keys.length < 2 ? t('board.angles.pickTwo') : t('board.angles.btnTitle')" @click="draw"><Icon name="spark" />{{ drawing ? t('board.angles.drawing') : t('board.angles.draw', { n: keys.length }) }}</button>
      <button v-if="offer.length" type="button" class="ghost" @click="clear"><Icon name="close" />{{ t('board.angles.clear') }}</button></div>
    <div v-if="offer.length" class="angle-grid">
      <figure v-for="x in offer" :key="x.file" class="angle-pic">
        <img :src="fileUrl(x.file)!" :alt="name(x.key)" @click="openZoom(fileUrl(x.file)!, name(x.key), offer.map((y) => ({ src: fileUrl(y.file)!, label: name(y.key) })))">
        <figcaption>{{ name(x.key) }}</figcaption>
        <div class="angle-acts"><button type="button" class="link-btn" :title="t('board.angles.replaceTitle')" @click="pick(x.file, x.key, true)">{{ t('board.angles.replace') }}</button>
          <button type="button" class="link-btn" :title="t('board.angles.asPhotoTitle')" @click="pick(x.file, x.key, false)">{{ t('board.angles.asPhoto') }}</button></div>
      </figure></div>
  </div>
</template>
