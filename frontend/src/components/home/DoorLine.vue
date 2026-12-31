<script setup lang="ts">
// The door at the bottom of the home (both modes): «Хотите собрать сами, по шагам?» -
// the canvas and its templates (the templates window, as CanvasChips «Все шаблоны» opened it: a pick makes the graph with the
// home's frame and model), the Lab's one scene, and «Видео → видео» (an empty canvas: the node is added there).
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import TemplatesModal from '../graph/TemplatesModal.vue'
import { post } from '../../lib/api'
import { banner } from '../../lib/store'
import type { Tpl } from '../../lib/templates'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const router = useRouter()
const { t } = useI18n()
const modal = ref(false)
const busy = ref(false)
async function create(tp: Tpl | null) {
  if (busy.value) return
  busy.value = true
  try {
    const r = await post('/api/graphs', { name: tp?.name || t('idea.graph'), aspect: h.aspect, template: tp?.id || null, video_model: h.videoId })
    modal.value = false
    router.push(`/g/${r.project}`)
  } catch (e) { banner((e as Error).message); busy.value = false }
}
</script>

<template>
  <nav class="pt-door" :aria-label="t('homedoor.aria')">
    <span>{{ t('homedoor.ask') }}</span>
    <button type="button" :disabled="busy" @click="modal = true">{{ t('homedoor.canvas') }}</button>
    <button type="button" @click="router.push('/lab')">{{ t('homedoor.lab') }}</button>
    <button type="button" :disabled="busy" :title="t('homedoor.v2vTitle')" @click="create(null)">{{ t('homedoor.v2v') }}</button>
    <TemplatesModal :open="modal" mode="new" :model="h.videoId" @close="modal = false" @pick="create" />
  </nav>
</template>
