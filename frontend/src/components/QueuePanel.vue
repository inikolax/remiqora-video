<script setup lang="ts">
// The queue panel: a sheet on the right (full screen on a phone) opened from the header's GPU pill. The running job
// (the pill's own words, slot `now`), the line in its order with «В начало» and «×», the recent jobs - finished,
// failed, cancelled - with the time they took, the error, «Открыть» and «Повторить»; the panel's two settings; the
// memory (slot `memory`). The history is polled only while the panel is open (lib/queue.ts).
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import Icon from './Icon.vue'
import HelpQ from './HelpQ.vue'
import QueueSettings from './QueueSettings.vue'
import { S } from '../lib/store'
import { openJournal } from '../lib/journal'
import { Q, clock, dur, retry, targetOf, titleOf, toFront, unqueue, whereOf } from '../lib/queue'
import type { Job } from '../lib/types'

const { t } = useI18n()
const router = useRouter()
// the line: the poll's (each second) - fresher than the history's
const waiting = computed(() => S.jobs.filter((j) => j.status === 'queued').sort((a, b) => (a.queue_pos || 999) - (b.queue_pos || 999) || (a.created || 0) - (b.created || 0)))
const ended = computed(() => {
  const seen = new Map<string, Job>()
  for (const j of [...Q.rows, ...S.jobs]) if (!['queued', 'running'].includes(j.status) && !seen.has(j.id)) seen.set(j.id, j)
  return [...seen.values()].sort((a, b) => (b.finished || b.created || 0) - (a.finished || a.created || 0)).slice(0, 50)
})
const ICON: Record<string, string> = { done: 'check', error: 'warn', cancelled: 'close' }
const close = () => { Q.open = false }
function open(j: Job) { const to = targetOf(j); if (to) { router.push(to); if (matchMedia('(max-width: 640px)').matches) close() } }
const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && Q.open && !S.help) close() }
const sheet = ref<HTMLElement | null>(null)
onMounted(() => { document.addEventListener('keydown', esc); nextTick(() => sheet.value?.focus()) })
onUnmounted(() => document.removeEventListener('keydown', esc))
</script>

<template>
  <div class="qp-back" @click="close" />
  <aside ref="sheet" class="qp" role="dialog" aria-modal="true" :aria-label="t('queue.title')" tabindex="-1" @click.stop>
    <header class="qp-head">
      <h2>{{ t('queue.title') }}</h2>
      <HelpQ id="settings" :title="t('queue.helpTitle')" :text="t('queue.help')" />
      <button type="button" class="qp-x" :aria-label="t('queue.close')" :title="t('queue.close')" @click="close"><Icon name="close" :size="18" /></button>
    </header>
    <div class="qp-body">
      <section class="qp-sec" :aria-label="t('queue.now')">
        <span class="lbl">{{ t('queue.now') }}</span>
        <slot name="now" />
      </section>

      <section v-if="waiting.length" class="qp-sec">
        <span class="lbl">{{ t('queue.waiting', { n: waiting.length }) }}</span>
        <ol class="qp-list">
          <li v-for="j in waiting" :key="j.id" class="qp-row wait">
            <span class="qp-pos">{{ t('queue.pos', { n: j.queue_pos || '…' }) }}</span>
            <div class="qp-main"><b>{{ titleOf(j) }}</b><small v-if="whereOf(j)">{{ whereOf(j) }}</small></div>
            <div class="qp-acts">
              <button v-if="(j.queue_pos || 1) > 1" type="button" class="btn sm" :title="t('queue.frontTitle')" @click="toFront(j)">{{ t('queue.front') }}</button>
              <button type="button" class="qp-ic" :aria-label="t('queue.remove')" :title="t('queue.remove')" @click="unqueue(j)"><Icon name="close" :size="16" /></button>
            </div>
          </li>
        </ol>
      </section>

      <section class="qp-sec">
        <span class="lbl">{{ t('queue.history') }}</span>
        <button type="button" class="btn sm qp-journal" @click="close(); openJournal()">{{ t('journal.cmd.journal') }}</button>
        <p v-if="!ended.length" class="muted">{{ t('queue.empty') }}</p>
        <ol v-else class="qp-list">
          <li v-for="j in ended" :key="j.id" class="qp-row" :class="`st-${j.status}`">
            <span class="qp-st" :title="t(`queue.st.${j.status}`)"><Icon :name="ICON[j.status] || 'dot'" :size="16" /></span>
            <div class="qp-main">
              <b>{{ titleOf(j) }}</b>
              <small v-if="whereOf(j)">{{ whereOf(j) }}</small>
              <small class="qp-meta"><span class="qp-stx">{{ t(`queue.st.${j.status}`) }}</span>
                <template v-if="j.started && j.finished"> · {{ t('queue.took', { d: dur(j.finished - j.started) }) }}</template>
                <template v-if="j.finished"> · {{ t('queue.at', { t: clock(j.finished) }) }}</template></small>
              <p v-if="j.status === 'error' && j.error" class="qp-err">{{ j.error }}</p>
            </div>
            <div class="qp-acts">
              <button v-if="targetOf(j)" type="button" class="btn sm" @click="open(j)">{{ t('queue.open') }}</button>
              <button v-if="j.can_retry" type="button" class="btn sm" :title="t('queue.retryTitle')" @click="retry(j)"><Icon name="retake" :size="14" />{{ t('queue.retry') }}</button>
            </div>
          </li>
        </ol>
      </section>

      <section class="qp-sec">
        <span class="lbl">{{ t('queue.settings') }}</span>
        <QueueSettings />
      </section>

      <section class="qp-sec"><slot name="memory" /></section>
    </div>
  </aside>
</template>
