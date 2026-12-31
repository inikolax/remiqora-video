<script setup lang="ts">
// «Что переснимется» (lib/projectFlow.ts confirmCost): before an edit that makes results old, what it costs - the
// scenes shot again, the first frames left old, the video assembled again - and roughly how long at this machine's
// speed; «Изменить» makes the edit, «Отмена» (Esc, a click outside) leaves the video as it is.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpModal from '../help/HelpModal.vue'
import { COST, answerCost } from '../../lib/projectFlow'
import { sceneList } from '../../lib/shoot'
import { mins } from '../../lib/format'

const { t } = useI18n()
const c = computed(() => COST.data)
</script>

<template>
  <HelpModal :open="COST.open" :title="COST.title" icon="retake" narrow @close="answerCost(false)">
    <div v-if="c" class="fca">
      <p class="muted">{{ t('flow.v.cost.lead') }}</p>
      <ul>
        <li v-if="c.reshoot.length">{{ t('flow.v.cost.reshoot', { n: c.reshoot.length }, c.reshoot.length) }}<span class="muted"> · {{ t('flow.v.cost.which', { list: sceneList(c.reshoot.map((n) => n - 1)) }) }}</span></li>
        <li v-if="c.frames.length">{{ t('flow.v.cost.frames', { n: c.frames.length }, c.frames.length) }}<span class="muted"> · {{ t('flow.v.cost.framesNote') }}</span></li>
        <li v-if="c.montage">{{ t('flow.v.cost.montage') }}</li>
      </ul>
      <p v-if="c.seconds" class="fca-cost">{{ t('flow.v.cost.time', { t: mins(c.seconds) }) }}</p>
      <p class="muted small">{{ t('flow.v.cost.kept') }}</p>
    </div>
    <template #foot>
      <span class="grow" />
      <button type="button" class="btn" @click="answerCost(false)">{{ t('flow.v.cost.cancel') }}</button>
      <button type="button" class="btn grad" @click="answerCost(true)">{{ t('flow.v.cost.go') }}</button>
    </template>
  </HelpModal>
</template>
