<script setup lang="ts">
// A link on the graph's canvas, drawn as the graph says (GE.lines, «Линии» in the tool bar): «плавные» - a bezier,
// «ступеньки» - right angles with rounded corners, the vertical run in the gap right before the target's column
// (graphArrange's GAP_X), «прямые» - a straight line. Its colour and dash are its data type's (the wrapper's class
// ge-<port type>, styles/graph.css). The selected node's links march in the data's direction (CSS only), the rest dim;
// the node under the mouse lights its links a little.
import { computed } from 'vue'
import { BaseEdge, getBezierPath, getSmoothStepPath, getStraightPath, type EdgeProps } from '@vue-flow/core'
import { GE } from '../../lib/graphDoc'
import { GAP_X } from '../../lib/graphArrange'
import { CANVAS, SEL_LINKED } from '../../lib/canvasView'

const props = defineProps<EdgeProps>()
const RADIUS = 14, OFFSET = 16
const path = computed(() => {
  const p = props
  // a port a pixel or so off the other's height (rounding) is level: a straight run, not a tiny step or wave
  const sy = Math.abs(p.sourceY - p.targetY) < 2 ? p.targetY : p.sourceY
  const at = { sourceX: p.sourceX, sourceY: sy, targetX: p.targetX, targetY: p.targetY, sourcePosition: p.sourcePosition, targetPosition: p.targetPosition }
  const lines = GE.lines || 'smooth'
  if (lines === 'straight') return getStraightPath(at)[0]
  if (lines === 'step') {
    // forward over a gap: turn half a gap before the target (between its column and the one before); else Vue Flow's own
    const fwd = p.targetX - p.sourceX > GAP_X
    return getSmoothStepPath({ ...at, borderRadius: RADIUS, offset: OFFSET, ...(fwd ? { centerX: p.targetX - GAP_X / 2 } : {}) })[0]
  }
  // a softer curve than Vue Flow's default: long links read as arcs, short ones stay almost straight
  return getBezierPath({ ...at, curvature: 0.32 })[0]
})
const touches = (id: string) => !!id && (props.source === id || props.target === id)
// hot: a link of the selected node; warm: of the node under the mouse; dim: any other while a node is selected
const cls = computed(() => {
  const hot = touches(GE.sel || '')
  return { 'ge-hot': hot, 'ge-warm': !hot && touches(CANVAS.hover), 'ge-dim': SEL_LINKED.value && !hot }
})
</script>

<template>
  <g :class="cls"><BaseEdge :id="id" :path="path" :marker-start="markerStart" :marker-end="markerEnd" :style="style" :interaction-width="interactionWidth" /></g>
</template>
