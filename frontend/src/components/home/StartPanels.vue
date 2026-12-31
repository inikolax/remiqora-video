<script setup lang="ts">
// The forms the small links open under the composer (the old home's, unchanged): the clip's whole form, the beat clip's,
// and «Свои промты» (an empty storyboard). Shown in either mode: a beat clip going on keeps its bar.
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import GuideButton from '../help/GuideButton.vue'
import ModelPick from '../ModelPick.vue'
import ClipStart from '../ClipStart.vue'
import BeatStart from '../BeatStart.vue'
import { post } from '../../lib/api'
import { banner, pickVideo } from '../../lib/store'
import { LENGTHS } from '../../lib/consts'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()
const router = useRouter()
const f = h.f
async function openManual() {
  h.busy = true
  try {
    const r = await post('/api/projects', { idea: h.manualName, seconds: h.manualSecs, mode: 'one', aspect: h.aspect, manual: true,
      video_model: pickVideo(f.video), loras: f.loras || [], pic_loras: f.picLoras || {} })
    router.push(`/p/${r.project}`)
  } catch (e) { banner((e as Error).message); h.busy = false }
}
</script>

<template>
  <div v-if="h.panel" id="hv-panel" class="start-form" :class="`is-${h.panel}`">
    <button type="button" class="link-btn sf-fold" @click="h.panel = ''"><Icon name="collapse" :size="14" />{{ t('home.fold') }}</button>
    <ClipStart v-if="h.panel === 'clip'" />
    <BeatStart v-else-if="h.panel === 'beat'" />
    <template v-else>
      <div class="idea-head sf-head"><div class="title-row"><h1>{{ t('idea.how.manual') }}</h1><GuideButton guide="idea" /></div>
        <p>{{ t('idea.manualAbout') }}</p></div>
      <div class="sf-main">
        <label class="stack"><span class="lbl">{{ t('idea.name') }} <small>{{ t('idea.optional') }}</small></span>
          <input v-model="h.manualName" class="field-in" :placeholder="t('idea.manualNamePh')"></label>
        <div class="stack"><span class="lbl">{{ t('idea.length') }}</span>
          <div class="chips"><button v-for="s in LENGTHS" :key="s" type="button" class="chip" :class="{ on: h.manualSecs === s }" @click="h.manualSecs = s">{{ s >= 120 ? `${s / 60} ${t('common.min')}` : `${s} ${t('common.s')}` }}</button></div></div>
      </div>
      <div class="sf-side">
        <div class="stack"><span class="lbl">{{ t('idea.model') }}</span><ModelPick :model-value="f.video" compact :seconds="h.manualSecs" @update:model-value="h.set('video', $event)" /></div>
      </div>
      <div class="sf-foot">
        <span class="foot-note">{{ t('idea.manualNote') }}</span>
        <button type="button" class="primary" :disabled="h.busy" @click="openManual"><Icon name="plus" />{{ t('idea.openBoard') }}</button>
      </div>
    </template>
  </div>
</template>
