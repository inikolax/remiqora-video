<script setup lang="ts">
// The finished video with the platforms' safe zones over it (lib/release.ts SAFE). Its own controls under the frame:
// the browser's would sit inside the bottom zone and be shaded with it. The surround is a neutral grey: a tinted one
// changes how the frame's colours look.
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import { mmss } from '../../lib/format'
import { FRAME, type Platform, type Video, isVertical, zoneOf } from '../../lib/release'

const props = defineProps<{ video: Video }>()
const emit = defineEmits<{ time: [number] }>()
const { t } = useI18n()

const KEY = 'remiqora_video_release'
const saved = (() => { try { return JSON.parse(localStorage.getItem(KEY) || '{}') } catch { return {} } })()
const platform = ref<Platform>(['tiktok', 'reels', 'shorts', 'all'].includes(saved.platform) ? saved.platform : 'all')
const mask = ref<boolean>(saved.mask ?? true)
watch([platform, mask], () => { try { localStorage.setItem(KEY, JSON.stringify({ platform: platform.value, mask: mask.value })) } catch { /* private window */ } })

const el = ref<HTMLVideoElement | null>(null)
const playing = ref(false)
const muted = ref(false)
const at = ref(0)
const vertical = computed(() => isVertical(props.video))
const ratio = computed(() => (props.video.width && props.video.height ? props.video.width / props.video.height : 9 / 16))
const zone = computed(() => zoneOf(platform.value))
const pct = (px: number, side: number) => `${(px / side) * 100}%`
const safe = computed(() => ({ top: pct(zone.value.top, FRAME.h), bottom: pct(zone.value.bottom, FRAME.h), left: pct(zone.value.left, FRAME.w), right: pct(zone.value.right, FRAME.w) }))

function toggle() { const v = el.value; if (!v) return; if (v.paused) v.play().catch(() => {}); else v.pause() }
function seek(s: number) {
  const v = el.value
  if (!v) return
  v.pause()
  v.currentTime = Math.max(0, Math.min(s, props.video.seconds))
  at.value = v.currentTime
  emit('time', at.value)
}
function tick() { if (el.value) { at.value = el.value.currentTime; emit('time', at.value) } }
watch(() => props.video.url, () => { at.value = 0; playing.value = false })
defineExpose({ seek, el })
</script>

<template>
  <div class="rp">
    <div v-if="vertical" class="rp-where">
      <span class="lbl" id="rp-where">{{ t('release.player.where') }}</span>
      <div class="seg rp-seg" role="group" aria-labelledby="rp-where">
        <button v-for="p in (['tiktok', 'reels', 'shorts', 'all'] as const)" :key="p" type="button" :class="{ on: platform === p }" :aria-pressed="platform === p" @click="platform = p; mask = true">{{ t(`release.player.${p}`) }}</button>
      </div>
    </div>
    <div class="rp-stage">
      <div class="rp-frame" :style="{ '--r': ratio, aspectRatio: String(ratio) }">
        <video ref="el" :src="video.url" playsinline preload="auto" :aria-label="t('release.player.label')" @click="toggle" @play="playing = true" @pause="playing = false" @timeupdate="tick" @seeked="tick" @volumechange="muted = !!el?.muted" />
        <div v-if="mask && vertical" class="rp-mask" aria-hidden="true">
          <div class="rp-shade rp-top" :style="{ height: safe.top }"><span>{{ t('release.player.zTop') }}</span></div>
          <div class="rp-shade rp-bottom" :style="{ height: safe.bottom }"><span>{{ t('release.player.zBottom') }}</span></div>
          <div class="rp-shade rp-left" :style="{ top: safe.top, bottom: safe.bottom, width: safe.left }" />
          <div class="rp-shade rp-right" :style="{ top: safe.top, bottom: safe.bottom, width: safe.right }"><span>{{ t('release.player.zRight') }}</span></div>
          <div class="rp-safe" :style="safe" />
        </div>
      </div>
    </div>
    <div class="rp-bar">
      <button type="button" class="ghost rp-play" :aria-label="t(playing ? 'release.player.pause' : 'release.player.play')" @click="toggle"><Icon :name="playing ? 'pause' : 'play'" :size="20" /></button>
      <input type="range" min="0" :max="video.seconds" step="0.04" :value="at" :aria-label="t('release.player.seek')" :aria-valuetext="mmss(at)" @input="seek(+($event.target as HTMLInputElement).value)">
      <span class="rp-time">{{ mmss(at) }} / {{ mmss(video.seconds) }}</span>
      <button type="button" class="ghost" :aria-pressed="muted" :aria-label="t(muted ? 'release.player.unmute' : 'release.player.mute')" @click="el && (el.muted = !el.muted)"><Icon name="volume" :size="18" :cls="muted ? 'rp-off' : ''" /></button>
    </div>
    <template v-if="vertical">
      <label class="check-row rp-check"><input v-model="mask" type="checkbox">{{ t('release.player.mask') }} <HelpQ id="video" :title="t('release.q.zones.t')" :text="t('release.q.zones.d')" /></label>
      <p v-if="mask" class="muted rp-note">{{ t('release.player.approx') }}</p>
    </template>
    <p v-else class="muted rp-note">{{ t('release.player.notVertical', { w: video.width, h: video.height }) }}</p>
  </div>
</template>

<style scoped>
.rp { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.rp-where { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.rp-seg { grid-template-columns: none; grid-auto-flow: column; grid-auto-columns: minmax(0, auto); flex: 1; padding: 3px; }
.rp-seg button { padding: 6px 8px; font-size: 13px; white-space: nowrap; }
.rp-stage { display: flex; justify-content: center; background: #161616; border-radius: 12px; padding: 10px; }
.rp-frame { position: relative; width: min(100%, calc(max(340px, 100vh - 330px) * var(--r))); background: #000; }
.rp-frame video { display: block; width: 100%; height: 100%; cursor: pointer; }
.rp-mask { position: absolute; inset: 0; pointer-events: none; }
.rp-shade { position: absolute; background: rgba(0, 0, 0, .52); display: flex; align-items: center; justify-content: center; overflow: hidden; }
.rp-shade span { font: 500 11px var(--ui); color: #e8e8e8; white-space: nowrap; }
.rp-top { top: 0; left: 0; right: 0; }
.rp-bottom { bottom: 0; left: 0; right: 0; }
.rp-left { left: 0; }
.rp-right { right: 0; }
.rp-right span { writing-mode: vertical-rl; }
.rp-safe { position: absolute; border: 1px dashed rgba(255, 255, 255, .8); }
.rp-bar { display: flex; align-items: center; gap: 8px; }
.rp-bar input { flex: 1; min-width: 0; accent-color: var(--accent); }
.rp-bar .ghost { min-width: 36px; justify-content: center; }
.rp-off { opacity: .35; }
.rp-time { font-size: 12.5px; color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.rp-check { display: flex; align-items: center; gap: 8px; font-size: 13.5px; }
.rp-note { margin: 0; font-size: 12.5px; line-height: 1.45; }
</style>
