<script setup lang="ts">
// Phase 10: which model shoots the video - H3, LTX 2.5, LTX 2.3, WAN 2.2 5B (the server's cards, /api/config).
// 2026-12-11 (design review: «выбор модели сеткой», after Krea): a grid of small tiles - each model's time on THIS card
// for the video's length and quality (the card's speed from timings.py, the same figures the queue's estimate uses)
// and what it is strong at in a few words; the fastest one says so. «Сравнить» opens the full rows: what it is for and
// everything it can do (its own sound, spoken lines, faces from photos, a track). A model whose weights are missing
// says so and links to «Настройки».
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from './Icon.vue'
import { S, defaultVideo } from '../lib/store'
import { mins } from '../lib/format'
import type { VideoModel } from '../lib/types'

const { t, te } = useI18n()
// `quality` and `seconds`: the video's, for the times (none: a 5 s scene in «Финал»)
const props = defineProps<{ modelValue: string | undefined | null; compact?: boolean; quality?: string | null; seconds?: number | null }>()
const emit = defineEmits<{ 'update:modelValue': [id: string] }>()
const cards = computed<VideoModel[]>(() => (S.cfg?.video_models || []).filter((m) => !m.imported))
// installed models first (the server sorts them so), the missing ones at the end: not to be picked, «Установить» leads to /settings/models
const cur = computed(() => props.modelValue || defaultVideo())
const gone = (m: VideoModel) => m.missing.length > 0
const nothing = computed(() => !!S.cfg && cards.value.length > 0 && cards.value.every(gone))
const can = (m: VideoModel) => [
  m.sound ? ['volume', t('idea.pick.sound')] : ['minus', t('idea.pick.noSound')],
  ...(m.voice ? [['quill', t('idea.pick.lines')]] : []),
  ...(m.refs ? [['face', t('idea.pick.faces')]] : []),
  ...(m.track ? [['music', t('idea.pick.track')]] : []),
  ['clapper', t('idea.pick.upTo', { s: m.max_seconds })],
]
// the time: seconds of work a second of video (by quality) times the length; a scene of 5 s when the length is unknown
const q = computed(() => (props.quality === 'draft' ? 'draft' : 'final'))
const len = computed(() => (props.seconds && props.seconds > 0 ? props.seconds : 0))
const secsOf = (m: VideoModel) => { const r = m.speed?.[q.value] ?? m.speed?.draft; return r ? r * (len.value || 5) : null }
const timeOf = (m: VideoModel) => { const s = secsOf(m); return s == null ? '' : `≈ ${mins(s)}` }
const timeTitle = (m: VideoModel) => (m.measured ? t('idea.pick.measured', { n: m.measured }) : t('idea.pick.guess'))
// the fastest installed model for this length and quality: «быстрее всех» (only when there is a choice)
const fastest = computed(() => {
  const ok = cards.value.filter((m) => !gone(m) && secsOf(m) != null)
  return ok.length > 1 ? ok.reduce((a, b) => (secsOf(b)! < secsOf(a)! ? b : a)).id : ''
})
// what each model is strong at, in a few words (a model without its own line: its first mark)
const strong = (m: VideoModel) => (te(`idea.pick.strong.${m.id}`) ? t(`idea.pick.strong.${m.id}`) : (can(m)[0][1] as string))
// the line over the grid: where the times are from
const about = computed(() => {
  const gpu = S.cfg?.gpu
  const what = len.value ? t('idea.pick.forVideo', { s: mins(len.value) }) : t('idea.pick.forScene')
  return `${gpu || t('idea.pick.here')} · ${what} · ${t(`board.quality.${q.value}`).toLowerCase()}`
})
const aboutTitle = computed(() => (S.cfg?.gpu ? t('idea.pick.onGpu', { gpu: S.cfg.gpu }) : t('idea.pick.onHere')))
const compare = ref(false)
const pickable = (m: VideoModel) => !gone(m) || cur.value === m.id
const choose = (m: VideoModel) => { if (pickable(m)) emit('update:modelValue', m.id) }
const curCard = computed(() => cards.value.find((m) => m.id === cur.value))
</script>

<template>
  <div class="mpick" :class="{ compact, grid: compact && !compare }" role="radiogroup" :aria-label="t('idea.pick.label')">
    <p v-if="nothing" class="mp-none">{{ t('idea.pick.none') }} <router-link to="/settings/models">{{ t('idea.pick.install') }}</router-link></p>
    <div v-if="cards.length" class="mp-about"><span :title="aboutTitle"><Icon name="clock" :size="12" />{{ about }}</span>
      <button v-if="compact" type="button" class="link-btn mp-cmp" :aria-expanded="compare" @click="compare = !compare">{{ compare ? t('idea.pick.compact') : t('idea.pick.compare') }}</button></div>
    <!-- the grid: name and time, what it is strong at -->
    <template v-if="compact && !compare">
      <div class="mp-tiles">
        <component :is="pickable(m) ? 'button' : 'div'" v-for="m in cards" :key="m.id" :type="pickable(m) ? 'button' : undefined" :role="pickable(m) ? 'radio' : undefined"
          :aria-checked="pickable(m) ? cur === m.id : undefined" class="mp-tile" :class="{ on: cur === m.id, miss: gone(m) }" :title="m.name" @click="choose(m)">
          <span class="mp-th"><b>{{ m.short }}</b><small v-if="!gone(m) && timeOf(m)" class="mp-time" :title="timeTitle(m)">{{ timeOf(m) }}</small></span>
          <span v-if="gone(m)" class="mp-miss"><Icon name="warn" :size="12" />{{ t('idea.pick.noWeights') }}
            <router-link class="mp-install" to="/settings/models" @click.stop>{{ t('idea.pick.install') }}</router-link></span>
          <span v-else class="mp-strong"><i v-if="fastest === m.id" class="mp-fast">{{ t('idea.pick.fastest') }}</i>{{ strong(m) }}</span>
        </component>
      </div>
      <p v-if="curCard" class="mp-text mp-cur">{{ curCard.text }}</p>
    </template>
    <!-- «Сравнить» (and the full form): a row a model, everything it can do -->
    <template v-else>
      <component :is="pickable(m) ? 'button' : 'div'" v-for="m in cards" :key="m.id" :type="pickable(m) ? 'button' : undefined" :role="pickable(m) ? 'radio' : undefined"
        :aria-checked="pickable(m) ? cur === m.id : undefined" class="mp-row" :class="{ on: cur === m.id, miss: gone(m) }" @click="choose(m)">
        <span class="mp-head"><b>{{ m.name }}</b><small v-if="gone(m)" class="mp-miss" :title="m.missing.join(', ')"><Icon name="warn" :size="12" />{{ t('idea.pick.noWeights') }}</small>
          <router-link v-if="gone(m)" class="mp-install" to="/settings/models" @click.stop>{{ t('idea.pick.install') }}</router-link>
          <small v-else-if="timeOf(m)" class="mp-time" :title="timeTitle(m)">{{ timeOf(m) }}</small></span>
        <span class="mp-text">{{ m.text }}</span>
        <span class="mp-can"><i v-if="fastest === m.id" class="mp-fast">{{ t('idea.pick.fastest') }}</i><i v-for="[ic, label] in can(m)" :key="label" :class="{ off: ic === 'minus' }"><Icon :name="ic" :size="12" />{{ label }}</i></span>
      </component>
    </template>
    <router-link v-if="cards.some(gone) && !nothing" class="mp-link" to="/settings/models">{{ t('idea.pick.download') }}</router-link>
  </div>
</template>
