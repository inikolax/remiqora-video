<script setup lang="ts">
// A hero's voice by sample (render.voice_ref): LTX 2.3 scenes where only this hero speaks are shot with ID-LoRA in that
// voice. A file, a recording or the voice of a shot scene; the piece of the sample the model hears. Moved here from the
// old full form of the heroes (LookCard) so that the one hero editor (CastingCard) has it.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import VoiceRecorder from '../VoiceRecorder.vue'
import { post } from '../../lib/api'
import { S, banner } from '../../lib/store'
import { P, flushSave, projectCall } from '../../lib/project'
import type { Plan } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ p: Plan; i: number }>()
const proj = computed(() => P.proj!)
const c = computed(() => (props.p.cast || [])[props.i] || {})
const several = computed(() => props.p.mode === 'several')
const fileUrl = (f: string) => `/api/projects/${proj.value.id}/files/${encodeURIComponent(f)}`
const q = computed(() => proj.value.settings.quality || 'draft')
const shotScenes = computed(() => props.p.scenes.filter((x) => P.est?.[q.value]?.scenes?.[x.index] === 'cached'))
// the scenes that will take this voice: shot by LTX 2.3, all their lines this hero's
const voiced = computed(() => props.p.scenes.filter((x) => (x.model || proj.value.settings.video_model || 'h3') === 'ltx23'
  && (x.lines || []).some((l: any) => (l.text || '').trim()) && (x.lines || []).every((l: any) => !(l.text || '').trim() || (l.who || 1) === props.i + 1)).length)
const val = (e: Event) => (e.target as HTMLInputElement).value
async function voiceUp(f?: File) {
  if (!f) return
  const fd = new FormData()
  fd.append('file', f)
  await projectCall('POST', `/cast/${props.i}/voice`, fd)
}
async function fromScene(ev: Event) {
  const sel = ev.target as HTMLSelectElement, raw = sel.value
  sel.value = ''
  if (raw === '') return
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${proj.value.id}/cast/${props.i}/voice/scene`, { scene: +raw })] } catch (e) { banner((e as Error).message) }
}
const setVoice = (k: 'from' | 'secs', v: string) => projectCall('PUT', `/cast/${props.i}/voice`, { [k]: +v })
</script>

<template>
  <div class="person-voice">
    <span class="lbl">{{ t('board.look.voice') }} <small>{{ several ? t('board.look.voiceSubSeveral') : t('board.look.voiceSub') }}</small></span>
    <template v-if="c.voice">
      <audio :src="fileUrl(c.voice.file)" controls style="width:100%" />
      <div class="row3">
        <label><span class="lbl">{{ t('board.look.sampleFrom') }}</span><input class="field-in" type="number" step="0.5" min="0" :value="c.voice.from ?? 0" @change="setVoice('from', val($event))"></label>
        <label><span class="lbl">{{ t('board.look.sampleLen') }}</span><input class="field-in" type="number" step="0.5" min="1" max="20" :value="c.voice.secs ?? 5" @change="setVoice('secs', val($event))"></label>
        <button type="button" class="btn" @click="projectCall('DELETE', `/cast/${i}/voice`)">{{ t('board.look.removeVoice') }}</button></div>
      <span class="muted small">{{ voiced ? t('board.look.voicedN', { n: voiced }) : t('board.look.voicedNone') }}</span>
    </template>
    <div class="acts"><label class="btn" style="cursor:pointer"><Icon name="music" />{{ c.voice ? t('board.look.otherFile') : t('board.look.file') }}<input type="file" accept="audio/*" hidden @change="voiceUp(($event.target as HTMLInputElement).files?.[0])"></label>
      <VoiceRecorder @done="voiceUp($event)" />
      <select v-if="shotScenes.length" class="field-in" style="width:auto" :title="t('board.look.fromSceneTitle')" @change="fromScene">
        <option value="">{{ t('board.look.fromScene') }}</option><option v-for="x in shotScenes" :key="x.index" :value="x.index">{{ t('idea.sceneN', { n: x.index + 1 }) }}</option></select></div>
  </div>
</template>
