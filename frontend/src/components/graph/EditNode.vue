<script setup lang="ts">
// A node of a graph project. The header: a tile in the colour of who does the work, the state's dot, the title, what runs
// it (GPU / LLM / CPU / ввод), «Запустить». Then its ports from the server's types, one labelled row each (inputs left,
// outputs right, coloured and iconed by data type), then what it holds - its picture in «Превью», one line in
// «Компактно» (lib/canvasView.ts) - and its state, the live job's, else the server's.
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Handle, Position, useVueFlow } from '@vue-flow/core'
import Icon from '../Icon.vue'
import { ENGINE_NAME, GE, ICON, PORTS_OPEN, canLink, portRows, MAKES, PORT_COLOR, PORT_LABEL, PORT_NAME, WHO_COLOR, WHO_NAME, expand, fileUrl, inputsOf, live, nodeOf, graphPics, refLoraOf, runLlm, runTo, secondsOf, tOf, typeTitle } from '../../lib/graphDoc'
import { CANVAS, PORT_ICON, RUNS_ON } from '../../lib/canvasView'
import { openZoom } from '../../lib/zoom'
import { outLabel } from '../../lib/project'
import { KIND_ICON } from '../../lib/consts'
import { nextStep } from '../../lib/nodeHelp'
import { dec, mins, mmss } from '../../lib/format'
import { S, hintedLora } from '../../lib/store'
import { lookName } from '../../lib/looks'
import { screenplayStats } from '../../lib/screenplay'
import { useResize } from './resize'
import { emptyInput } from '../../lib/tplAttach'
import { nodeStep } from '../../lib/flow'
import WriterThinking from '../WriterThinking.vue'
import RoleSelect from './RoleSelect.vue'

const props = defineProps<{ id: string; data: Record<string, any>; selected?: boolean }>()
const { t: tx } = useI18n()
const t = computed(() => props.data.t as string)
const rsz = useResize(() => props.id)
const compact = computed(() => CANVAS.view === 'compact')
// the tile's own size (dragged by its corner): with a height the body fills it instead of its usual few lines; «Компактно»
// keeps the width only
const tall = computed(() => !!props.data.h && !compact.value)
const sized = computed(() => ({ width: props.data.w ? `${props.data.w}px` : undefined, height: tall.value ? `${props.data.h}px` : undefined }))
const spec = computed(() => GE.types[t.value])
// its ports in rows (graphDoc.portRows, PORT_Y: «Упорядочить» lines the links up by the same rows): row k holds the k-th
// shown input on the left and the k-th output on the right, each dot on its row. Unlinked optional inputs fold into one
// row «+ ещё N входов» after the shown ones; while a link is dragged from an output, the inputs it may drop on show
// (marked), and fold back when it is dropped
const { connectionStartHandle, connectionClickStartHandle } = useVueFlow()
function reveal(p: string) {
  const h = connectionStartHandle.value || connectionClickStartHandle.value
  return !!h && h.type === 'source' && !!h.id && canLink({ source: h.nodeId, sourceHandle: h.id, target: props.id, targetHandle: p })
}
const ports = computed(() => portRows(props.id, t.value, props.data, reveal))
const plain = computed(() => portRows(props.id, t.value, props.data))   // without the drag: which shown inputs are revealed
const ins = computed(() => ports.value.ins)
const outs = computed(() => ports.value.outs)
const revealed = computed(() => { const keep = new Set(plain.value.ins.map(([p]) => p)); return new Set(ins.value.filter(([p]) => !keep.has(p)).map(([p]) => p)) })
const moreRow = computed(() => ports.value.hidden > 0 || ports.value.open)
const rows = computed(() => Math.max(ins.value.length + (moreRow.value ? 1 : 0), outs.value.length))
// the row moves (below the opened inputs, or back): the keyboard's focus follows it
const root = ref<HTMLElement | null>(null)
function toggleMore() {
  if (PORTS_OPEN.has(props.id)) PORTS_OPEN.delete(props.id)
  else PORTS_OPEN.add(props.id)
  nextTick(() => root.value?.querySelector<HTMLElement>('.ge-more')?.focus())
}
// how many links a «несколько» input holds: the number beside its label
const feeds = computed(() => {
  const multi = new Set(ins.value.filter(([, s]) => s.multi).map(([p]) => p)), out: Record<string, number> = {}
  if (multi.size) for (const e of GE.edges) if (e.target === props.id && multi.has(e.targetHandle || '')) out[e.targetHandle!] = (out[e.targetHandle!] || 0) + 1
  return out
})
const st = computed(() => GE.state?.nodes[props.id])
const job = computed(() => live())
const row = computed(() => job.value?.progress?.nodes?.[props.id] as Record<string, any> | undefined)
const title = computed(() => props.data.title || typeTitle(t.value))
// what runs it: a badge in the header (GPU / LLM / CPU / ввод), who exactly in its tooltip
const runsOn = computed(() => RUNS_ON[spec.value?.who || ''] || '')
// «Запустить» on the card: the same action as the node panel's - make up to this node, or let the writer write
const WRITERS = ['writer', 'clip_writer', 'pool_writer', 'screenplay']
const runnable = computed(() => MAKES.includes(t.value) || WRITERS.includes(t.value))
const runReady = computed(() => {
  if (job.value) return false
  if (t.value === 'clip_writer' || t.value === 'pool_writer') return inputsOf(props.id, 'song').length > 0
  if (t.value === 'screenplay') return inputsOf(props.id, 'idea').length > 0
  return true
})
const runTitle = computed(() => tx(t.value === 'scene' ? 'nodesPanel.shootTo' : t.value === 'picture' ? 'nodesPanel.draw' : WRITERS.includes(t.value) ? 'nodesPanel.write' : 'nodesPanel.makeTo'))
function run() {
  if (!runReady.value) return
  if (WRITERS.includes(t.value)) runLlm([props.id])
  else runTo([props.id])
}
// the step of the six this node belongs to (lib/flow.ts NODE_STEP): a small label in the header, coloured as the step
const step = computed(() => nodeStep(t.value, props.data))
const img = computed(() => {
  const s = st.value
  if (t.value === 'hero' && inputsOf(props.id, 'photo').length) return s?.state === 'ready' ? fileUrl(s.file) : null   // the picture wired into «фото»
  if (t.value === 'hero' && props.data.actor) {   // an actor's picture: the one the server says it has (face, else look reference, else photo); ?v= changes when it is redrawn
    const a = s?.actor
    return a?.image ? `/api/actors/${props.data.actor}/image/${a.image}?v=${a.v || 0}` : null
  }
  if (t.value === 'item') return s?.item?.image || null
  if (t.value === 'photo' || t.value === 'hero') return fileUrl(props.data.file || props.data.photo)
  if (t.value === 'footage') return fileUrl(s?.state === 'ready' ? s.png : props.data.poster)
  if (t.value === 'scene' || t.value === 'v2v' || t.value === 'facefix') return s?.state === 'ready' ? fileUrl(s.png) : null
  if (t.value === 'frame' || t.value === 'picture') return s?.state === 'ready' ? fileUrl(s.file) : null
  return null
})

// the state in words, the job's first
const status = computed(() => {
  const r = row.value, s = st.value, j = job.value
  if (r) {
    if (r.status === 'running') {
      const step = j && j.phase === 'sampling' && j.steps ? tx('nodes.card.step', { a: j.step, b: j.steps }) : j?.phase === 'loading' ? tx('nodes.card.loading') : ''
      return { cls: 'now', text: (t.value === 'writer' || t.value === 'clip_writer' || t.value === 'pool_writer' || t.value === 'screenplay' ? tx('nodes.card.writing') : t.value === 'hero' ? tx('nodes.card.describing') : tx('nodes.card.going')) + step }
    }
    if (r.status === 'done') return { cls: 'ok', text: r.seconds ? tx('nodes.card.doneS', { s: Math.round(r.seconds) }) : tx('nodes.card.done') }
    if (r.status === 'cached') return { cls: 'ok', text: tx('nodes.card.cached') }
    if (r.status === 'error') return { cls: 'bad', text: r.error || tx('nodes.card.error') }
    if (r.status === 'blocked') return { cls: 'warn', text: tx('nodes.card.blocked') }
    if (r.status === 'skipped') return { cls: 'muted', text: tx('nodes.card.skipped') }
    if (r.status === 'queued') return { cls: 'muted', text: r.estimate ? tx('nodes.card.queuedEst', { t: mins(r.estimate) }) : tx('nodes.card.queued') }
  }
  if (!s) return { cls: 'muted', text: '' }
  const make = tx(t.value === 'scene' ? 'nodes.card.toShoot' : t.value === 'picture' ? 'nodes.card.draw' : t.value === 'v2v' || t.value === 'facefix' ? 'nodes.card.rebuild' : 'nodes.card.build')
  switch (s.state) {
    case 'ready': return { cls: 'ok', text: ['footage', 'scene', 'v2v', 'facefix', 'sound', 'picture', 'frame', 'join', 'montage', 'beat_montage', 'music', 'output'].includes(t.value) ? tx('nodes.card.done') : t.value === 'writer' || t.value === 'clip_writer' || t.value === 'pool_writer' || t.value === 'screenplay' ? tx('nodes.card.written') : '' }
    case 'todo': return { cls: 'todo', text: make }
    case 'wait': return { cls: 'muted', text: t.value === 'scene' ? tx('nodes.card.waitStart') : tx('nodes.card.waitInputs') }
    case 'blocked': return { cls: 'warn', text: tx('nodes.card.inputError') }
    case 'error': return { cls: 'bad', text: s.error || tx('nodes.card.error') }
    case 'stale': return { cls: 'warn', text: t.value === 'writer' || t.value === 'clip_writer' || t.value === 'pool_writer' ? tx('nodes.card.writerStale') : tx('nodes.card.heroStale') }
    case 'empty': return { cls: 'muted', text: t.value === 'footage' ? tx('nodes.card.noVideo') : t.value === 'writer' || t.value === 'clip_writer' || t.value === 'pool_writer' ? tx('nodes.card.writerEmpty') : tx('nodes.card.heroEmpty') }
    default: return { cls: 'muted', text: '' }
  }
})

// the card's warning line: the face drift of a long chain short, anything else (an input the model will not take, no LoRA
// in the wired node, a remake too heavy for 16 GB) as the server says it - its first part, the whole in the tooltip
const cardWarn = computed(() => {
  const w = st.value?.warn || ''
  if (!w) return ''
  return /лицо может уплыть|the face may drift/.test(w.split(' · ')[0]) ? tx('nodes.card.faceDrift') : w.split(' · ')[0]
})

const body = computed(() => {
  const d = props.data
  switch (t.value) {
    case 'prompt': case 'idea': return d.text || ''
    case 'picture': return inputsOf(props.id, 'text').length ? '' : d.prompt || ''
    case 'hero': { const a = d.actor ? st.value?.actor : null; return a ? [a.name, a.look_ru || a.look_en].filter(Boolean).join(String.fromCharCode(10)) : d.ru || d.en || '' }   // an actor's name and look, not the template's old text
    case 'item': { const a = st.value?.item; return a ? [a.name, a.kind_ru].filter(Boolean).join(String.fromCharCode(10)) : d.item ? tx('items.node.gone') : tx('items.node.pick') }
    case 'note': return d.text || ''
    case 'track': return d.name || tx('nodes.card.noFile')
    case 'footage': return !d.file ? tx('nodes.card.noVideo') : [d.name, d.start || d.seconds ? tx('nodes.card.footagePart', { a: dec(d.start || 0), b: d.seconds ? dec((d.start || 0) + +d.seconds) : '…' }) : ''].filter(Boolean).join(' · ')
    case 'lora': return (d.items || []).map((x: any) => `${x.name || x.id} · ${x.strength}`).join('\n') || tx('nodes.card.empty')
    case 'music': return tx('nodes.card.music', { a: Math.round((d.volume ?? 0.9) * 100), b: Math.round((d.scene_volume ?? 0.3) * 100) })
    case 'output': return outLabel({ output: d.output })
    case 'v2v': { const l = S.loras.find((x) => x.id === (d.lora || hintedLora(d.lora_hint)?.id)); return l ? `${l.name}${l.v2v?.out === 'matte' ? tx('nodes.card.noBg') : ''}` : tx('nodes.card.noLora') }
    case 'sound': return d.voice === false ? tx('nodes.card.allSound') : tx('nodes.card.voiceOnly')
    case 'facefix': { const n = st.value?.note; return tx(`nodesPanel.ffModes.${d.mode || 'far'}`) + (n ? (n.faces ? tx('nodes.card.ffFixed', { n: n.fixed }) : tx('nodes.card.ffNone')) : '') }
    case 'frame': return d.at === 'last' || d.at == null || d.at === '' ? tx('nodes.card.lastFrame') : tx('nodes.card.frameAt', { s: dec(d.at) })
    case 'join': return tx('nodes.card.joinN', inputsOf(props.id, 'clips').length)
    case 'montage': { const e = d.edit, n = inputsOf(props.id, 'clips').length; return `${tx('nodes.card.montageN', n)}${d.beats ? tx('nodes.card.beats') : ''}${e ? tx('nodes.card.ownEdit') : tx('nodes.card.asInput')}${st.value?.seconds ? tx('nodes.card.secs', { s: Math.round(st.value.seconds) }) : ''}` }
    case 'song': { const pc = st.value?.piece; return !d.file ? tx('nodes.card.songNone') : `${d.name || ''}${pc ? '\n' + tx('nodes.card.songPiece', { a: mmss(pc[0]), b: mmss(pc[1]), s: Math.round(pc[1] - pc[0]) }) : ''}` }
    case 'series': return d.look && d.look !== 'auto' ? [d.title, tx('screenplay.series.card', { look: lookName(d.look) })].filter(Boolean).join('\n') : d.title || ''
    case 'screenplay': {
      const sp = screenplayStats(String(d.text ?? ''))   // read from the node's current text on every change
      return sp.shots ? tx('screenplay.play.card', { s: sp.scenes, n: sp.shots }) : tx('screenplay.play.cardNew')
    }
    case 'pool_writer': return (d.pool || []).length ? tx('beat.card.pool', { n: d.pool.length }, d.pool.length) : tx('beat.card.poolNew')
    case 'clip_writer': { const p = d.plan; return p ? tx('nodes.card.clipPlan', { title: p.title_ru || tx('nodes.card.storyboard') }, p.scenes.length) : tx('nodes.card.clipNew') }
    case 'writer': { const p = d.plan; return p ? tx('nodes.card.writerPlan', { title: p.title_ru || tx('nodes.card.storyboard') }, p.scenes.length) : tx('nodes.card.writerNew', { s: d.seconds || 15, mood: d.mood || '' }) }
    default: return ''
  }
})
const lines = computed(() => (t.value === 'prompt' ? (props.data.lines || []).filter((l: any) => l.text?.trim()) : []))
// something missing: the card says what (the panel says more)
const need = computed(() => { const x = nextStep(props.id); return x && x.setup && !row.value ? x.text : '' })
// «Заполните это»: an input node with nothing in it and nothing wired into it (a template leaves such for one's own);
// gone as soon as it is filled
const fill = computed(() => emptyInput(t.value, props.data, GE.edges.some((x) => x.target === props.id)))
// a hero's short name for the scene's card: the actor's, else the node's title, else «?»
function heroLabel(id: string): string {
  const n = nodeOf(id), a = GE.state?.nodes[id]?.actor
  const raw = String(a?.name || n?.data?.title || (n ? typeTitle(tOf(n)) : '')).trim()
  return raw.length > 12 ? raw.slice(0, 11) + '…' : raw || '?'
}
const badges = computed(() => {
  if (t.value !== 'scene') return []
  const d = props.data, out: string[] = []
  const takes = d.takes || [], secs = secondsOf(nodeOf(props.id))
  if (secs !== 5) out.push(tx('nodes.card.badgeS', { s: dec(secs) }))
  if (takes.length > 1) out.push(tx('nodes.card.badgeTake', { a: (d.take || 0) + 1, b: takes.length }))
  const start = inputsOf(props.id, 'start')[0], from = start ? nodeOf(start.source) : null
  if (from) out.push(tx(['scene', 'frame'].includes(tOf(from)) ? 'nodes.card.fromFrame' : tOf(from) === 'picture' ? 'nodes.card.fromPicture' : 'nodes.card.fromPhoto'))
  if (inputsOf(props.id, 'end').length) out.push(tx('nodes.card.toFrame'))
  const ref = refLoraOf(props.id)
  if (ref?.v2v) out.push(tx(ref.v2v.reads === 'voice' ? 'nodes.card.byVoice' : 'nodes.card.byClip', { e: ENGINE_NAME[ref.v2v.engine] }))
  else if (inputsOf(props.id, 'faces').length) {
    // who is in the frame, in the edge order = <Picture 1>, <Picture 2>; a model that keeps no face by photo says so (the panel's condition)
    const mid = d.model || GE.proj?.settings.video_model || 'h3', m = S.cfg?.video_models?.find((x) => x.id === mid)
    if (m && !m.refs) out.push(`⚠ ${tx('nodes.card.facesLost', { m: m.name })}`)
    else {
      const who = inputsOf(props.id, 'faces').map((e, i) => `${i + 1} ${heroLabel(e.source)}`)
      out.push(`Ref2VA · ${who.join(' · ')}`)
    }
  }
  if (inputsOf(props.id, 'lora').length && !ref) out.push('LoRA')
  if (d.model) out.push(S.cfg?.video_models?.find((m) => m.id === d.model)?.short || d.model)   // a scene of its own model
  if (d.look && d.look !== 'auto') out.push(`◆ ${tx('looks.lookChip', { name: lookName(d.look) })}`)   // the scene's own look (app/graph.look_text)
  return out
})
</script>

<template>
  <div ref="root" class="ge-node" :class="[`t-${t}`, { sel: selected, now: status.cls === 'now', bad: status.cls === 'bad', sized: tall, compact, fill }]" :style="{ '--h': WHO_COLOR[spec?.who || 'none'], ...sized }">
    <!-- the header: who does the work (the tile's colour), the state's dot, the title, what runs it, «Запустить» -->
    <header class="ge-head">
      <span class="ge-tile"><Icon :name="(t === 'hero' && data.kind ? KIND_ICON[data.kind] : ICON[t]) || 'layers'" :size="14" /></span>
      <i class="ge-dot" :class="`d-${status.cls}`" :title="status.text || undefined" />
      <b :title="title">{{ title }}</b>
      <small v-if="runsOn" class="ge-runs" :class="`r-${runsOn}`" :title="WHO_NAME[spec?.who || ''] || ''">{{ tx(`nodes.card.runs.${runsOn}`) }}</small>
      <span class="grow" />
      <button v-if="compact && img" type="button" class="ge-hbtn nodrag nopan" :aria-label="tx('zoom.open')" :title="tx('zoom.open')" @click.stop="openZoom(img, title, graphPics())" @dblclick.stop><Icon name="expand" :size="13" /></button>
      <!-- «Компактно»: the button is its ▶ only, the title keeps its room -->
      <button v-if="runnable" type="button" class="ge-run nodrag nopan" :disabled="!runReady" :title="`${tx('nodes.card.run')} — ${runTitle}`" :aria-label="`${tx('nodes.card.run')} — ${runTitle}`"
        @click.stop="run" @dblclick.stop><Icon name="play" :size="11" /><span v-if="!compact">{{ tx('nodes.card.run') }}</span></button>
    </header>
    <!-- the ports: one row each, an input on the left and an output on the right, the dot on its row (outside .ge-in, so a sized tile never clips them) -->
    <div v-if="rows" class="ge-ports">
      <div v-for="k in rows" :key="k" class="ge-prow">
        <span v-if="ins[k - 1]" class="ge-port in" :class="{ on: !!feeds[ins[k - 1][0]], rev: revealed.has(ins[k - 1][0]) }" :style="{ '--pc': PORT_COLOR[ins[k - 1][1].type] }"
          :title="`${PORT_LABEL[ins[k - 1][0]] || ins[k - 1][0]} · ${PORT_NAME[ins[k - 1][1].type] || ins[k - 1][1].type}${ins[k - 1][1].multi ? tx('nodes.card.multi') : ''}`">
          <Handle :id="ins[k - 1][0]" type="target" :position="Position.Left" :class="{ multi: ins[k - 1][1].multi }" />
          <Icon :name="PORT_ICON[ins[k - 1][1].type] || 'dot'" :size="11" /><span class="ge-plbl">{{ PORT_LABEL[ins[k - 1][0]] || ins[k - 1][0] }}</span>
          <em v-if="ins[k - 1][1].multi && feeds[ins[k - 1][0]]" class="ge-pn">{{ feeds[ins[k - 1][0]] }}</em>
        </span>
        <!-- the folded inputs: one row that opens them (and folds them back) -->
        <button v-else-if="moreRow && k - 1 === ins.length" type="button" class="ge-more nodrag nopan" :aria-expanded="ports.open"
          :title="ports.open ? tx('nodes.card.portsFold') : tx('nodes.card.portsMoreTitle')" @click.stop="toggleMore" @dblclick.stop>
          {{ ports.open ? tx('nodes.card.portsFold') : tx('nodes.card.portsMore', { n: ports.hidden }, ports.hidden) }}</button>
        <span v-if="outs[k - 1]" class="ge-port out" :style="{ '--pc': PORT_COLOR[outs[k - 1][1]] }" :title="`${PORT_LABEL[outs[k - 1][0]] || outs[k - 1][0]} · ${PORT_NAME[outs[k - 1][1]] || outs[k - 1][1]}`">
          <span class="ge-plbl">{{ PORT_LABEL[outs[k - 1][0]] || outs[k - 1][0] }}</span><Icon :name="PORT_ICON[outs[k - 1][1]] || 'dot'" :size="11" />
          <Handle :id="outs[k - 1][0]" type="source" :position="Position.Right" />
        </span>
      </div>
    </div>
    <div class="ge-in"><!-- what the tile holds -->
    <div v-if="!compact && (img || ['scene', 'v2v', 'facefix', 'picture', 'frame', 'footage'].includes(t))" class="ge-thumb" :class="{ alpha: t === 'v2v' && st?.alpha }">
      <img v-if="img" :src="img" alt="" draggable="false">
      <button v-if="img" type="button" class="ge-zoom nodrag nopan" :aria-label="tx('zoom.open')" :title="tx('zoom.open')" @click.stop="openZoom(img, title, graphPics())" @dblclick.stop><Icon name="expand" :size="13" /></button>
      <span v-else class="none">{{ tx(t === 'scene' ? 'nodes.card.notShot' : t === 'v2v' || t === 'facefix' ? 'nodes.card.notBuilt' : t === 'footage' ? (data.file ? 'nodes.card.notBuilt' : 'nodes.card.noVideo') : t === 'picture' ? 'nodes.card.notDrawn' : 'nodes.card.noFrame') }}</span>
    </div>
    <p v-if="body" class="ge-body">{{ body }}</p>
    <template v-if="!compact"><p v-for="(l, i) in lines.slice(0, 2)" :key="i" class="ge-line"><b>{{ l.who }}:</b> «{{ l.text }}»</p></template>
    <p v-if="(t === 'scene' || t === 'v2v' || t === 'facefix') && st?.warn" class="ge-warn" :title="st.warn"><Icon name="warn" :size="12" /><span class="ge-clamp">{{ cardWarn }}</span></p>
    <p v-if="['lora', 'picture', 'hero'].includes(t) && st?.warn" class="ge-warn" :title="st.warn"><Icon name="warn" :size="12" />{{ st.warn }}</p>
    <p v-if="['footage', 'idea', 'prompt', 'writer', 'clip_writer', 'pool_writer', 'join', 'montage', 'beat_montage', 'music', 'output'].includes(t) && st?.warn" class="ge-warn" :title="st.warn"><Icon name="warn" :size="12" />{{ st.warn }}</p>
    <p v-if="t === 'scene' && st?.frame_look" class="ge-warn" :title="tx('looks.needFrame', { name: lookName(st.frame_look) })"><Icon name="warn" :size="12" />{{ tx('looks.needFrameCard', { name: lookName(st.frame_look) }) }}</p>
    <p v-if="t === 'scene' && st?.checks?.length" class="ge-warn" :title="st.checks.map((x) => tx('nodes.card.checkAt', { name: x.name, at: dec(x.at) })).join('; ')"><Icon name="warn" :size="12" />{{ st.checks[0].name }}{{ st.checks.length > 1 ? tx('nodes.card.andMore', { n: st.checks.length - 1 }) : '' }}</p>
    <div v-if="badges.length" class="ge-badges"><span v-for="b in badges" :key="b">{{ b }}</span></div>
    <RoleSelect v-if="(t === 'scene' || t === 'footage') && data.role" :id="id" compact />
    <!-- «Написать» is the header's «Запустить»; «Развернуть» stays on the card -->
    <div v-if="t === 'screenplay' && !compact" class="ge-acts nodrag nopan">
      <button type="button" class="btn" :disabled="!!job || !(data.text || '').trim()" @click.stop="expand(id)"><Icon name="layers" :size="13" />{{ tx('screenplay.play.expand') }}</button></div>
    <div v-if="t === 'pool_writer' && !compact" class="ge-acts nodrag nopan">
      <button type="button" class="btn" :disabled="!!job || !(data.pool || []).length" @click.stop="expand(id)"><Icon name="layers" :size="13" />{{ tx('nodesPanel.expand') }}</button></div>
    <WriterThinking v-if="!compact && WRITERS.includes(t) && job" class="ge-think" :job="job" :node="id" compact />
    <p v-if="need || fill" class="ge-need" :title="need || tx('tplg.fill')"><Icon name="forward" :size="12" /><span><b v-if="fill" class="ge-fill">{{ tx('tplg.fill') }}</b> {{ need }}</span></p>
    <footer v-if="status.text || step || (t === 'scene' && data.takes?.length)" :class="status.cls">
      <span class="ge-st" :title="status.text || undefined">{{ status.text }}</span>
      <span v-if="t === 'scene' && data.takes?.length" class="seed" :title="tx('nodes.card.seed')">#{{ data.takes[data.take || 0] }}</span>
      <small v-if="step" class="fl-node-step" :data-step="step" :title="tx('flow.nodeStep', { step: tx(`flow.step.${step}`) })">{{ tx(`flow.step.${step}`) }}</small>
    </footer>
    </div>
    <i class="ge-rsz nodrag nopan" :title="tx('nodes.card.resize')" @pointerdown="rsz.start" @dblclick="rsz.reset" />
  </div>
</template>
