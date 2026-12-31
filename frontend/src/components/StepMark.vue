<script setup lang="ts">
// One of the six steps as a tile: the tile is the frame, the step's mark is inside it
// (lib/icons.ts mark-*), in the step's colour (lib/flow.ts STEP_COLOR, the same as its nodes on the canvas) once its
// turn has come. The states are lib/flow.ts MarkState; `stop` adds the small pause badge of a step the studio stops
// at. The home's plan line and the ribbon (FlowRibbon.vue, the home's and the video screen's) both draw it. With a
// `label` it is an image with that name for a screen reader, else it is decoration beside its own words.
import Icon from './Icon.vue'
import { FLOW_MARK, STEP_COLOR, type FlowStep, type MarkState } from '../lib/flow'

withDefaults(defineProps<{ step: FlowStep; state?: MarkState; stop?: boolean; label?: string }>(), { state: 'wait', stop: false, label: '' })
</script>

<template>
  <span class="sm" :class="[`sm-${state}`, { 'sm-stop': stop }]" :style="{ '--c': STEP_COLOR[step] }" :role="label ? 'img' : undefined"
    :aria-label="label || undefined" :aria-hidden="label ? undefined : 'true'" :title="label || undefined"><Icon :name="FLOW_MARK[step]" :size="19" /></span>
</template>

<style>
/* the tile: 40×31, the frame of the step; grey until the step's turn comes. --sm-bg: what the tile stands on (the
   badges' ring), set by a container that is not the page */
@property --sm-a { syntax: "<angle>"; inherits: false; initial-value: 0deg; }
.sm { --sm-bg: var(--bg); position: relative; display: inline-grid; place-items: center; flex: none; box-sizing: border-box; width: 40px; height: 31px;
  border-radius: 9px; border: 1.5px solid var(--rule-2); color: var(--c); }
.sm > svg { position: relative; width: 19px; height: 19px; }
.sm-wait, .sm-off { color: var(--muted); }
.sm-next { border-color: var(--c); }
.sm-ask { border-color: var(--c); animation: sm-pulse 1.6s infinite; }
.sm-done, .sm-stale { border-color: transparent; background: color-mix(in srgb, var(--c) 20%, transparent); }
/* going on: a ring of the step's colour turns around the tile (the inside stays clear: a mask, not a painted centre) */
.sm-run { border-color: transparent; }
.sm-run::before { content: ""; position: absolute; inset: -1.5px; padding: 2px; border-radius: 9px; background: conic-gradient(from var(--sm-a), var(--c) 62%, var(--rule-2) 0);
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0); -webkit-mask-composite: xor;
  mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0); mask-composite: exclude;
  animation: sm-turn 1.8s linear infinite; }
/* nothing to do in this video: dashed, dimmed and struck */
.sm-off { opacity: .55; border-style: dashed; }
.sm-off::before { content: ""; position: absolute; left: 6px; right: 6px; top: 50%; height: 1.5px; margin-top: -.75px; background: var(--muted); transform: rotate(-30deg); }
/* the badges at the bottom right: a pause (the studio stops here), a check (done), «!» (out of date) */
.sm-stop::after, .sm-done::after, .sm-stale::after { content: ""; position: absolute; right: -4px; bottom: -4px; display: grid; place-items: center; width: 13px; height: 13px; border-radius: 50%;
  box-shadow: 0 0 0 2px var(--sm-bg); }
.sm-stop::after { background: var(--accent) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none' stroke='%23fff' stroke-width='1.8' stroke-linecap='round'%3E%3Cpath d='M4.6 3.6v4.8M7.4 3.6v4.8'/%3E%3C/svg%3E") center/11px no-repeat; }
.sm-done::after { background: var(--c) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none' stroke='%2314141b' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M3 6.2l2 2 4-4.4'/%3E%3C/svg%3E") center/11px no-repeat; }
.sm-stale::after { content: "!"; background: var(--warn); color: #2a2100; font: 800 9.5px/1 var(--ui); }
@keyframes sm-turn { to { --sm-a: 360deg; } }
@keyframes sm-pulse { 0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--c) 60%, transparent); } 70%, 100% { box-shadow: 0 0 0 7px transparent; } }
@media (prefers-reduced-motion: reduce) { .sm-run::before, .sm-ask { animation: none; } }
</style>
