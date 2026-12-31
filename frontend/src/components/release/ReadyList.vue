<script setup lang="ts">
// «Что ещё нужно»: what stands between the video and a post, in plain words; a missing line leads to its block.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { dec, mmss } from '../../lib/format'
import { type Loudness, type ReleaseView, SHORTS_MAX_S, fitsPhone, isVertical } from '../../lib/release'

const props = defineProps<{ view: ReleaseView; loudness: Loudness | null; loudnessError: string }>()
const { t } = useI18n()

interface Line { state: 'ok' | 'todo' | 'warn' | 'note'; text: string; to?: string; optional?: boolean }
const num = (x: number) => dec(x.toFixed(1).replace(/\.0$/, '')).replace('-', '−')

const lines = computed<Line[]>(() => {
  const v = props.view, vid = v.video!, c = v.copy, out: Line[] = []
  out.push({ state: 'ok', text: t('release.ready.video', { len: mmss(vid.seconds), w: vid.width, h: vid.height }) })
  if (!isVertical(vid)) out.push({ state: 'note', text: t('release.ready.square', { w: vid.width, h: vid.height }) })
  if (vid.seconds > SHORTS_MAX_S) out.push({ state: 'note', text: t('release.ready.long') })

  if (c.stale) out.push({ state: 'warn', text: t('release.ready.wordsStale'), to: 'rel-words' })
  out.push(c.title.trim() || c.description.trim() ? { state: 'ok', text: t('release.ready.title') } : { state: 'todo', text: t('release.ready.noTitle'), to: 'rel-words' })
  out.push(c.hashtags.trim() || /#\S/.test(c.description) ? { state: 'ok', text: t('release.ready.tags') } : { state: 'todo', text: t('release.ready.noTags'), to: 'rel-words' })

  if (!v.cover) out.push({ state: 'todo', text: t('release.ready.noCover'), to: 'rel-cover' })
  else out.push(v.cover.stale ? { state: 'warn', text: t('release.ready.coverStale'), to: 'rel-cover' } : { state: 'ok', text: t('release.ready.cover') })

  const l = props.loudness
  if (v.loud && !v.loud.stale) out.push({ state: 'ok', text: t('release.ready.loudEvened') })
  else if (props.loudnessError) out.push({ state: 'warn', text: t('release.ready.loudFail'), to: 'rel-loud' })
  else if (!l) out.push({ state: 'note', text: t('release.ready.loudUnknown') })
  else if (!l.has_sound) out.push({ state: 'note', text: t('release.ready.silent') })
  else if (Math.abs((l.lufs ?? 0) - v.lufs) <= v.lufs_slack) out.push({ state: 'ok', text: t('release.ready.loudOk') })
  else out.push({ state: 'warn', text: v.loud ? t('release.ready.loudStale') : t('release.ready.loudOff', { lufs: num(l.lufs!), want: num(v.lufs) }), to: 'rel-loud' })

  if (!v.phone && fitsPhone(vid, v.phone_mb)) out.push({ state: 'ok', text: t('release.ready.phoneFits') })
  else if (!v.phone) out.push({ state: 'note', text: t('release.ready.noPhone'), to: 'rel-phone', optional: true })
  else out.push(v.phone.stale ? { state: 'warn', text: t('release.ready.phoneStale'), to: 'rel-phone' } : { state: 'ok', text: t('release.ready.phone') })
  if (vid.hdr) out.push({ state: 'note', text: t('release.ready.hdr') })
  return out
})
const left = computed(() => lines.value.filter((x) => x.state === 'todo' || x.state === 'warn').length)

function go(id: string) {
  const el = document.getElementById(id)
  if (!el) return
  el.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  el.focus({ preventScroll: true })
}
</script>

<template>
  <section class="rel-card" aria-labelledby="rel-ready-h">
    <div class="rd-head"><h2 id="rel-ready-h">{{ t('release.ready.h') }}</h2>
      <span class="badge" :class="left ? 'warn' : 'rd-done'" role="status">{{ left ? t('release.ready.left', { n: left }, left) : t('release.ready.ok') }}</span></div>
    <ul class="rd">
      <li v-for="x in lines" :key="x.text" :class="x.state">
        <Icon :name="x.state === 'ok' ? 'check' : x.state === 'warn' ? 'warn' : 'dot'" :size="14" />
        <button v-if="x.to && x.state !== 'ok'" type="button" class="rd-go" @click="go(x.to)">{{ x.text }}</button>
        <span v-else>{{ x.text }}</span>
        <small v-if="x.optional">{{ t('release.ready.optional') }}</small>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.rd-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.badge.rd-done { background: #142a1d; color: var(--ok-hi); }
.rd { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 2px 18px; }
.rd li { display: flex; align-items: flex-start; gap: 8px; min-height: 28px; padding: 4px 0; font-size: 13.5px; line-height: 1.4; min-width: 0; }
.rd svg { flex: none; margin-top: 2px; }
.rd .ok { color: var(--muted); }
.rd .todo { color: var(--text); }
.rd .warn { color: var(--warn); }
.rd .note { color: var(--muted); }
.rd-go { border: 0; background: none; padding: 0; color: inherit; font: inherit; text-align: left; text-decoration: underline; text-decoration-color: var(--rule-input); text-underline-offset: 3px; }
.rd-go:hover { text-decoration-color: currentColor; }
.rd small { color: var(--faint); }
</style>
