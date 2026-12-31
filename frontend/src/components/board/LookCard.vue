<script setup lang="ts">
// «Состав»: who is in the frame. With people it is the one hero editor (CastingCard: every kind of hero - a library
// actor's copy, a photo, words - in one card), the video's style and sound and «Нарисовать кадры всем сценам» under
// it. Without people it is the world, word for word in every scene: «Изменить» edits it in Russian (the English
// follows by «Обновить промт по тексту», or edit it under EN).
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import CastingCard from './CastingCard.vue'
import { post } from '../../lib/api'
import { S, banner } from '../../lib/store'
import { P, flushSave, scheduleSave } from '../../lib/project'
import { redrawUnlike, unlikeOf } from '../../lib/shoot'
import type { Plan } from '../../lib/types'

const { t } = useI18n()
// `noFrames`: on the video's screen the frames' buttons are «Кадры»'s own (FramesPanel.vue)
const props = defineProps<{ p: Plan; noFrames?: boolean }>()
const proj = computed(() => P.proj!)
const casting = computed(() => props.p.mode !== 'none')
const save = () => { scheduleSave(); flushSave() }
const val = (e: Event) => (e.target as HTMLInputElement).value

function setWorld(k: 'ru' | 'en', v: string) {
  const p = props.p
  p.world = { ...(p.world || {}) }
  if (k === 'ru') { p.world.ru = v; p.world.ru_dirty = true } else p.world.en = v
  save()
}
async function translate() {
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${proj.value.id}/rewrite`, { how: 'looks', scenes: [] })] } catch (e) { banner((e as Error).message) }
}
// «Нарисовать кадры всем сценам» (app/frames.py): every new scene with a hero who has a photo starts from a frame
// drawn by FLUX.2 Klein - the face from the photo in the scene's place
const hasPhoto = computed(() => (props.p.cast || []).some((c: any) => c.photo || c.from_photo) || !!proj.value.settings.photo)
const frameScenes = computed(() => (casting.value ? props.p.scenes.filter((x) => x.kind === 'new' && x.raw == null).length : 0))
const framing = computed(() => S.jobs.some((j) => j.kind === 'frame' && (j.status === 'running' || j.status === 'queued') && j.params?.project === proj.value.id))
const unlike = computed(() => (casting.value ? unlikeOf(props.p) : []))
async function framesAll() {
  if (!confirm(t('board.look.framesAsk', { n: frameScenes.value }))) return
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${proj.value.id}/frames`, {})] } catch (e) { banner((e as Error).message) }
}
const openScene = (i: number) => { P.picked = []; P.sel = i; P.tab = 'script' }
</script>

<template>
  <template v-if="casting">
    <CastingCard :p="p" @open="openScene" />
    <div class="cc-foot">
      <div class="facts"><span><span>{{ t('board.look.style') }} · </span>{{ p.style_en }}</span><span><span>{{ t('board.look.sound') }} · </span>{{ p.audio_en }}</span></div>
      <div v-if="hasPhoto && frameScenes && !noFrames" class="acts"><button type="button" class="btn" :disabled="framing" :title="t('board.look.framesTitle')" @click="framesAll"><Icon name="spark" />{{ t('board.look.frames') }}</button>
        <button v-if="unlike.length" type="button" class="btn" :disabled="framing" :title="t('board.look.unlikeTitle', { list: unlike.map((i) => i + 1).join(', ') })" @click="redrawUnlike"><Icon name="retake" />{{ t('board.look.unlike', { n: unlike.length }) }}</button>
        <HelpQ id="look" term="Нарисовать кадры всем сценам" /></div>
      <div v-for="x in (p.cast_problems_ru || p.cast_problems || [])" :key="x" class="warn-line"><Icon name="warn" :size="14" />{{ x }}</div>
    </div>
  </template>
  <section v-else class="look noimg">
    <div><div class="row"><b>{{ t('board.look.world') }}</b><HelpQ id="look" term="Кастинг" /><span class="pill"><Icon name="lock" :size="14" />{{ t('board.look.verbatim') }}</span>
        <span>{{ t('board.look.noPeople') }}</span>
        <span style="flex:1" />
        <button type="button" class="ghost" :aria-pressed="P.editLook" @click="P.editLook = !P.editLook">{{ P.editLook ? t('board.look.done') : t('board.look.edit') }}</button>
        <button v-if="!P.editLook" type="button" class="ghost" :aria-pressed="P.showEn" :title="t('board.look.enTitle')" @click="P.showEn = !P.showEn">EN</button></div>
      <template v-if="!P.editLook">
        <p style="white-space:pre-line">{{ p.world?.ru || '' }}</p><p v-if="P.showEn" class="en" style="white-space:pre-line">{{ p.world?.en || '' }}</p>
      </template>
      <div v-else class="look-form">
        <label><span class="lbl">{{ t('board.look.worldText') }}</span><textarea class="field-in" rows="3" :value="p.world?.ru || ''" @change="setWorld('ru', val($event))" /></label>
        <details><summary class="lbl">{{ t('board.look.enAsSent') }}</summary><textarea class="field-in" rows="3" :value="p.world?.en || ''" @change="setWorld('en', val($event))" /></details>
        <button v-if="p.world?.ru_dirty" type="button" class="btn" @click="translate"><Icon name="spark" />{{ t('board.look.updatePrompt') }}</button>
      </div>
      <div class="facts"><span><span>{{ t('board.look.style') }} · </span>{{ p.style_en }}</span><span><span>{{ t('board.look.sound') }} · </span>{{ p.audio_en }}</span></div>
    </div>
  </section>
</template>
