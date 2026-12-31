<script setup lang="ts">
// The queue panel's two browser settings, in the panel and on «Настройки» → «Интерфейс»: open the panel on a new
// start; a notification when a job ends while the tab is hidden (the browser's permission is asked on turning it on).
import { useI18n } from 'vue-i18n'
import { Q, notifyBlocked, notifySupported, setAutoOpen, setNotify } from '../lib/queue'

const { t } = useI18n()
const val = (e: Event) => (e.target as HTMLInputElement).checked
// the box shows what was really set: a refused permission leaves it off
async function notify(e: Event) {
  const box = e.target as HTMLInputElement
  await setNotify(box.checked)
  box.checked = Q.notify
}
</script>

<template>
  <div class="qs">
    <label class="qs-row"><input type="checkbox" :checked="Q.autoOpen" @change="setAutoOpen(val($event))" /><span>{{ t('queue.autoOpen') }}</span></label>
    <label class="qs-row" :class="{ off: !notifySupported() }"><input type="checkbox" :checked="Q.notify && !notifyBlocked()" :disabled="!notifySupported()" @change="notify" />
      <span>{{ t('queue.notify') }}<small v-if="!notifySupported()"> · {{ t('queue.notifyNone') }}</small><small v-else-if="notifyBlocked()"> · {{ t('queue.notifyOff') }}</small></span></label>
  </div>
</template>
