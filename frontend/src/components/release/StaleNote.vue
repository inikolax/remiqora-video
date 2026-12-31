<script setup lang="ts">
// A made thing that no longer belongs to the video: why, and (the slot) the one button that makes it again.
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import type { Stale } from '../../lib/release'

defineProps<{ stale: Stale }>()
const { t } = useI18n()
</script>

<template>
  <div class="stale" role="status"><Icon name="warn" :size="14" /><span>{{ t(`release.stale.${stale.reason}`, { file: stale.file || '' }) }}</span><slot /></div>
</template>

<style scoped>
.stale { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 8px; color: var(--warn); font-size: 13px; line-height: 1.45; }
.stale span { overflow-wrap: anywhere; min-width: 0; }
.stale svg { flex: none; }
.stale :deep(.btn) { min-height: 32px; font-size: 13px; }
</style>
