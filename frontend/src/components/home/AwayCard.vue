<script setup lang="ts">
// «Пока вас не было» over the home's form: what was finished, what failed and what waits for the user since the last
// visit (app/journal.py). Absent when there is nothing to say; «Скрыть» and opening the journal dismiss it.
import { computed, onMounted, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { J, asJob, loadSince, markSeen, openJournal, type Entry } from '../../lib/journal'
import { dur, targetOf, titleOf } from '../../lib/queue'
import { onJobEnd } from '../../lib/store'
import { when } from '../../lib/format'
import '../../styles/journal.css'

const { t } = useI18n()
const s = computed(() => (J.since?.show ? J.since : null))
const stats = computed(() => {
  const x = s.value
  if (!x) return []
  return [x.videos && t('journal.away.videos', x.videos), x.scenes && t('journal.away.scenes', x.scenes), x.other && t('journal.away.other', x.other),
    x.failed && t('journal.away.fails', x.failed), x.busy >= 60 && t('journal.away.busy', { d: dur(x.busy) })].filter(Boolean) as string[]
})
const to = (e: Entry) => (e.pid && !e.exists ? null : targetOf(asJob(e)))
const what = (e: Entry) => (e.status === 'error' ? titleOf(asJob(e)) : e.videos ? t('journal.away.video') : t('journal.away.shot'))

let timer: number | undefined, unhook = () => {}
onMounted(() => {
  loadSince()
  timer = window.setInterval(() => { if (document.visibilityState === 'visible') loadSince() }, 60_000)
  unhook = onJobEnd(() => { loadSince() })
})
onUnmounted(() => { clearInterval(timer); unhook() })
</script>

<template>
  <section v-if="s" class="away" aria-labelledby="away-h">
    <header>
      <h2 id="away-h">{{ t('journal.away.title') }}</h2>
      <span class="away-since">{{ t('journal.away.since', { t: when(s.since) }) }}</span>
      <button type="button" class="away-btn" @click="openJournal">{{ t('journal.away.journal') }}</button>
      <button type="button" class="away-btn" @click="markSeen">{{ t('journal.away.hide') }}</button>
    </header>
    <p v-if="stats.length" class="away-stats">{{ stats.join(' · ') }}</p>
    <ul>
      <li v-for="w in s.waiting" :key="`w${w.pid}`" class="wait">
        <Icon name="clock" :size="16" />
        <span><b>{{ w.name || t('header.untitled') }}</b> {{ t(`journal.away.why.${w.why}`) }}</span>
        <router-link :to="w.kind.startsWith('graph') ? `/g/${w.pid}` : `/p/${w.pid}`">{{ t('journal.open') }}</router-link>
      </li>
      <li v-for="e in s.events" :key="e.id" :class="e.status === 'error' ? 'bad' : 'ok'">
        <Icon :name="e.status === 'error' ? 'warn' : 'check'" :size="16" />
        <span><b>{{ e.name || titleOf(asJob(e)) }}</b> <template v-if="e.status === 'error'">{{ e.name ? `${what(e)}: ` : '' }}{{ e.error }}</template><template v-else>{{ what(e) }}</template></span>
        <router-link v-if="to(e)" :to="to(e)!">{{ t('journal.open') }}</router-link>
      </li>
    </ul>
  </section>
</template>
