<script setup lang="ts">
// Before «Продолжить» makes again what became old (lib/resume.ts resumeAuto): the places, the frames and the scenes,
// each with its count, and the time with the spare for retakes; «Продолжить» does it, «Отмена» (Esc) changes nothing.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpModal from './help/HelpModal.vue'
import { LEFT, answerLeft, promise } from '../lib/resume'
import { sceneList } from '../lib/shoot'

const { t } = useI18n()
const c = computed(() => LEFT.data)
const blank = computed(() => (c.value ? c.value.frames.filter((i) => !c.value!.redraw.includes(i)) : []))
const fresh = computed(() => (c.value ? c.value.shoot.filter((i) => !c.value!.reshoot.includes(i)) : []))
</script>

<template>
  <HelpModal :open="LEFT.open" :title="t('resume.title')" icon="retake" narrow @close="answerLeft(false)">
    <div v-if="c" class="fca">
      <p class="muted">{{ t('resume.lead') }}</p>
      <ul>
        <li v-if="c.places.length">{{ t('resume.places', { n: c.places.length }, c.places.length) }}</li>
        <li v-if="c.redraw.length">{{ t('resume.redraw', { n: c.redraw.length }, c.redraw.length) }}<span class="muted"> · {{ t('resume.scenes', { list: sceneList(c.redraw) }) }}</span></li>
        <li v-if="blank.length">{{ t('resume.frames', { n: blank.length }, blank.length) }}<span class="muted"> · {{ t('resume.scenes', { list: sceneList(blank) }) }}</span></li>
        <li v-if="c.reshoot.length">{{ t('resume.reshoot', { n: c.reshoot.length }, c.reshoot.length) }}<span class="muted"> · {{ t('resume.scenes', { list: sceneList(c.reshoot) }) }}</span></li>
        <li v-if="fresh.length">{{ t('resume.shoot', { n: fresh.length }, fresh.length) }}</li>
        <li v-if="c.montage && !fresh.length">{{ t('resume.montage') }}</li>
      </ul>
      <p class="fca-cost">{{ promise(c.seconds - c.spare, c.spare, c.rough) }}</p>
      <p v-if="c.unwritten" class="muted small">{{ t('resume.unwritten', { n: c.unwritten }, c.unwritten) }}</p>
      <p v-if="c.heroes" class="muted small">{{ t('resume.hero') }}</p>
      <p v-if="c.reshoot.length" class="muted small">{{ t('resume.kept') }}</p>
    </div>
    <template #foot>
      <span class="grow" />
      <button type="button" class="btn" @click="answerLeft(false)">{{ t('resume.cancel') }}</button>
      <button type="button" class="btn grad" @click="answerLeft(true)">{{ t('resume.go') }}</button>
    </template>
  </HelpModal>
</template>
