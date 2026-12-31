<script setup lang="ts">
// An actor's picture that opens the global viewer: a real button (keyboard: Enter / Space), a zoom-in cursor, and a small
// magnifier on hover and focus. The caller opens the viewer (`open`), so it can pass the whole actor's list.
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'

defineProps<{ src: string; alt: string }>()
defineEmits<{ open: [] }>()
const { t } = useI18n()
</script>

<template>
  <button type="button" class="lib-zoom" :aria-label="t('library.zoomOf', { what: alt })" :title="t('library.zoomTitle')" @click="$emit('open')">
    <img :src="src" :alt="alt" loading="lazy">
    <span class="lib-zoom-ic" aria-hidden="true"><Icon name="search" :size="16" /></span>
  </button>
</template>
