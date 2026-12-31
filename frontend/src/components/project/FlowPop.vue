<script setup lang="ts">
// A small popover under the button that opened it: one
// open at a time, fixed to the window so a narrow screen never scrolls sideways, placed above the button when there is
// no room under it; Esc, a click outside or a scroll closes it. `anchor` is the button (null: closed).
import { nextTick, onUnmounted, ref, watch } from 'vue'

const props = defineProps<{ anchor: HTMLElement | null; label: string }>()
const emit = defineEmits<{ close: [] }>()
const box = ref<HTMLElement | null>(null)
const pos = ref<Record<string, string>>({ left: '8px', top: '8px' })

async function place() {
  await nextTick()
  const a = props.anchor, p = box.value
  if (!a || !p) return
  const r = a.getBoundingClientRect(), w = p.offsetWidth, h = p.offsetHeight
  const left = Math.max(8, Math.min(r.left, innerWidth - w - 8))
  // under the button if it fits, else on the side with more room, never taller than that room (it scrolls inside)
  const below = innerHeight - r.bottom - 14, above = r.top - 14
  const down = h <= below || below >= above
  const room = Math.max(120, down ? below : above)
  const top = down ? r.bottom + 6 : Math.max(8, r.top - 6 - Math.min(h, room))
  pos.value = { left: `${left}px`, top: `${top}px`, maxHeight: `${room}px` }
  p.querySelector<HTMLElement>('button, input, [tabindex]')?.focus({ preventScroll: true })
}
function onDown(e: MouseEvent) {
  const t = e.target as Node
  if (box.value?.contains(t) || props.anchor?.contains(t)) return
  emit('close')
}
const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { emit('close'); props.anchor?.focus() } }
const onScroll = (e: Event) => { if (!box.value?.contains(e.target as Node)) emit('close') }
function listen(on: boolean) {
  const f = on ? addEventListener : removeEventListener
  f('mousedown', onDown as EventListener, true)
  f('keydown', onKey as EventListener)
  f('scroll', onScroll, true)
  f('resize', onScroll)
}
watch(() => props.anchor, (a, was) => { if (a && !was) listen(true); if (!a && was) listen(false); if (a) place() })
onUnmounted(() => listen(false))
defineExpose({ place })
</script>

<template>
  <Teleport to="body">
    <div v-if="anchor" ref="box" class="pp" role="dialog" :aria-label="label" :style="pos"><slot /></div>
  </Teleport>
</template>
