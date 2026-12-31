<script setup lang="ts">
// The timeline's lane «Слова», over the clips: a block per line - dragged by its body to move, by its edges to change
// when it comes and goes (never over its neighbours); a click selects it for the panel; arrows move the selected one.
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { CUE, ED, FRAME, snapT, tc, touch, type Cue } from '../../lib/edit'
import { MIN_CUE, addCue, moveCue, trimCue } from '../../lib/captions'
import { banner } from '../../lib/store'

defineProps<{ seek: (e: PointerEvent) => void }>()
const { t } = useI18n()
const x = (s: number) => s * ED.px

function select(c: Cue) {
  ED.sel = CUE + c.id
  if (ED.t < c.start || ED.t >= c.end) { ED.t = c.start + 0.01; ED.seekRev++ }
}
function down(e: PointerEvent, c: Cue) {
  if (e.button !== 0) return
  e.preventDefault()
  e.stopPropagation()
  const edge = (e.target as HTMLElement).dataset.edge as 'start' | 'end' | undefined
  const x0 = e.clientX, v0 = { start: c.start, end: c.end, t: c.t }
  let moved = false
  const move = (ev: PointerEvent) => {
    if (!moved && Math.abs(ev.clientX - x0) < 4) return
    moved = true
    const d = (ev.clientX - x0) / ED.px
    if (edge) trimCue(c, edge, snapT(v0[edge] + d))
    else { c.start = v0.start; c.end = v0.end; moveCue(c, snapT(v0.start + d), v0.t) }
    ED.t = edge === 'end' ? c.end - 0.01 : c.start + 0.01
  }
  const up = () => { removeEventListener('pointermove', move); if (moved) { ED.sel = CUE + c.id; touch(200) } else select(c) }
  addEventListener('pointermove', move)
  addEventListener('pointerup', up, { once: true })
}
function key(e: KeyboardEvent, c: Cue) {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); select(c) }
  else if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && ED.sel === CUE + c.id) {
    e.preventDefault()
    e.stopPropagation()
    moveCue(c, c.start + (e.key === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 0.5 : FRAME))
    touch(300)
  }
}
function add() { if (!addCue(t('captions.newLine'))) banner(t(ED.duration < MIN_CUE ? 'captions.noVideo' : 'captions.busyPlace'), 'info') }
</script>

<template>
  <div class="et-row et-words" :class="{ empty: !ED.captions.items.length, off: !ED.captions.on }">
    <div class="et-head"><Icon name="pen" :size="14" />{{ t('captions.lane') }}</div>
    <div class="et-lane" @pointerdown="seek">
      <div v-for="c in ED.captions.items" :key="c.id" class="et-cue" role="button" tabindex="0" :class="{ sel: ED.sel === CUE + c.id, low: c.low?.length }"
        :style="{ left: `${x(c.start)}px`, width: `${Math.max(8, x(c.end - c.start))}px` }" :title="`${tc(c.start)} · ${c.text}`"
        :aria-label="t('captions.cueLabel', { text: c.text, at: tc(c.start) })" :aria-pressed="ED.sel === CUE + c.id"
        @pointerdown="down($event, c)" @keydown="key($event, c)">
        <span>{{ c.text }}</span>
        <i data-edge="start" class="et-edge l" :title="t('captions.dragStart')" />
        <i data-edge="end" class="et-edge r" :title="t('captions.dragEnd')" />
      </div>
      <button type="button" class="ghost et-add" :style="{ left: `${ED.captions.items.length ? x(Math.max(...ED.captions.items.map((c) => c.end))) + 8 : 8}px` }"
        :title="t('captions.addTitle')" @pointerdown.stop @click="add()"><Icon name="plus" :size="14" />{{ ED.captions.items.length ? t('captions.add') : t('captions.addEmpty') }}</button>
    </div>
  </div>
</template>
