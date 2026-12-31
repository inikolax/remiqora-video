<script setup lang="ts">
// «Журнал» (lib/journal.ts): a sheet on the right like the queue - what the studio did, by day, newest first, with two
// filters and «Открыть» to where it lies. Mounted once by App.vue: it also watches that the user is at the page.
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import Icon from './Icon.vue'
import HelpQ from './HelpQ.vue'
import { J, asJob, groupOf, loadJournal, watchPresence, type Entry } from '../lib/journal'
import { clock, dur, targetOf, titleOf } from '../lib/queue'
import { currentLocale } from '../i18n'
import '../styles/journal.css'

const { t } = useI18n()
const router = useRouter()
const status = ref<'all' | 'done' | 'error' | 'stopped'>('all')
const kind = ref<'all' | 'video' | 'picture' | 'writer'>('all')
const STATUSES = ['all', 'done', 'error', 'stopped'] as const
const ICON = { done: 'check', error: 'warn', stopped: 'stop' }

const shown = computed(() => J.events.filter((e) => (status.value === 'all' || e.status === status.value)
  && (kind.value === 'all' || groupOf(e.kind) === kind.value)))
const dayName = (ts: number) => {
  const d = new Date(ts * 1000), days = Math.round((+new Date(new Date().toDateString()) - +new Date(d.toDateString())) / 864e5)
  return days === 0 ? t('journal.today') : days === 1 ? t('journal.yesterday')
    : d.toLocaleDateString(currentLocale() === 'en' ? 'en-US' : 'ru-RU', { day: 'numeric', month: 'long', weekday: 'short' })
}
const days = computed(() => {
  const out: { name: string; rows: Entry[] }[] = []
  for (const e of shown.value) {
    const name = dayName(e.t)
    if (out[out.length - 1]?.name !== name) out.push({ name, rows: [] })
    out[out.length - 1]!.rows.push(e)
  }
  return out
})
const to = (e: Entry) => (e.pid && !e.exists ? null : targetOf(asJob(e)))
function open(e: Entry) {
  const x = to(e)
  if (!x) return
  router.push(x)
  if (matchMedia('(max-width: 640px)').matches) J.open = false
}

const sheet = ref<HTMLElement | null>(null)
let before: HTMLElement | null = null
watch(() => J.open, async (on) => {
  if (on) {
    before = document.activeElement as HTMLElement | null
    await nextTick()
    sheet.value?.focus()
  } else before?.focus?.()
})
// keys stay in the sheet: the screen under it must not take arrows or Space meant for this list
function key(e: KeyboardEvent) {
  if (e.ctrlKey || e.metaKey) return
  e.stopPropagation()
  if (e.key === 'Escape') J.open = false
}
let unwatch = () => {}
onMounted(() => { unwatch = watchPresence() })
onUnmounted(() => unwatch())
</script>

<template>
  <Teleport to="body">
    <template v-if="J.open">
      <div class="qp-back" @click="J.open = false" />
      <aside ref="sheet" class="qp jr" role="dialog" aria-modal="true" :aria-label="t('journal.title')" tabindex="-1" @keydown="key">
        <header class="qp-head">
          <h2>{{ t('journal.title') }}</h2>
          <HelpQ id="settings" :title="t('journal.helpTitle')" :text="t('journal.help')" />
          <button type="button" class="qp-x" :aria-label="t('journal.close')" :title="t('journal.close')" @click="J.open = false"><Icon name="close" :size="18" /></button>
        </header>
        <div class="jr-filters">
          <div class="jr-seg" role="group" :aria-label="t('journal.status')">
            <button v-for="s in STATUSES" :key="s" type="button" :aria-pressed="status === s" @click="status = s">{{ t(`journal.${s}`) }}</button>
          </div>
          <select v-model="kind" :aria-label="t('journal.kind')">
            <option value="all">{{ t('journal.kindAll') }}</option>
            <option value="video">{{ t('journal.video') }}</option>
            <option value="picture">{{ t('journal.picture') }}</option>
            <option value="writer">{{ t('journal.writer') }}</option>
          </select>
        </div>
        <div class="qp-body">
          <p v-if="!J.loaded" class="jr-note" role="status"><i class="spin" /> {{ t('journal.loading') }}</p>
          <div v-else-if="J.failed" class="jr-note" role="alert"><p class="error">{{ t('journal.failed', { msg: J.failed }) }}</p>
            <button type="button" class="btn sm" @click="loadJournal">{{ t('journal.retry') }}</button></div>
          <p v-else-if="!J.events.length" class="jr-note muted">{{ t('journal.empty') }}</p>
          <p v-else-if="!shown.length" class="jr-note muted">{{ t('journal.nothing') }}</p>
          <section v-for="d in days" :key="d.name" class="jr-day">
            <h3>{{ d.name }}</h3>
            <ol class="qp-list">
              <li v-for="e in d.rows" :key="e.id" class="jr-row" :class="`st-${e.status}`">
                <time>{{ clock(e.t) }}</time>
                <span class="jr-st" :title="t(`journal.${e.status}`)" :aria-label="t(`journal.${e.status}`)" role="img"><Icon :name="ICON[e.status]" :size="14" /></span>
                <div class="qp-main">
                  <b>{{ titleOf(asJob(e)) }}</b>
                  <small v-if="e.name || (e.pid && !e.exists)"><template v-if="e.name">«{{ e.name }}»</template><template v-if="e.pid && !e.exists">{{ e.name ? ' · ' : '' }}{{ t('journal.gone') }}</template></small>
                  <small class="jr-meta">{{ t('journal.took', { d: dur(e.took) }) }}<template v-if="e.scenes"> · {{ t('journal.scenes', e.scenes) }}</template><em v-if="e.waits"> · {{ t('journal.waits') }}</em></small>
                  <p v-if="e.status === 'error' && e.error" class="qp-err">{{ e.error }}</p>
                </div>
                <button v-if="to(e)" type="button" class="btn sm" @click="open(e)">{{ t('journal.open') }}</button>
              </li>
            </ol>
          </section>
          <p v-if="J.events.length >= 500" class="jr-note muted">{{ t('journal.shown', { n: J.events.length }) }}</p>
        </div>
      </aside>
    </template>
  </Teleport>
</template>
