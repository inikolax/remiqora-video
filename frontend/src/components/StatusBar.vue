<script setup lang="ts">
// What the video card does, as a pill in the header (after Remiqora's status strip): the worker's colour, the job in
// first words (the model and what it does), its share and time left, the queue's count; a click opens the details -
// the job in full, the queue, who holds the memory. The two meters are level bars at the button's end (their numbers
// beside them on a wide window, always in the title and the panel). A meter turns amber from 80 % and red from 92 %:
// there a render starts to swap or runs out of memory. The video memory is split by who holds it (the Windows counter
// per process). The job's progress is a line along the header's bottom edge. The click opens the queue panel
// (QueuePanel.vue): the job in full, the line, the recent jobs, the memory.
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import QueuePanel from './QueuePanel.vue'
import { Q, hookQueue } from '../lib/queue'
import { api, post } from '../lib/api'
import { S, banner, jobKindName, pollJobs, pollSystem, projectName, stageKind } from '../lib/store'
import { gb } from '../lib/format'
import { PIC_NAMES, refName, textName } from '../lib/drawers'
import Icon from './Icon.vue'
import type { Job, Mem } from '../lib/types'

const { t } = useI18n()
// who holds the memory: its colour; the name is status.holder.<key>
const HOLDERS: Record<string, string> = { engine: '#7F77DD', llm: '#1D9E75', backend: '#378ADD', other: '#888780' }
const holderName = (k: string) => t(`status.holder.${k}`)
const pctOf = (m: Mem) => Math.min(100, Math.round((m.used / m.total) * 100))
const level = (m: Mem) => (m.used / m.total >= 0.92 ? 'bad' : m.used / m.total >= 0.8 ? 'warn' : '')
const holders = computed(() => (S.sys?.vram_by || []).filter((h) => h.gb >= 0.05).map((h) => ({ ...h, label: holderName(h.key), color: HOLDERS[h.key] })))
const ramRows = computed(() => Object.entries(S.sys?.procs || {}).filter(([, v]) => v) as [string, number][])

const run = computed(() => S.jobs.find((j) => j.status === 'running'))
const queued = computed(() => S.jobs.filter((j) => j.status === 'queued'))
const color = (j?: Job) => (!j ? 'var(--faint)' : ['render', 'scene', 'graph', 'take'].includes(stageKind(j)) ? 'var(--accent)' : 'var(--ok)')
// a rough share of the job done: elapsed against its estimate (the estimate knows the cache and the cold start)
const pct = (j?: Job) => (!j ? null : j.kind === 'scene' && j.phase === 'sampling' && j.steps ? Math.round((100 * j.step) / j.steps)
  : j.estimate ? Math.min(99, Math.round((100 * j.elapsed) / j.estimate)) : null)
const left = (j: Job) => { const s = Math.max(0, Math.round(j.estimate - j.elapsed)); return s >= 60 ? t('status.leftMin', { n: Math.round(s / 60) }) : t('status.leftS', { n: s }) }

// the pill is HTML (the model's name bold): what comes from a job's params or the system - a model's or an LLM's
// name, a stage's message - is escaped, so a name with «<» shows as text and never becomes markup
const ENT: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
const h = (x: unknown) => String(x ?? '').replace(/[&<>"']/g, (c) => ENT[c])
// the same words as plain text (a title, the panel's row)
const plain = (x: string) => x.replace(/<[^>]+>/g, '').replace(/&(amp|lt|gt|quot|#39);/g, (e) => Object.keys(ENT).find((k) => ENT[k] === e) || e)
// cloud mode / own server: the card is the rented one - its words, its memory (/api/system gives it), no RAM of this PC
const cloudy = computed(() => !!S.sys?.where && S.sys.where !== 'local')
// what the card does, in words: the running job, or what still sits in memory
function actText(j: Job | undefined, nq: number) {
  if (!j) {
    const s = S.sys
    const held = s?.llm ? t('status.heldLlm', { name: h(s.llm) }) : s?.engine === 'ready' && (s.engine_ram || 0) > 2 ? t('status.heldEngine', { name: h(s.engine_model || 'H3'), gb: gb(s.engine_ram!) })
      : cloudy.value && s?.engine_model ? t('status.heldCloud', { name: h(s.engine_model) }) : ''
    return nq ? t('status.inQueue', { n: nq }) : `${t(cloudy.value ? 'status.cloudFree' : 'status.gpuFree')}${held ? ' · ' + held : ''}`
  }
  const pr = j.progress || {}
  // phase 10: the model that shoots; phase 11: the scene being shot may have its own
  const who = h((pr.current != null && pr.scenes?.[pr.current]?.model) || j.params?.model || 'H3')
  const step = () => (j.phase === 'sampling' && j.steps ? ` · ${t('status.step', { step: j.step, steps: j.steps })}`
    : j.phase === 'loading' || j.phase === 'starting' ? ` · <span class="warn-t">${t('status.loadingModel')}</span>` : '')
  if (stageKind(j) === 'render') {   // «Песня → клип» at its render stage too
    const stage = ['assembling', 'mixing', 'interpolating', 'upscaling'].includes(pr.stage) ? t(`status.stage.${pr.stage}`) : ''
    if (stage) return `<b>${who}</b> · ${stage}`
    const done = (pr.scenes || []).filter((x: any) => ['done', 'cached'].includes(x.status)).length
    return `<b>${who}</b> · ${t('status.sceneShot', { cur: pr.current != null ? pr.current + 1 : '…', done, all: h(j.params.scenes) })}` + step()
  }
  if (j.kind === 'graph' && pr.stage === 'llm') return `<b>${t('status.writer')}</b> · ${t('status.graphLlm')} · ${Math.round(j.elapsed)} ${t('common.s')}`   // «Сделать ролик»: the script
  if (j.kind === 'graph') {
    const n = Object.values(pr.nodes || {}) as any[], done = n.filter((x) => ['done', 'cached'].includes(x.status)).length
    return `<b>${t('status.graph')}</b> · ${who} · ${t('status.nodesDone', { done, all: n.length })}` + step()
  }
  const secsOf = () => t('status.secs', { n: Math.round(j.elapsed) })
  const k = stageKind(j)   // a clip's writer job draws the places and the frames after the storyboard
  if (k === 'scene') return `<b>${h(j.params?.model_name || 'H3')}</b> · ${t('status.lab')} · ${j.phase === 'sampling' ? t('status.step', { step: j.step, steps: j.steps }) : t('status.preparing')}`
  if (k === 'take') return `<b>${who}</b> · ${t('status.takeOf', { n: h(Number(j.params?.scene ?? 0) + 1) })}` + step()
  if (k === 'voice') return `<b>Demucs</b> · ${t('status.voiceOf', { n: h(Number(j.params?.scene ?? 0) + 1) })} · ${secsOf()}`
  if (k === 'actor_photo') return `<b>${h(pr.drawer || (PIC_NAMES as Record<string, string>)[j.params?.model] || PIC_NAMES.krea2)}</b> · ${t('status.actor')}${pr.message ? ` · ${h(pr.message)}` : ''}${j.phase === 'sampling' && j.steps ? ` · ${t('status.step', { step: j.step, steps: j.steps })}` : ''}`
  if (k === 'actor_sheet' || k === 'actor_tries') return `<b>${h(pr.drawer || refName())}</b> · ${t('status.actor')}${pr.message ? ` · ${h(pr.message)}` : ''}${j.phase === 'sampling' && j.steps ? ` · ${t('status.step', { step: j.step, steps: j.steps })}` : ''}`
  if (k === 'cast_tries') return `<b>${h(pr.drawer || textName())}</b> · ${t('status.castTries')}${pr.message ? ` · ${h(pr.message)}` : ''}${j.phase === 'sampling' && j.steps ? ` · ${t('status.step', { step: j.step, steps: j.steps })}` : ''}`
  if (k === 'draw') return `<b>${h(pr.drawer || textName())}</b> · ${t('status.drawing')}${j.phase === 'sampling' && j.steps ? ` · ${t('status.step', { step: j.step, steps: j.steps })}` : ''}`
  if (k === 'frame' || k === 'unlike') return `<b>${h(pr.drawer || refName())}</b> · ${t('status.frames', { cur: pr.scene != null ? pr.scene + 1 : '…', done: pr.done || 0, all: h(pr.total || j.params?.scenes || '…') })}` + step()
  if (k === 'place') return `<b>${h(pr.drawer || textName())}</b> · ${t('status.places', { done: pr.done || 0, all: h(pr.total || j.params?.places || '…') })}` + step()
  if (k === 'lyrics') return `<b>Whisper</b> · ${t('status.lyrics')} · ${secsOf()}`
  const what = k === 'translate' ? (j.params?.what === 'look' ? t('status.trLook') : t('status.trPrompt')) : j.params?.how === 'ru' ? `${t('status.trScenes')}${j.steps ? ` · ${t('status.stepOf', { step: j.step, steps: j.steps })}` : ''}` : k === 'describe' || j.params?.how === 'describe' ? t('status.describing')
    : k === 'places' ? t('status.gathering') : k === 'write' ? t('status.writing') : k === 'graph-llm' ? t('status.graphLlm') : t('status.rewriting')
  if (j.kind === 'autopilot' && k === 'write' && pr.stage !== 'writing') return `<b>${t('status.writer')}</b> · ${t('status.preparing')} · ${secsOf()}`
  return `<b>${t('status.writer')}</b> · ${what} · ${secsOf()}`
}
// the button's few words: the model and what it does (the rest - the step, the counts - is in the title and the panel);
// while the models load it says so; idle - «GPU свободна» and what still sits in memory
const shortText = computed(() => {
  const j = run.value
  if (!j) {
    if (queued.value.length) return actText(undefined, queued.value.length)
    const s = S.sys
    const held = s?.llm ? t('status.heldLlm', { name: h(s.llm) })
      : (s?.engine === 'ready' && (s.engine_ram || 0) > 2) || (cloudy.value && s?.engine_model) ? t('status.heldShort', { name: h(s!.engine_model || 'H3') }) : ''
    return `${t(cloudy.value ? 'status.cloudIdle' : 'status.gpuIdle')}${held ? ` <span class="act-held">· ${held}</span>` : ''}`
  }
  const parts = actText(j, 0).split(' · ')
  if (j.phase === 'loading' || j.phase === 'starting') return `${parts[0]} · <span class="warn-t">${t('status.loadingModel')}</span>`
  return parts.slice(0, 2).join(' · ')
})
// the memory in a line, for the button's title and label
const memText = computed(() => {
  const s = S.sys, out: string[] = []
  if (s?.ram) out.push(`${t('status.ramShort')} ${gb(s.ram.used)}/${Math.round(s.ram.total)} ${t('common.gb')}`)
  if (s?.vram) out.push(`${t(cloudy.value ? 'status.vramCloud' : 'status.vramShort')} ${gb(s.vram.used)}/${Math.round(s.vram.total)} ${t('common.gb')}`)
  return out.join(' · ')
})
const fullText = computed(() => plain(actText(run.value, queued.value.length)))
const kind = jobKindName
const proj = (j: Job) => j.params?.project as string | undefined

const router = useRouter()
// the notifications and the panel's opening on a new job, once for the page
onMounted(() => hookQueue((to) => router.push(to)))

function stop(j: Job) {
  if (!confirm(stageKind(j) === 'render' ? t('status.confirmStopRender') : t('status.confirmStop'))) return
  post(`/api/jobs/${j.id}/cancel`).then(pollJobs).catch((e) => banner(e.message))
}
async function unload() {
  try { await api('/api/engine/free', { method: 'POST' }); await pollSystem() } catch (e) { banner((e as Error).message) }
}
</script>

<template>
  <div v-if="run" class="jobline" :style="{ '--c': color(run) }"><i :style="{ width: `${pct(run) || 0}%` }" /></div>
  <div class="statusbar">
    <div class="act" :class="{ on: !!run }" :style="{ '--c': color(run) }">
      <button type="button" class="act-btn" :aria-expanded="Q.open" aria-haspopup="dialog" :title="memText ? `${fullText}\n${memText}` : fullText"
        :aria-label="`${t('status.gpuLabel')}: ${fullText}${pct(run) != null ? `, ${pct(run)}%` : ''}${memText ? `. ${memText}` : ''}`" @click.stop="Q.open = !Q.open">
        <i class="act-dot" /><span class="act-text" v-html="shortText" />
        <span v-if="run" class="act-pct"><b v-if="pct(run) != null">{{ pct(run) }}%</b><span v-if="run.estimate > run.elapsed" class="act-left">{{ left(run) }}</span></span>
        <span v-if="queued.length" class="act-q" :title="t('status.inQueue', { n: queued.length })">+{{ queued.length }}</span>
        <!-- the two level meters: the memory of this PC, the video memory (by who holds it) -->
        <span v-if="S.sys?.ram || S.sys?.vram" class="vu" aria-hidden="true">
          <span v-if="S.sys.ram" class="vu-m"><em>{{ t('status.ramShort') }}</em><span class="vu-b"><i :class="level(S.sys.ram)" :style="{ height: `${pctOf(S.sys.ram)}%` }" /></span>
            <b>{{ gb(S.sys.ram.used) }}<small>/{{ Math.round(S.sys.ram.total) }}</small></b></span>
          <span v-if="S.sys.vram" class="vu-m"><em>{{ t(cloudy ? 'status.vramCloud' : 'status.vramShort') }}</em><span class="vu-b">
            <i v-for="x in holders" :key="x.key" :style="{ height: `${Math.min(100, (x.gb / S.sys.vram.total) * 100)}%`, background: x.color }" /><i v-if="!holders.length" :class="level(S.sys.vram)" :style="{ height: `${pctOf(S.sys.vram)}%` }" /></span>
            <b>{{ gb(S.sys.vram.used) }}<small>/{{ Math.round(S.sys.vram.total) }} {{ t('common.gb') }}</small></b></span>
        </span></button>
      <!-- the running job's «Стоп» in sight, not only in the panel (PAID_SERVICES_CLIPS: «кнопку Стоп показывать явно») -->
      <button v-if="run" type="button" class="act-stop" :title="t('status.stopThis', { what: kind(run) })" :aria-label="t('status.stopThis', { what: kind(run) })"
        @click.stop="stop(run)"><Icon name="stop" :size="14" /></button>
      <Teleport to="body"><QueuePanel v-if="Q.open">
        <template #now><div class="act-panel qp-now">
        <template v-if="run">
          <div class="ap-head"><i :style="{ background: color(run) }" /><b>{{ kind(run) }}</b><span v-if="proj(run)">«{{ projectName(proj(run)!) }}»</span></div>
          <div class="ap-row muted"><span>{{ plain(actText(run, 0)) }}</span><span>{{ pct(run) != null ? `${pct(run)}%` : '' }}{{ run.estimate > run.elapsed ? ` · ${left(run)}` : '' }}</span></div>
          <span class="bar big" role="progressbar" :aria-valuenow="pct(run) || 0" aria-valuemin="0" aria-valuemax="100"><i :style="{ width: `${pct(run) || 0}%`, background: color(run) }" /></span>
          <div class="ap-acts"><router-link v-if="proj(run)" class="btn" :to="run.kind.startsWith('graph') ? `/g/${proj(run)}` : `/p/${proj(run)}${stageKind(run) === 'render' ? '/video' : ''}`" @click="Q.open = false">{{ t('status.openVideo') }}</router-link>
            <router-link v-else-if="run.kind === 'scene'" class="btn" to="/lab" @click="Q.open = false">{{ t('status.openLab') }}</router-link>
            <button type="button" class="btn danger" @click="stop(run)">{{ t('common.stop') }}</button></div>
        </template>
        <template v-else>
          <p class="muted">{{ t(cloudy ? 'status.freeTextCloud' : 'status.freeText') }}</p>
          <p v-if="!queued.length && fullText.includes(' · ')">{{ fullText }}</p>
          <div v-if="S.sys?.engine === 'ready' && !queued.length" class="ap-acts"><button type="button" class="btn" :title="t('status.unloadTitle')" @click="unload">{{ t('status.unload') }}</button></div>
        </template>
        </div></template>
        <template #memory><div class="act-panel qp-mem"><span class="lbl">{{ t('status.memory') }}</span>
          <div v-if="S.sys?.ram" class="ap-m"><div class="ap-row"><span class="muted">{{ t('status.ram') }}</span><span><b>{{ gb(S.sys.ram.used) }}</b> / {{ gb(S.sys.ram.total) }} {{ t('common.gb') }} · {{ pctOf(S.sys.ram) }}%</span></div>
            <span class="bar big"><i :class="level(S.sys.ram)" :style="{ width: `${pctOf(S.sys.ram)}%` }" /></span>
            <div v-for="[k, v] in ramRows" :key="k" class="ap-row muted"><span>{{ t('status.holds', { name: holderName(k) }) }}</span><span>{{ gb(v) }} {{ t('common.gb') }}</span></div></div>
          <div v-if="S.sys?.vram" class="ap-m"><div class="ap-row"><span class="muted">{{ S.sys.vram.name || t('status.vram') }}</span><span><b>{{ gb(S.sys.vram.used) }}</b> / {{ gb(S.sys.vram.total) }} {{ t('common.gb') }} · {{ pctOf(S.sys.vram) }}%</span></div>
            <span class="bar big"><i v-for="h in holders" :key="h.key" :style="{ width: `${Math.min(100, (h.gb / S.sys.vram.total) * 100)}%`, background: h.color }" /></span>
            <div v-for="h in holders" :key="h.key" class="ap-row"><span><i class="sw" :style="{ background: h.color }" />{{ h.label }}<small v-if="h.key === 'llm' && S.sys.llm">{{ S.sys.llm }}</small></span><span>{{ gb(h.gb) }} {{ t('common.gb') }}</span></div>
            <div v-if="S.sys.vram.load != null || S.sys.vram.temp != null" class="ap-row muted"><span>{{ S.sys.vram.load != null ? t('status.gpuLoad', { n: S.sys.vram.load }) : '' }}</span><span>{{ S.sys.vram.temp != null ? `${S.sys.vram.temp}°C` : '' }}</span></div></div>
          <div class="ap-row muted"><span><i class="sw" :style="{ background: S.sys?.llm ? 'var(--ok)' : '#5a5a68' }" />{{ S.sys?.llm ? t('status.llmLoaded', { name: S.sys.llm }) : t('status.llmUnloaded') }}</span></div></div>
      </template></QueuePanel></Teleport>
    </div>
  </div>
</template>
