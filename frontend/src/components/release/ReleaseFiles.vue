<script setup lang="ts">
// «Файлы»: the finished MP4, the loudness (measured; evened into a new file from the button), the phone copy within a
// size, the cover. Each row: what it is, what it says now, one action.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import StaleNote from './StaleNote.vue'
import { api } from '../../lib/api'
import { banner } from '../../lib/store'
import { dec } from '../../lib/format'
import { type Loudness, type ReleaseView, fileName, fitsPhone } from '../../lib/release'

const props = defineProps<{ view: ReleaseView; loudness: Loudness | null; loudnessError: string }>()
const emit = defineEmits<{ even: []; phone: [number]; measure: [] }>()
const { t } = useI18n()

const video = computed(() => props.view.video!)
const num = (x: number) => dec(x.toFixed(1).replace(/\.0$/, '')).replace('-', '−')
const fits = computed(() => props.loudness?.lufs != null && Math.abs(props.loudness.lufs - props.view.lufs) <= props.view.lufs_slack)
const limit = ref(props.view.phone?.max_mb ?? props.view.phone_mb)

const now = ref(Date.now() / 1000)
const tick = window.setInterval(() => (now.value = Date.now() / 1000), 500)
onBeforeUnmount(() => clearInterval(tick))
const spent = (since: number) => Math.max(0, Math.round(now.value - since))
const busy = computed(() => !!(props.view.busy.phone || props.view.busy.loud))
watch(() => props.view.phone?.max_mb, (x) => { if (x) limit.value = x })

const small = computed(() => !props.view.phone && fitsPhone(video.value, +limit.value))
const openDir = () => api(`/api/projects/${props.view.id}/open`, { method: 'POST' }).catch((e) => banner(e.message))
const makePhone = () => emit('phone', Math.max(5, Math.min(200, +limit.value || props.view.phone_mb)))
</script>

<template>
  <section id="rel-files" class="rel-card" aria-labelledby="rel-files-h" tabindex="-1">
    <div class="fl-head">
      <h2 id="rel-files-h">{{ t('release.files.h') }} <HelpQ id="video" :title="t('release.q.files.t')" :text="t('release.q.files.d')" /></h2>
      <button type="button" class="ghost" @click="openDir"><Icon name="folder" />{{ t('release.files.folder') }}</button>
    </div>
    <ul class="fl">
      <li>
        <div class="fl-what"><b>{{ t('release.files.video') }}</b>
          <small>{{ video.width }}×{{ video.height }} · {{ t('release.files.fps', { n: dec(video.fps) }) }} · {{ t('release.files.mb', { n: dec(video.size_mb.toFixed(1)) }) }}<template v-if="video.hdr"> · HDR</template></small></div>
        <a class="btn" :href="video.url" :download="fileName(view.name, '.mp4')"><Icon name="download" />{{ t('release.files.download') }}</a>
      </li>

      <li id="rel-loud" tabindex="-1">
        <div class="fl-what"><b>{{ t('release.files.loud') }}</b>
          <small v-if="view.loud && !view.loud.stale">{{ t('release.files.loudDone', { from: num(view.loud.from), to: num(view.loud.to) }) }}</small>
          <small v-else-if="loudness && !loudness.has_sound">{{ t('release.files.loudSilent') }}</small>
          <small v-else-if="loudness?.lufs != null">{{ t(fits ? 'release.files.loudFine' : 'release.files.loudNow', { lufs: num(loudness.lufs), want: num(view.lufs) }) }}</small>
          <small v-else-if="!loudnessError">{{ t('release.files.loudMeasuring') }}</small>
          <StaleNote v-if="view.loud?.stale" :stale="view.loud.stale" />
          <p v-if="loudnessError" class="error" role="alert">{{ t('release.files.failed', { msg: loudnessError }) }} <button type="button" class="ghost" @click="emit('measure')">{{ t('release.retry') }}</button></p>
          <p v-if="view.errors.loud" class="error" role="alert">{{ t('release.files.failed', { msg: view.errors.loud }) }}</p>
        </div>
        <a v-if="view.loud && !view.loud.stale" class="btn" :href="view.loud.url" :download="fileName(view.name, '-14lufs.mp4')"><Icon name="download" />{{ t('release.files.download') }}</a>
        <button v-else-if="view.busy.loud" type="button" class="btn" disabled>{{ t('release.files.working', { s: spent(view.busy.loud.since) }) }}</button>
        <button v-else-if="loudness?.has_sound && (!fits || view.loud)" type="button" class="btn" :disabled="busy" @click="emit('even')"><Icon name="wave" />{{ view.loud ? t('release.files.remake') : t('release.files.even') }}<small>≈ {{ view.cost.loud }} {{ t('common.s') }}</small></button>
        <div v-if="view.busy.loud" class="rel-run fl-run" role="progressbar" :aria-label="t('release.files.loud')" />
      </li>

      <li id="rel-phone" tabindex="-1">
        <div class="fl-what"><b>{{ t('release.files.phone') }}</b>
          <small v-if="view.phone">{{ t('release.files.phoneDone', { w: view.phone.width, h: view.phone.height, mb: dec(view.phone.size_mb.toFixed(1)), max: dec(view.phone.max_mb) }) }}<template v-if="view.phone.from === 'loud'"> · {{ t('release.files.phoneFromLoud') }}</template></small>
          <small v-else>{{ small ? t('release.files.phoneFits', { mb: dec(video.size_mb.toFixed(1)) }) : t('release.files.phoneNone') }}</small>
          <StaleNote v-if="view.phone?.stale" :stale="view.phone.stale" />
          <p v-if="view.errors.phone" class="error" role="alert">{{ t('release.files.failed', { msg: view.errors.phone }) }}</p>
          <label class="fl-limit">{{ t('release.files.limit') }} <input v-model.number="limit" type="number" min="5" max="200" step="1" class="field-in"></label>
        </div>
        <div class="fl-acts">
          <a v-if="view.phone && !view.phone.stale" class="btn" :href="view.phone.url" :download="fileName(view.name, '-phone.mp4')"><Icon name="download" />{{ t('release.files.download') }}</a>
          <button v-if="view.busy.phone" type="button" class="btn" disabled>{{ t('release.files.working', { s: spent(view.busy.phone.since) }) }}</button>
          <button v-else-if="!small && (!view.phone || view.phone.stale || limit !== view.phone.max_mb)" type="button" class="btn" :disabled="busy" @click="makePhone">{{ view.phone ? t('release.files.remake') : t('release.files.make') }}<small>≈ {{ view.cost.phone }} {{ t('common.s') }}</small></button>
        </div>
        <div v-if="view.busy.phone" class="rel-run fl-run" role="progressbar" :aria-label="t('release.files.phone')" />
      </li>

      <li>
        <div class="fl-what"><b>{{ t('release.files.cover') }}</b>
          <small v-if="view.cover">PNG · {{ t('release.files.mb', { n: dec(view.cover.size_mb.toFixed(1)) }) }}</small>
          <small v-else>{{ t('release.files.coverNone') }}</small>
          <StaleNote v-if="view.cover?.stale" :stale="view.cover.stale" />
        </div>
        <a v-if="view.cover && !view.cover.stale" class="btn" :href="view.cover.url" :download="fileName(view.name, '-cover.png')"><Icon name="download" />{{ t('release.files.download') }}</a>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.fl-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.fl { list-style: none; margin: 0; padding: 0; }
.fl li { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 6px 14px; padding: 12px 0; border-top: 1px solid var(--rule); }
.fl li:first-child { border-top: 0; padding-top: 2px; }
.fl-what { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.fl-what b { font-weight: 500; font-size: 14px; }
.fl-what small { color: var(--muted); font-size: 12.5px; font-variant-numeric: tabular-nums; }
.fl-what p { margin: 0; font-size: 13px; overflow-wrap: anywhere; }
.btn small { color: var(--muted); font-size: 12.5px; font-variant-numeric: tabular-nums; }
.fl-acts { display: flex; flex-direction: column; gap: 6px; align-items: stretch; }
.fl-limit { display: flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--muted); }
.fl-limit input { width: 76px; padding: 4px 8px; font-size: 13px; }
.fl-run { grid-column: 1 / -1; }
@media (max-width: 480px) { .fl li { grid-template-columns: minmax(0, 1fr); } .fl li > .btn { justify-self: start; } .fl-acts { flex-direction: row; flex-wrap: wrap; } }
</style>
