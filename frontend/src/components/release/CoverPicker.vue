<script setup lang="ts">
// «Обложка»: a slider over the video (the player above shows the frame), suggested moments with their pictures (the
// beats when they are known, else spread over the video), «Сохранить этот кадр» (a PNG, ffmpeg, under a second).
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import StaleNote from './StaleNote.vue'
import { mmss } from '../../lib/format'
import type { ReleaseView } from '../../lib/release'

const props = defineProps<{ view: ReleaseView; at: number; saving: boolean; error: string }>()
const emit = defineEmits<{ seek: [number]; save: [number] }>()
const { t } = useI18n()
const video = computed(() => props.view.video!)

// the hints' pictures: one hidden <video> seeking through them, each frame onto a small canvas
const thumbs = ref<Record<string, string>>({})
let run = 0
async function draw() {
  const mine = ++run
  thumbs.value = {}
  const v = document.createElement('video')
  v.muted = true
  v.preload = 'auto'
  v.src = video.value.url
  const wait = (name: string) => new Promise<void>((ok, fail) => {
    const done = () => { v.removeEventListener(name, done); v.removeEventListener('error', bad); ok() }
    const bad = () => { v.removeEventListener(name, done); fail(new Error('video')) }
    v.addEventListener(name, done)
    v.addEventListener('error', bad, { once: true })
  })
  try {
    await wait('loadeddata')
    const c = document.createElement('canvas')
    c.height = 160
    c.width = Math.max(1, Math.round((160 * v.videoWidth) / (v.videoHeight || 1)))
    for (const m of props.view.marks) {
      if (mine !== run) break
      const seeked = wait('seeked')
      v.currentTime = m.at
      await seeked
      c.getContext('2d')!.drawImage(v, 0, 0, c.width, c.height)
      thumbs.value[m.at] = c.toDataURL('image/jpeg', 0.7)
    }
  } catch { /* the hints stay as time labels */ }
  v.removeAttribute('src')
  v.load()
}
watch(() => [video.value.url, props.view.marks.map((m) => m.at).join()], draw, { immediate: true })
onBeforeUnmount(() => { run++ })

const near = (a: number) => Math.abs(props.at - a) < 0.05
</script>

<template>
  <section id="rel-cover" class="rel-card" aria-labelledby="rel-cover-h" tabindex="-1">
    <h2 id="rel-cover-h">{{ t('release.cover.h') }} <HelpQ id="video" :title="t('release.q.cover.t')" :text="t('release.q.cover.d')" /></h2>
    <StaleNote v-if="view.cover?.stale" :stale="view.cover.stale">
      <button type="button" class="btn" :disabled="saving" @click="emit('save', view.cover!.at)">{{ t('release.cover.again') }}</button>
    </StaleNote>
    <div class="cv">
      <div class="cv-main">
        <label class="cv-slide"><span class="lbl">{{ t('release.cover.at') }} <small>{{ mmss(at) }}</small></span>
          <input type="range" min="0" :max="video.seconds" step="0.04" :value="at" :aria-valuetext="mmss(at)" @input="emit('seek', +($event.target as HTMLInputElement).value)"></label>
        <span class="lbl" id="cv-hints">{{ t('release.cover.hints') }}</span>
        <div class="cv-hints" role="group" aria-labelledby="cv-hints">
          <button v-for="m in view.marks" :key="m.at" type="button" class="cv-hint" :class="{ on: near(m.at), strong: m.kind !== 'even' }" :aria-pressed="near(m.at)"
            :aria-label="t('release.cover.pick', { t: mmss(m.at), kind: t(`release.cover.${m.kind}`) })" @click="emit('seek', m.at)">
            <span class="cv-pic" :style="{ aspectRatio: `${video.width || 9} / ${video.height || 16}` }"><img v-if="thumbs[m.at]" :src="thumbs[m.at]" alt=""></span>
            <span class="cv-when">{{ mmss(m.at) }}<small v-if="m.kind !== 'even'">{{ t(`release.cover.${m.kind}`) }}</small></span>
          </button>
        </div>
        <button type="button" class="btn cv-save" :disabled="saving" @click="emit('save', at)"><Icon name="image" />{{ saving ? t('release.cover.saving') : t('release.cover.save') }}</button>
        <p v-if="error" class="error" role="alert">{{ t('release.cover.failed', { msg: error }) }}</p>
      </div>
      <figure v-if="view.cover" class="cv-saved" :class="{ old: view.cover.stale }">
        <img :src="view.cover.url" :alt="t('release.cover.alt')">
        <figcaption>{{ t('release.cover.saved', { t: mmss(view.cover.at) }) }}</figcaption>
      </figure>
    </div>
    <p v-if="!view.cover" class="muted rel-small">{{ t('release.cover.none') }}</p>
  </section>
</template>

<style scoped>
.cv { display: flex; gap: 16px; align-items: flex-start; }
.cv-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.cv-slide { display: flex; flex-direction: column; gap: 6px; }
.cv-slide input { width: 100%; accent-color: var(--accent); }
.cv-hints { display: flex; gap: 8px; overflow-x: auto; padding: 3px; }
.cv-hint { flex: 0 0 76px; display: flex; flex-direction: column; gap: 4px; padding: 0; border: 0; background: none; color: var(--muted); text-align: left; }
.cv-pic { display: block; width: 100%; max-height: 110px; background: #161616; border-radius: 6px; overflow: hidden; }
.cv-pic img { width: 100%; height: 100%; object-fit: contain; display: block; }
.cv-hint.on .cv-pic { box-shadow: 0 0 0 2px var(--accent); }
.cv-hint:hover .cv-pic { box-shadow: 0 0 0 2px var(--rule-input); }
.cv-hint.on:hover .cv-pic { box-shadow: 0 0 0 2px var(--accent); }
.cv-when { display: flex; flex-direction: column; font-size: 12px; font-variant-numeric: tabular-nums; line-height: 1.3; }
.cv-when small { font-size: 11px; color: var(--soft); }
.cv-save { align-self: flex-start; }
.cv-saved { margin: 0; flex: 0 0 112px; display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--muted); }
.cv-saved img { width: 100%; border-radius: 8px; background: #161616; display: block; }
.cv-saved.old img { opacity: .5; }
@media (max-width: 640px) { .cv { flex-direction: column; align-items: stretch; } .cv-saved { flex-basis: auto; width: 130px; } }
</style>
