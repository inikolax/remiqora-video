<script setup lang="ts">
// «Монтаж» on the video's screen (what the video page showed after the shooting): the assembled video in its player,
// «Скачать MP4», «Открыть папку», «Открыть монтаж» (the cutting room, #/p/<id>/edit), the storyboard as a graph, and
// behind «Ещё» the other quality's shooting (one click there was a half-hour job, so it asks first). Its side opens with
// the result said plainly - «Ролик готов» and its facts (length, quality, size, scenes) - then the one main action.
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import SendTo from '../SendTo.vue'
import ShootConfirm from '../board/ShootConfirm.vue'
import { banner, videoModel } from '../../lib/store'
import { api } from '../../lib/api'
import { P, file, outLabel } from '../../lib/project'
import { useShots } from '../../lib/shots'
import { QL } from '../../lib/consts'
import { mins, mmss } from '../../lib/format'
import type { Plan } from '../../lib/types'

const props = defineProps<{ p: Plan }>()
const { t } = useI18n()
const vid = ref<HTMLVideoElement | null>(null)
const { q, saved, job, run, last } = useShots(() => P.proj!.id)
const out = computed(() => (P.proj ? outLabel(P.proj.settings) : ''))
const asShot = computed(() => out.value === t('video.asShot'))
const src = computed(() => {
  const sv = saved.value
  return !run.value && sv && (sv.video_up || sv.video) && !(last.value && last.value.status === 'error') ? sv.video_up || sv.video : null
})
const mp4Name = computed(() => `${P.proj?.name || t('video.file')}${saved.value?.out_tag ? '_' + saved.value.out_tag : ''}.mp4`)
const openDir = () => api(`/api/projects/${P.proj!.id}/open`, { method: 'POST' }).catch((e) => banner(e.message))
// the other quality, behind «Ещё»: its hint names the project's model and its frame
const other = computed(() => (q.value === 'draft' ? 'final' : 'draft'))
const sizeTip = (x: string) => {
  const st = P.proj?.settings, m = videoModel(st?.video_model || 'h3'), s = m?.sizes[x]
  return !m ? undefined : s && (st?.aspect || '16:9') === '16:9' ? `${s.w}×${s.h}, ${m.name}` : m.name
}
// the scenes in it: without those that could not be shot (render.run `failed`)
const count = computed(() => props.p.scenes.length - (saved.value?.complete === false ? saved.value.failed?.length || 0 : 0))
// the result in one line: length, quality and size, the scenes
const facts = computed(() => {
  const sv = saved.value as (Record<string, any> | null)
  return [sv?.duration ? mmss(sv.duration) : '', QL[q.value], !asShot.value ? out.value : '', t('flow5.scenes', { n: count.value }, count.value)].filter(Boolean)
})
const more = ref(false)
const ask = ref<string | null>(null)
</script>

<template>
  <div class="vfin">
    <div class="player" :style="{ aspectRatio: (P.proj!.settings.aspect || '16:9').replace(':', ' / ') }">
      <video ref="vid" :src="src ? file(src) : undefined" controls playsinline />
      <!-- the frame the player stands on, to a new idea or the lab (SendTo.vue) -->
      <SendTo v-if="src" class="sd-send" :video="() => vid" /><div class="player-note">{{ src ? '' : run ? t('video.firstShooting') : t('flow.v.editNone') }}</div></div>
    <div class="vfin-side">
      <div class="vfin-head">
        <h3>{{ src ? t('flow5.readyH') : run ? t('flow5.goingH') : t('flow5.noneH') }}</h3>
        <p v-if="src" class="vfin-facts"><span v-for="x in facts" :key="x">{{ x }}</span></p>
      </div>
      <div class="acts">
        <a v-if="saved && saved.video" class="primary vfin-dl" :href="file(saved.video_up || saved.video)" :download="mp4Name"><Icon name="download" :size="18" /><span class="p-lbl"><b>{{ t('video.downloadMp4') }}</b><small>{{ QL[q] }}{{ !asShot ? ' · ' + out : '' }}</small></span></a>
        <button type="button" class="btn" @click="openDir"><Icon name="folder" />{{ t('common.openFolder') }}</button>
        <router-link class="btn" :to="`/p/${P.proj!.id}/review`" :title="t('review.linkTitle')"><Icon name="play" />{{ t('review.link') }}</router-link>
        <router-link class="btn" :to="`/p/${P.proj!.id}/edit`" :title="t('video.montageTitle')"><Icon name="cut" />{{ t('flow.v.editOpen') }}</router-link>
        <router-link v-if="src" class="btn" :to="`/p/${P.proj!.id}/release`" :title="t('release.openTitle')"><Icon name="megaphone" />{{ t('release.title') }}</router-link>
        <router-link class="btn" :to="`/p/${P.proj!.id}/graph`" :title="t('flow.toCanvasTitle')"><Icon name="arrange" />{{ t('flow.toCanvas') }}</router-link>
      </div>
      <div class="vv-more"><button type="button" class="btn" :disabled="!!job" :aria-expanded="more" :title="t('video.moreTitle')" @click="more = !more">{{ t('video.more') }}{{ more ? '' : '…' }}</button>
        <button v-if="more" type="button" class="btn" :title="sizeTip(other)" @click="ask = other; more = false"><Icon name="clapper" :size="18" />{{ other === 'final' ? t('video.shootFinal') : t('video.shootDraft') }}{{ P.est && P.est[other] ? ` · ~${mins(P.est[other].seconds)}` : '' }}…</button></div>
      <span class="foot-note" style="text-align:left">{{ t('video.cacheNote') }}</span>
    </div>
    <ShootConfirm :p="props.p" :open="!!ask" :quality="ask || undefined" @close="ask = null" />
  </div>
</template>
