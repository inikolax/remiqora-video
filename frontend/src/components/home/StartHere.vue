<script setup lang="ts">
// «С чего начать»: the heading and «Идеи для ролика | Готовые холсты». The ideas are
// IdeaWall.vue (GET /api/ideas, lib/ideas.ts); the canvases are the canvas templates (CanvasChips.vue). Without ideas
// (the request failed or brought none) the switch goes and the canvases show.
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import IdeaWall from './IdeaWall.vue'
import CanvasChips from './CanvasChips.vue'
import { IDEAS, loadIdeas } from '../../lib/ideas'

const { t } = useI18n()
const tab = ref<'ideas' | 'cans'>('ideas')
const noIdeas = computed(() => IDEAS.state === 'error')
const shown = computed(() => (noIdeas.value ? 'cans' : tab.value))
onMounted(() => { loadIdeas() })
</script>

<template>
  <section class="h3-sec" aria-labelledby="h3-start-h">
    <div class="h3-sech">
      <h2 id="h3-start-h">{{ t('homemodes.startH') }}</h2>
      <div v-if="!noIdeas" class="h3-seg" role="group" :aria-label="t('home3.tabsAria')">
        <button type="button" :aria-pressed="shown === 'ideas'" aria-controls="h3-tab" @click="tab = 'ideas'">{{ t('home3.tabIdeas') }}</button>
        <button type="button" :aria-pressed="shown === 'cans'" aria-controls="h3-tab" @click="tab = 'cans'">{{ t('home3.tabCans') }}</button>
      </div>
    </div>
    <div id="h3-tab">
      <template v-if="shown === 'ideas'">
        <p v-if="IDEAS.state !== 'ok'" class="h3-wait" role="status"><i class="spin" /> {{ t('home3.loading') }}</p>
        <IdeaWall v-else />
      </template>
      <CanvasChips v-else bare />
    </div>
  </section>
</template>
