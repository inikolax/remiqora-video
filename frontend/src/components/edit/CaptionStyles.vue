<script setup lang="ts">
// The panel's tab «Слова»: the selected line (its text, times, cut / join / remove), the words from the song, the six
// looks - each shown on the frame under the playhead as it will be burnt -, where, how big and what colours, the .srt.
import { computed, onMounted, onUnmounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import { CUE, ED, FRAME, at, fileUrl, flushEdit, tc, touch, type Captions } from '../../lib/edit'
import { CAP, MIN_CUE, SPRITES, addCue, cueAt, cueOf, loadSource, loadStyles, lookOf, mergeCue, need, removeCue, setText, splitCue, spriteKey, srtUrl, takeSource, tokens, trimCue } from '../../lib/captions'
import { api, post } from '../../lib/api'
import { S, banner, onJobEnd } from '../../lib/store'
import { dec } from '../../lib/format'

const { t } = useI18n()
const cap = computed(() => ED.captions)
const cue = computed(() => cueOf(ED.sel))
const has = computed(() => cap.value.items.length > 0)
const num = (x: number) => dec(Math.round(x * 100) / 100)
const failed = (e: unknown) => banner((e as Error).message)

onMounted(() => { loadStyles().catch(failed) })
watch(() => [ED.id, ED.node, ED.view?.width, ED.view?.track?.file, ED.view?.track?.offset, ED.duration], () => { loadSource().catch(failed) }, { immediate: true })
const off = onJobEnd((j) => { if (j.kind === 'lyrics' && j.params?.song === CAP.source?.song) loadSource().catch(failed) })
onUnmounted(off)

// the words of the song are recognised only from this button (a job on the video card)
const recognising = computed(() => S.jobs.some((j) => j.kind === 'lyrics' && j.params?.song === CAP.source?.song && (j.status === 'queued' || j.status === 'running')))
async function recognise() {
  try { S.jobs = [...S.jobs, await post(`/api/songs/${CAP.source!.song}/lyrics`)] } catch (e) { failed(e) }
}
function fromSong() {
  if (has.value && !confirm(t('captions.replaceAsk'))) return
  takeSource()
}
function add() { if (!addCue(t('captions.newLine'))) banner(t(ED.duration < MIN_CUE ? 'captions.noVideo' : 'captions.busyPlace'), 'info') }

function setTime(side: 'start' | 'end', e: Event) {
  const v = parseFloat((e.target as HTMLInputElement).value.replace(',', '.'))
  if (cue.value && !Number.isNaN(v)) { trimCue(cue.value, side, v); touch(150) }
}
const nudge = (side: 'start' | 'end', by: number) => { if (cue.value) { trimCue(cue.value, side, cue.value[side] + by); touch(300) } }
const unsure = computed(() => { const c = cue.value; if (!c?.low) return []; const w = tokens(c.text); return c.low.map((i) => w[i]).filter(Boolean) })
function pick(id: string, start: number) { ED.sel = CUE + id; ED.t = start + 0.01; ED.seekRev++ }

function set<K extends keyof Captions>(k: K, v: Captions[K], ms = 100) { ED.captions[k] = v; touch(ms) }

// ---- the looks on the real frame ----
const sample = computed(() => (cue.value || cueAt(ED.t) || cap.value.items[0])?.text || t('captions.sample'))
const png = computed(() => { const c = ED.clips[at(ED.t).k]; return c?.png ? fileUrl(c.png) : ED.clips.find((x) => x.png) ? fileUrl(ED.clips.find((x) => x.png)!.png) : '' })
const looks = computed(() => (ED.view ? CAP.styles.map((s) => lookOf(sample.value, cap.value.karaoke ? Math.min(1, tokens(sample.value).length - 1) : -1, s.id)) : []))
let wait: ReturnType<typeof setTimeout> | undefined
watch(() => looks.value.map(spriteKey).join(), () => { clearTimeout(wait); wait = setTimeout(() => need(looks.value), 250) }, { immediate: true })
onUnmounted(() => clearTimeout(wait))
const sprite = (i: number) => (looks.value[i] ? SPRITES.get(spriteKey(looks.value[i])) : undefined)
// a tile shows the piece of the frame around the text: as wide as the line, never so narrow that the frame is lost
const band = (i: number) => {
  const v = ED.view!, s = sprite(i)
  const w = Math.min(v.width, Math.max((s?.w || 0) * 1.14, Math.min(v.width, v.height) * 0.8, (s?.h || 0) * 1.3 / 0.46)), h = w * 0.46
  const mid = s ? s.y + s.h / 2 : cap.value.pos === 'top' ? h / 2 : cap.value.pos === 'middle' ? v.height / 2 : v.height - h / 2
  return `${(v.width - w) / 2} ${Math.max(0, Math.min(v.height - h, mid - h / 2))} ${w} ${h}`
}

const POS = ['top', 'middle', 'bottom'] as const
const COLORS = ['#ffffff', '#fff3dc', '#ffe100', '#101014']
const ACCENTS = ['#ffe100', '#c6ff3d', '#6ee7ff', '#ff4fd8', '#ff8a3d']
const now = computed(() => CAP.styles.find((s) => s.id === cap.value.style))
const missing = computed(() => now.value?.missing)
const hdr = computed(() => !!CAP.source?.hdr)
const timed = computed(() => cap.value.items.some((c) => c.t))
async function srt() {
  await flushEdit()
  try {
    const r = await fetch(srtUrl())
    if (!r.ok) { await api(srtUrl()); return }
    const name = /filename\*=UTF-8''([^;]+)/.exec(r.headers.get('content-disposition') || '')?.[1]
    const a = document.createElement('a')
    a.href = URL.createObjectURL(await r.blob())
    a.download = name ? decodeURIComponent(name) : 'captions.srt'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  } catch (e) { failed(e) }
}
</script>

<template>
  <div class="stack ei ec">
    <div class="sec-head"><span class="ei-title"><Icon name="pen" />{{ t('captions.title') }}</span>
      <HelpQ id="edit" :title="t('captions.title')" :text="t('captions.help')" /></div>
    <label class="check-row"><input type="checkbox" :checked="cap.on" :disabled="!has" @change="set('on', ($event.target as HTMLInputElement).checked)">{{ t('captions.burn') }}</label>
    <div v-if="CAP.problem" class="warn-line"><Icon name="warn" :size="14" /><span>{{ CAP.problem }}</span></div>
    <div v-if="CAP.error" class="warn-line"><Icon name="warn" :size="14" /><span>{{ t('captions.previewFailed', { e: CAP.error }) }}</span></div>
    <div v-if="cap.on && hdr" class="warn-line"><Icon name="warn" :size="14" /><span>{{ t('captions.hdr') }}</span></div>

    <!-- the selected line -->
    <section v-if="cue" class="ec-cue" :aria-label="t('captions.line')">
      <div class="sec-head"><span class="lbl">{{ t('captions.line') }}</span>
        <button type="button" class="ghost" :aria-label="t('edit.unselect')" @click="ED.sel = null"><Icon name="close" /></button></div>
      <textarea class="field-in" rows="2" maxlength="300" :value="cue.text" :aria-label="t('captions.text')" @change="setText(cue, ($event.target as HTMLTextAreaElement).value)" />
      <p v-if="unsure.length" class="ec-unsure">{{ t('captions.unsure') }} <mark v-for="(w, i) in unsure" :key="i">{{ w }}</mark></p>
      <div class="ei-trims">
        <label v-for="side in (['start', 'end'] as const)" :key="side" class="stack"><span class="lbl">{{ t(`captions.${side}`) }}</span>
          <div class="ei-num"><button type="button" class="ghost" :aria-label="t('edit.frameEarlier')" @click="nudge(side, -FRAME)">‹</button>
            <input class="field-in" :value="num(cue[side])" inputmode="decimal" :aria-label="t(`captions.${side}`)" @change="setTime(side, $event)">
            <button type="button" class="ghost" :aria-label="t('edit.frameLater')" @click="nudge(side, FRAME)">›</button></div></label>
      </div>
      <div class="ei-acts">
        <button type="button" class="btn" :title="t('captions.splitTitle')" @click="splitCue(cue) || banner(t('captions.cantSplit'), 'info')"><Icon name="cut" />{{ t('captions.split') }}</button>
        <button type="button" class="btn" :disabled="cap.items.indexOf(cue) === cap.items.length - 1" @click="mergeCue(cue)"><Icon name="splice" />{{ t('captions.merge') }}</button>
        <button type="button" class="btn danger" @click="removeCue(cue)"><Icon name="trash" />{{ t('edit.remove') }}</button>
      </div>
    </section>

    <!-- where the words come from -->
    <section class="ec-src">
      <p v-if="!has" class="muted small">{{ t('captions.empty') }}</p>
      <p v-if="CAP.source?.reason" class="muted small">{{ t(`captions.no.${CAP.source.reason}`) }}</p>
      <div class="ei-acts">
        <button v-if="CAP.source?.items.length" type="button" class="btn" :class="{ primary: !has }" :title="CAP.source.name || ''" @click="fromSong">
          <Icon name="music" />{{ has ? t('captions.fromSongAgain') : t('captions.fromSong', CAP.source.items.length) }}</button>
        <button v-if="CAP.source?.reason === 'no_words'" type="button" class="btn" :disabled="recognising" @click="recognise">
          <Icon name="music" />{{ recognising ? t('captions.recognising') : t('captions.recognise') }}</button>
        <button type="button" class="btn" :title="t('captions.addTitle')" @click="add"><Icon name="plus" />{{ t('captions.addHere') }}</button>
      </div>
    </section>

    <!-- the looks -->
    <span class="lbl">{{ t('captions.look') }}</span>
    <div class="ec-styles" role="radiogroup" :aria-label="t('captions.look')">
      <button v-for="(s, i) in CAP.styles" :key="s.id" type="button" role="radio" :aria-checked="cap.style === s.id" :class="{ on: cap.style === s.id }" @click="set('style', s.id)">
        <svg v-if="ED.view" :viewBox="band(i)" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
          <rect x="0" y="0" :width="ED.view.width" :height="ED.view.height" fill="#3a3a40" />
          <image v-if="png" x="0" y="0" :width="ED.view.width" :height="ED.view.height" :href="png" preserveAspectRatio="xMidYMid slice" />
          <image v-if="sprite(i)" :x="sprite(i)!.x" :y="sprite(i)!.y" :width="sprite(i)!.w" :height="sprite(i)!.h" :href="sprite(i)!.url" />
        </svg>
        <span>{{ t(`captions.style.${s.id}`) }}</span>
      </button>
    </div>
    <div v-if="missing" class="warn-line"><Icon name="warn" :size="14" /><span>{{ t('captions.fontMissing', { font: now!.font }) }}</span></div>

    <span class="lbl">{{ t('captions.where') }}</span>
    <div class="seg ec-pos"><button v-for="p in POS" :key="p" type="button" :class="{ on: cap.pos === p }" :aria-pressed="cap.pos === p" @click="set('pos', p)">{{ t(`captions.pos.${p}`) }}</button></div>
    <div class="tk"><span>{{ t('captions.size') }}</span>
      <input type="range" min="0.6" max="1.6" step="0.05" :value="cap.size" :aria-label="t('captions.size')" @input="set('size', +($event.target as HTMLInputElement).value, 400)"><b>{{ Math.round(cap.size * 100) }}%</b></div>
    <div v-for="row in ([['color', COLORS], ['accent', ACCENTS]] as const)" :key="row[0]" class="ec-colors" role="group" :aria-label="t(`captions.${row[0]}`)">
      <span>{{ t(`captions.${row[0]}`) }}</span>
      <button type="button" class="ec-auto" :class="{ on: !cap[row[0]] }" :aria-pressed="!cap[row[0]]" @click="set(row[0], '')">{{ t('captions.auto') }}</button>
      <button v-for="c in row[1]" :key="c" type="button" class="ec-dot" :class="{ on: cap[row[0]] === c }" :style="{ background: c }" :aria-label="c" :aria-pressed="cap[row[0]] === c" @click="set(row[0], c)" />
      <input type="color" :value="cap[row[0]] || (row[0] === 'color' ? now?.color : now?.accent) || '#ffffff'" :aria-label="t('captions.own')" :title="t('captions.own')" @change="set(row[0], ($event.target as HTMLInputElement).value)">
    </div>
    <label class="check-row"><input type="checkbox" :checked="cap.karaoke" @change="set('karaoke', ($event.target as HTMLInputElement).checked)">{{ t('captions.karaoke') }}</label>
    <p v-if="has && !timed" class="muted small">{{ t('captions.noTimes') }}</p>

    <!-- every line -->
    <template v-if="has">
      <span class="lbl">{{ t('captions.lines', cap.items.length) }}</span>
      <ol class="ec-list">
        <li v-for="c in cap.items" :key="c.id"><button type="button" :class="{ on: ED.sel === CUE + c.id }" @click="pick(c.id, c.start)">
          <time>{{ tc(c.start) }}</time><span>{{ c.text }}</span><i v-if="c.low?.length" :title="t('captions.unsure')" /></button></li>
      </ol>
      <button type="button" class="btn" @click="srt"><Icon name="export" />{{ t('captions.srt') }}</button>
    </template>
  </div>
</template>
