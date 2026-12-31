<script setup lang="ts">
// «Смотреть подряд»: the playlist's finished videos one after another.
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpModal from '../help/HelpModal.vue'
import Icon from '../Icon.vue'

const props = defineProps<{ open: boolean; title: string; videos: Record<string, any>[]; skipped: number; start?: string }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
// by id, not by place: the list may change behind the window (a new shot, a reorder)
const now = ref('')
const at = computed(() => Math.max(0, props.videos.findIndex((v) => v.id === now.value)))
const cur = computed(() => props.videos[at.value])
watch(() => props.open, (on) => { if (on) now.value = props.start || props.videos[0]?.id || '' }, { immediate: true })
const go = (i: number) => { const v = props.videos[i]; if (v) now.value = v.id }
</script>

<template>
  <HelpModal :open="open" :title="title" icon="list" wide @close="emit('close')">
    <div v-if="cur" class="pl-play">
      <video :key="cur.id" :src="cur.video_url" controls autoplay playsinline :aria-label="cur.name" @ended="go(at + 1)" />
      <div class="pl-ctl">
        <button type="button" class="btn" :disabled="at === 0" @click="go(at - 1)"><Icon name="back" />{{ t('organize.prev') }}</button>
        <span aria-live="polite"><b>{{ t('organize.position', { i: at + 1, n: videos.length }) }}</b> {{ cur.name }}</span>
        <button type="button" class="btn" :disabled="at >= videos.length - 1" @click="go(at + 1)">{{ t('organize.next') }}<Icon name="forward" /></button>
      </div>
      <p v-if="skipped" class="lib-note">{{ t('organize.skippedN', skipped) }}</p>
      <ol class="pl-queue">
        <li v-for="(v, i) in videos" :key="v.id"><button type="button" :class="{ on: i === at }" :aria-current="i === at ? 'true' : undefined" @click="go(i)">{{ v.name }}</button></li>
      </ol>
    </div>
  </HelpModal>
</template>
