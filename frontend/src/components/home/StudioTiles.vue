<script setup lang="ts">
// «Профи»: the other ways in, one quiet line of links at the bottom of the home: the
// clip's whole form, the beat clip's, an actor from a photo (the Library), a storyboard of
// one's own prompts (also the «Сценарий» step's «я сам»). The canvas templates and the Lab are the door at the bottom (DoorLine.vue).
import { nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const router = useRouter()
const { t } = useI18n()
const WAYS = ['clip', 'beat', 'actor', 'prompts'] as const
async function go(k: string) {
  if (k === 'actor') { router.push('/library/actors/new'); return }
  h.panel = k === 'prompts' ? 'manual' : k === 'beat' ? 'beat' : 'clip'
  await nextTick()
  document.getElementById('hv-panel')?.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}
</script>

<template>
  <nav class="fl-other h3-others" :aria-label="t('home3.more')">
    <span>{{ t('home3.more') }}:</span>
    <button v-for="k in WAYS" :key="k" type="button" class="link-btn" :aria-expanded="['clip', 'beat', 'prompts'].includes(k) ? h.panel === (k === 'prompts' ? 'manual' : k) : undefined" @click="go(k)">{{ t(`flow.other.${k}`) }}</button>
    <span class="hv-mu">{{ t('flow.otherNote') }}</span>
  </nav>
</template>
