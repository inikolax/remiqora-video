<script setup lang="ts">
// «Раскадровка»: the autopilot stands before the shooting (project.autopilot.stage "storyboard") for as long as it
// takes - the storyboard's page, a trial scene shot as the video will be (a job of its own), another look (the frames
// drawn again in it, the stop again). «Снимать» with its time is the ribbon's main button.
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpModal from '../help/HelpModal.vue'
import LookPanel from '../LookPanel.vue'
import { api, post } from '../../lib/api'
import { S, banner, live, pollJobs } from '../../lib/store'
import { P, file, flushSave } from '../../lib/project'
import { long } from '../../lib/format'
import type { LookChoice } from '../../lib/looks'

const props = defineProps<{ time: string }>()
const { t } = useI18n()
const pid = computed(() => P.proj!.id)
const est = computed(() => P.est?.[P.proj!.settings.quality || 'draft'])
const trialJob = computed(() => S.jobs.find((j) => live(j) && j.kind === 'take' && j.params?.project === pid.value && j.params?.trial))
const trial = computed(() => P.flow?.trial || null)
const busy = ref(false)
async function shootTrial() {
  busy.value = true
  try { await flushSave(); S.jobs = [...S.jobs, await post(`/api/projects/${pid.value}/autopilot/trial`, {})]; await pollJobs() } catch (e) { banner((e as Error).message) } finally { busy.value = false }
}

const lookOpen = ref(false)
const draft = ref<LookChoice>({ delivery: 'auto', look: 'auto', look_own: '' })
async function openLook() {
  try {
    const p = await api(`/api/projects/${pid.value}`)
    draft.value = { delivery: p.looks?.delivery || 'auto', look: p.looks?.look || 'auto', look_own: p.looks?.look_own || '' }
    lookOpen.value = true
  } catch (e) { banner((e as Error).message) }
}
async function applyLook() {
  busy.value = true
  try { await flushSave(); await post(`/api/projects/${pid.value}/autopilot/answer`, { ...draft.value }); lookOpen.value = false; await pollJobs() } catch (e) { banner((e as Error).message) } finally { busy.value = false }
}
</script>

<template>
  <section class="pv-banner sst" role="status">
    <Icon name="stops" :size="18" />
    <div class="sst-b">
      <b>{{ t('resume.story.title') }}</b>
      <p>{{ t('resume.story.text') }} <template v-if="time">{{ t('resume.story.time', { t: time }) }}</template></p>
      <div class="sst-acts">
        <router-link class="btn grad" :to="`/p/${pid}/storyboard`"><Icon name="grid" :size="14" />{{ t('resume.story.open') }}</router-link>
        <button type="button" class="btn" :disabled="busy || !!trialJob" :title="t('resume.story.trialTitle')" @click="shootTrial"><Icon name="clapper" :size="14" />{{ trialJob ? t('resume.story.trialRun') : t('resume.story.trial', { t: long(est?.per_scene || 60) }) }}</button>
        <button type="button" class="btn" :disabled="busy || !!trialJob" @click="openLook"><Icon name="brush" :size="14" />{{ t('resume.story.look') }}</button>
      </div>
      <figure v-if="trial?.file && !trialJob" class="sst-trial"><video :src="file(trial.file)" controls loop muted playsinline preload="metadata" /><figcaption>{{ t('resume.story.trialDone', { n: (trial.scene ?? 0) + 1 }) }}</figcaption></figure>
    </div>

    <HelpModal :open="lookOpen" :title="t('resume.story.look')" icon="spark" wide @close="lookOpen = false">
      <LookPanel v-model="draft" :video="P.proj?.settings.video_model || 'h3'" compact />
      <template #foot>
        <span class="muted small">{{ t('resume.story.lookNote') }}</span><span class="grow" />
        <button type="button" class="btn" @click="lookOpen = false">{{ t('resume.cancel') }}</button>
        <button type="button" class="btn grad" :disabled="busy" @click="applyLook">{{ t('resume.story.lookGo') }}</button>
      </template>
    </HelpModal>
  </section>
</template>

<style scoped>
.sst-b { flex: 1; min-width: 0; }
.sst-acts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.sst-trial { margin: 12px 0 0; max-width: 420px; }
.sst-trial video { display: block; width: 100%; max-height: 300px; border-radius: 10px; background: #000; }
.sst-trial figcaption { margin-top: 4px; font-size: 12.5px; color: var(--soft); }
</style>
