<script setup lang="ts">
// A template's cover in «Витрина холстов»: a still of a real video of its kind (a home idea's poster; `play` - its loop)
// or, without one, the template's graph drawn (lib/tplGallery.ts diagram): nodes as dots in their ribbon step's colour
// on a dotted ground, the links as curves; `big` names the nodes (the hover preview and the detail panel).
import { computed } from 'vue'
import { brokenCovers as broken, coverOf, diagram, tint, type GalleryTpl } from '../../lib/tplGallery'
import { typeTitle } from '../../lib/graphDoc'

const props = defineProps<{ tp: GalleryTpl; big?: boolean; play?: boolean; diagramOnly?: boolean }>()
const media = computed(() => (props.diagramOnly ? null : coverOf(props.tp)))
const still = computed(() => (media.value && !broken.has(media.value.poster) ? media.value : null))
const W = computed(() => (props.big ? 560 : 320)), H = computed(() => (props.big ? 350 : 200))
const pic = computed(() => diagram(props.tp, W.value, H.value, props.big ? 46 : 24))
const glow = computed(() => tint(props.tp))
const uid = `tg${Math.random().toString(36).slice(2, 8)}`
// a node's name under its dot, short: the big pictures only
const name = (type: string, title: string) => { const s = title || typeTitle(type); return s.length > 16 ? s.slice(0, 15) + '…' : s }
</script>

<template>
  <div class="tg-cover" :class="{ big, still: !!still }" :style="{ '--glow': glow }">
    <template v-if="still">
      <img :src="still.poster" alt="" loading="lazy" decoding="async" @error="broken.add(still.poster)">
      <video v-if="play" :src="still.video" autoplay muted loop playsinline preload="auto" @error="($event.target as HTMLVideoElement).remove()" />
    </template>
    <svg v-else :viewBox="pic.view" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      <defs>
        <pattern :id="uid + 'p'" width="14" height="14" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".9" class="tg-grid-dot" /></pattern>
        <filter :id="uid + 'f'" x="-1" y="-1" width="3" height="3"><feGaussianBlur stdDeviation="3" /></filter>
      </defs>
      <rect :width="pic.w" :height="pic.h" :fill="`url(#${uid}p)`" />
      <path v-for="(d, i) in pic.links" :key="'l' + i" :d="d" class="tg-link" />
      <g v-for="d in pic.dots" :key="d.id" class="tg-node">
        <circle :cx="d.x" :cy="d.y" :r="d.r * 1.9" :fill="d.color" :filter="`url(#${uid}f)`" opacity=".45" />
        <circle :cx="d.x" :cy="d.y" :r="d.r" :fill="d.color" />
        <circle v-if="d.type === 'scene'" :cx="d.x" :cy="d.y" :r="d.r * .42" class="tg-hole" />
        <text v-if="big" :x="d.x" :y="d.y + d.r + 14" text-anchor="middle">{{ name(d.type, d.title) }}</text>
      </g>
    </svg>
  </div>
</template>
