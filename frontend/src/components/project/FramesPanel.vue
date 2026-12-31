<script setup lang="ts">
// «Кадры» on the video's screen: the first frame of every scene that starts anew - drawn (FLUX.2 Klein, app/frames.py),
// the user's picture, or none (shot from the text); a continuation needs none, it starts from the scene before. A frame
// is marked when it is not like the hero (frame.ok false) or old: drawn in the place's picture before (frame.place) or
// with the hero's portrait before (frame.hero_stale). «Нарисовать кадры всем сценам», «Перерисовать непохожие» and
// «Перерисовать устаревшие» start one job each; a card opens its scene under «Сценарий».
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import { S, banner } from '../../lib/store'
import { post } from '../../lib/api'
import { P, file, flushSave } from '../../lib/project'
import { downloadSheet } from '../../lib/sheet'
import { redrawUnlike, unlikeOf } from '../../lib/shoot'
import { mins } from '../../lib/format'
import type { Plan, Scene } from '../../lib/types'

const props = defineProps<{ p: Plan }>()
// «Лист раскадровки» (app/sheet.py): made on the press from what is saved
const making = ref<'png' | 'pdf' | ''>('')
async function sheet(kind: 'png' | 'pdf') {
  making.value = kind
  try { await flushSave(); await downloadSheet(P.proj!.id, kind) } catch (e) { banner((e as Error).message) }
  making.value = ''
}
const emit = defineEmits<{ scene: [number] }>()
const { t } = useI18n()
const f = computed(() => (P.flow?.steps || []).find((x) => x.id === 'frames') || null)
const framing = computed(() => S.jobs.some((j) => j.kind === 'frame' && (j.status === 'running' || j.status === 'queued') && j.params?.project === P.proj?.id))
const isRaw = (s: Scene) => s.raw !== undefined && s.raw !== null
const placeOf = (s: Scene) => (props.p.places || []).find((x: any) => x.id === s.place)
const drawn = (s: Scene) => (s.start_photo || '').startsWith('frame_')
function note(s: Scene): { text: string; tone: string } {
  if (s.kind !== 'new' || isRaw(s)) {
    const src = s.from ? props.p.scenes.findIndex((x) => x.id === s.from) : s.index - 1
    return { text: t('flow.v.fr.cont', { n: Math.max(0, src) + 1 }), tone: '' }
  }
  if (!s.start_photo) return { text: t('flow.v.fr.none'), tone: '' }
  if (drawn(s) && s.frame?.hero_stale) return { text: t('flow.v.fr.staleHero'), tone: 'old' }
  const pl = placeOf(s)
  if (drawn(s) && !props.p.places_off && pl?.photo && s.frame?.place && s.frame.place !== pl.photo) return { text: t('flow.v.fr.stalePlace'), tone: 'old' }
  if (drawn(s) && s.frame?.ok === false) return { text: t('flow.v.fr.unlike'), tone: 'old' }
  return { text: drawn(s) ? t('flow.v.fr.drawn') : t('flow.v.fr.own'), tone: drawn(s) ? 'like' : '' }
}
const newScenes = computed(() => props.p.scenes.filter((s) => s.kind === 'new' && !isRaw(s)).length)
const unlike = computed(() => (props.p.mode === 'none' ? [] : unlikeOf(props.p)))
const staleAt = computed(() => (f.value?.stale_at || []) as number[])
async function framesAll() {
  if (!confirm(t('board.look.framesAsk', { n: newScenes.value }))) return
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${P.proj!.id}/frames`, {})] } catch (e) { banner((e as Error).message) }
}
async function redrawStale() {
  await flushSave()
  try { S.jobs = [...S.jobs, await post(`/api/projects/${P.proj!.id}/frames`, { scenes: staleAt.value })] } catch (e) { banner((e as Error).message) }
}
</script>

<template>
  <div class="fp">
    <div class="fp-acts">
      <button v-if="staleAt.length" type="button" class="btn acc" :disabled="framing" @click="redrawStale"><Icon name="retake" />{{ t('flow.v.fr.redrawStale') }} · ≈ {{ mins(f?.secs || 0) }}</button>
      <button v-if="f?.state !== 'off' && newScenes" type="button" class="btn" :disabled="framing" :title="t('board.look.framesTitle')" @click="framesAll"><Icon name="spark" />{{ t('board.look.frames') }}</button>
      <button v-if="unlike.length" type="button" class="btn" :disabled="framing" :title="t('board.look.unlikeTitle', { list: unlike.map((i) => i + 1).join(', ') })" @click="redrawUnlike"><Icon name="retake" />{{ t('board.look.unlike', { n: unlike.length }) }}</button>
      <router-link v-if="p.scenes.length" class="btn" :to="`/p/${P.proj!.id}/storyboard`" :title="t('storyboard.linkTitle')"><Icon name="grid" />{{ t('storyboard.link') }}</router-link>
      <HelpQ id="look" term="Нарисовать кадры всем сценам" />
      <span v-if="p.scenes.length" class="fp-sheet" role="group" :aria-label="t('journal.sheet.title')" :title="t('journal.sheet.hint')">
        <span><i v-if="making" class="spin" /><Icon v-else name="download" :size="16" />{{ t('journal.sheet.title') }}</span>
        <button type="button" class="btn" :disabled="!!making" :aria-label="t('journal.sheet.png')" @click="sheet('png')">PNG</button>
        <button type="button" class="btn" :disabled="!!making" :aria-label="t('journal.sheet.pdf')" @click="sheet('pdf')">PDF</button>
      </span>
    </div>
    <p v-if="f?.state === 'off'" class="muted">{{ t('flow.v.fr.notNeeded') }}</p>
    <div class="fp-grid">
      <button v-for="s in p.scenes" :key="s.id || s.index" type="button" class="fp-card" :title="t('flow.v.fr.open')" @click="emit('scene', s.index)">
        <img v-if="s.kind === 'new' && !isRaw(s) && s.start_photo" :src="file(s.start_photo)" alt="" loading="lazy">
        <span v-else class="fp-empty"><Icon :name="s.kind === 'continue' ? 'forward' : 'image'" :size="20" /></span>
        <span class="fp-b"><b>{{ t('flow.v.fr.scene', { n: s.index + 1 }) }}</b><small :class="note(s).tone">{{ note(s).text }}</small></span>
      </button>
    </div>
  </div>
</template>
