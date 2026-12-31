<script setup lang="ts">
// The photo with a box over it that can be moved and resized (pointer or arrow keys). The box is shares of the picture
// {x, y, w, h} (all 0..1): the server reads four numbers <= 1 as shares (POST /api/actors/{id}/crop).
import { ref } from 'vue'

export interface Box { x: number; y: number; w: number; h: number }
const props = defineProps<{ src: string; alt: string; label: string }>()
const box = defineModel<Box>({ required: true })
const host = ref<HTMLElement | null>(null)
const MIN = 0.08
const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v))

type Mode = 'move' | 'tl' | 'tr' | 'bl' | 'br'
let drag: { mode: Mode; px: number; py: number; start: Box } | null = null
function down(ev: PointerEvent, mode: Mode) {
  ev.preventDefault(); ev.stopPropagation()
  ;(ev.currentTarget as HTMLElement).setPointerCapture(ev.pointerId)
  drag = { mode, px: ev.clientX, py: ev.clientY, start: { ...box.value } }
}
function move(ev: PointerEvent) {
  const r = host.value?.getBoundingClientRect()
  if (!drag || !r?.width || !r.height) return
  const dx = (ev.clientX - drag.px) / r.width, dy = (ev.clientY - drag.py) / r.height, s = drag.start
  if (drag.mode === 'move') {
    box.value = { ...s, x: clamp(s.x + dx, 0, 1 - s.w), y: clamp(s.y + dy, 0, 1 - s.h) }
    return
  }
  let x0 = s.x, y0 = s.y, x1 = s.x + s.w, y1 = s.y + s.h
  if (drag.mode === 'tl' || drag.mode === 'bl') x0 = clamp(s.x + dx, 0, x1 - MIN)
  if (drag.mode === 'tr' || drag.mode === 'br') x1 = clamp(x1 + dx, x0 + MIN, 1)
  if (drag.mode === 'tl' || drag.mode === 'tr') y0 = clamp(s.y + dy, 0, y1 - MIN)
  if (drag.mode === 'bl' || drag.mode === 'br') y1 = clamp(y1 + dy, y0 + MIN, 1)
  box.value = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }
}
const up = () => { drag = null }

// keys: arrows move by 2%, Shift+arrows resize from the bottom right
function key(ev: KeyboardEvent) {
  const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key]
  if (!d) return
  ev.preventDefault()
  const b = box.value, st = 0.02
  box.value = ev.shiftKey
    ? { ...b, w: clamp(b.w + d[0] * st, MIN, 1 - b.x), h: clamp(b.h + d[1] * st, MIN, 1 - b.y) }
    : { ...b, x: clamp(b.x + d[0] * st, 0, 1 - b.w), y: clamp(b.y + d[1] * st, 0, 1 - b.h) }
}
const pct = (v: number) => `${(v * 100).toFixed(2)}%`
</script>

<template>
  <div ref="host" class="ae-crop" @pointermove="move" @pointerup="up" @pointercancel="up">
    <img :src="props.src" :alt="props.alt" draggable="false">
    <div class="ae-box" tabindex="0" role="group" :aria-label="props.label"
      :style="{ left: pct(box.x), top: pct(box.y), width: pct(box.w), height: pct(box.h) }"
      @pointerdown="down($event, 'move')" @keydown="key">
      <i v-for="m in (['tl', 'tr', 'bl', 'br'] as const)" :key="m" :class="m" @pointerdown="down($event, m)" />
    </div>
  </div>
</template>
