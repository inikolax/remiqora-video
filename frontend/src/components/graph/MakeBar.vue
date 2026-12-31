<script setup lang="ts">
// «Сделать ролик» of the canvas (app/graph_make.py): one press takes the graph to the finished video - the script, its
// scenes, the pictures, the shooting - and stops where the user looks. What is left the server says with the canvas'
// state (GE.state.make), so after a stop, an error or a restart the same button goes on from what is really done.
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { api, post } from '../../lib/api'
import { mins } from '../../lib/format'
import { GE, live, loadState, runMake, runTo, syncRev, tOf, typeTitle } from '../../lib/graphDoc'
import { banner, pollJobs } from '../../lib/store'
import { emptyInput } from '../../lib/tplAttach'

const { t } = useI18n()
const job = computed(() => live())
const mk = computed(() => GE.state?.make)
const step = computed(() => (job.value?.params?.make ? (job.value.progress?.make as string | undefined) : undefined))
const quality = computed(() => GE.proj?.settings.quality || 'draft')
const ask = computed(() => (job.value ? [] : mk.value?.ask || []))
// one question at a time in words: each kind of it with its writers; the button's word - of the only kind, else of all together
const whys = computed(() => (['stale', 'newer', 'apart'] as const).filter((w) => ask.value.some((a) => a.why === w)))
const askLine = computed(() => whys.value.map((w) => t(`graph.make.ask.${w}`, { list: ask.value.filter((a) => a.why === w).map((a) => `«${a.title}»`).join(', ') })).join('. '))
const redoWord = computed(() => t(`graph.make.redo.${whys.value.length === 1 ? whys.value[0] : 'all'}`))
// after a stop, an error or a cancel, while something is left to do
const on = computed(() => !!mk.value?.stopped && !['done', 'none'].includes(mk.value.next))
const label = computed(() => (on.value ? t('graph.make.go') : t('graph.make.make')))
const off = computed(() => !!job.value || GE.sending || !mk.value || !!ask.value.length || ['done', 'none', 'ask'].includes(mk.value.next))
// what the outputs or a writer wait for and the user has not given yet: said instead of promising the next step
const missing = computed(() => {
  const into = new Set(GE.edges.map((e) => e.target)), used = new Set(GE.edges.map((e) => e.source))
  return GE.nodes.filter((n) => used.has(n.id) && tOf(n) !== 'prompt' && emptyInput(tOf(n), n.data as any, into.has(n.id))
    && (tOf(n) === 'idea' || GE.state?.nodes[n.id]?.state === 'error'))
    .map((n) => (n.data as any).title?.trim() || typeTitle(tOf(n)))
})
// the slim line beside the button: what goes on, what to look at, else what the press will do
const line = computed(() => {
  const j = job.value, m = mk.value
  if (j) {
    if (j.status === 'queued') return t('graph.make.queued')
    if (step.value) return t(`graph.make.now.${step.value}`)
    return j.kind === 'graph-llm' ? t('graph.writerWorks') : j.params?.make ? t('graph.make.queued') : t('graph.shooting')
  }
  if (!m) return ''
  if (ask.value.length) return askLine.value
  if (missing.value.length && m.next !== 'done') return t('graph.make.fill', { list: missing.value.slice(0, 4).join(', ') + (missing.value.length > 4 ? '…' : '') })
  // a stop at the script is over once the script is to be written again (a new writer, a new idea)
  if (on.value && !(m.stopped === 'script' && m.next === 'script')) return t(`graph.make.stopped.${m.stopped}`)
  return m.next === 'ask' ? '' : t(`graph.make.next.${m.next}`, { n: m.frames })
})
const look = computed(() => !job.value && (ask.value.length > 0 || (on.value && mk.value?.stopped !== 'cancel')))

async function setStop(k: 'script' | 'frames', v: boolean) {
  try { const m = await api(`/api/projects/${GE.id}/nodes/make`, { method: 'PUT', body: { [k]: v } }); if (GE.state) GE.state.make = m } catch (e) { banner((e as Error).message) }
}
function stopNow() {
  if (confirm(t('graph.make.stopAsk'))) post(`/api/jobs/${job.value!.id}/cancel`).then(pollJobs).catch((e) => banner(e.message))
}
// the job lays scenes out and draws pictures while it goes on: the canvas takes them at each step, not only at the end
watch(() => (job.value?.params?.make ? `${job.value.progress?.make}:${job.value.progress?.rev}` : ''), (v, was) => {
  if (v && was && v !== was) loadState().then(syncRev).catch((e) => banner((e as Error).message))
})
const open = ref(false)
const away = () => { open.value = false }
onMounted(() => document.addEventListener('click', away))
onUnmounted(() => document.removeEventListener('click', away))
</script>

<template>
  <div class="graph-make" @click.stop="open = false">
    <div class="tool-menu gm-btns" @click.stop>
      <button type="button" class="primary gm-go" :disabled="off" :title="t('graph.make.title')" @click="runMake(quality)"><Icon name="play" :size="16" />{{ label }}{{ !job && !off && mk?.seconds ? ` · ~${mins(mk.seconds)}` : '' }}</button>
      <button type="button" class="btn gm-more" :aria-expanded="open" :aria-label="t('graph.make.stops')" :title="t('graph.make.stops')" @click="open = !open"><span aria-hidden="true">▾</span></button>
      <div v-if="open" class="tm-pop gm-pop" role="group" :aria-label="t('graph.make.stops')">
        <span class="tm-hint">{{ t('graph.make.stops') }}</span>
        <label v-for="k in (['script', 'frames'] as const)" :key="k" class="check-row"><input type="checkbox" :checked="mk?.stops[k] !== false" @change="setStop(k, ($event.target as HTMLInputElement).checked)">{{ t(`graph.make.stop.${k}`) }}</label>
        <span class="tm-hint">{{ t('graph.make.stopsHint') }}</span>
        <button type="button" class="tm-node" :disabled="!!job || GE.sending || mk?.next === 'none'" @click="open = false; runTo([], quality)"><span class="tm-tx"><b>{{ t('graph.shootAll') }}</b><small>{{ t('graph.make.allHint') }}</small></span></button>
      </div>
    </div>
    <span class="gm-line" :class="{ look }" role="status"><i v-if="job" class="spin" />{{ line }}</span>
    <template v-if="ask.length">
      <button type="button" class="btn" :disabled="GE.sending" :title="t('graph.make.redoTitle')" @click="runMake(quality, 'redo')">{{ redoWord }}</button>
      <button type="button" class="btn" :disabled="GE.sending" @click="runMake(quality, 'keep')">{{ t('graph.make.keep') }}</button>
    </template>
    <button v-if="job" type="button" class="btn" @click="stopNow"><Icon name="stop" :size="14" />{{ t('graph.make.stopBtn') }}</button>
  </div>
</template>

<style scoped>
.graph-make { position: relative; z-index: 7; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; padding: 5px 10px 5px 6px; border-radius: 10px; background: var(--panel); border: 1px solid var(--rule); }
.gm-btns { display: flex; gap: 2px; }
.gm-go { min-height: 34px; padding: 0 14px; font-size: 14px; border-radius: 8px 3px 3px 8px; white-space: nowrap; }
.gm-more { min-height: 34px; padding: 0 9px; border-radius: 3px 8px 8px 3px; }
.gm-pop { min-width: 290px; gap: 2px; }
.gm-pop .check-row { padding: 7px 10px; }
.gm-pop .tm-hint { padding: 4px 10px; }
.gm-line { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--muted); }
.gm-line.look { color: var(--text); }
.graph-make > .btn { min-height: 32px; font-size: 13px; }
@media (max-width: 640px) { .gm-go, .gm-more, .graph-make > .btn { min-height: 40px; } .gm-pop { min-width: 0; } .gm-line { flex: 1 1 160px; } }
</style>
