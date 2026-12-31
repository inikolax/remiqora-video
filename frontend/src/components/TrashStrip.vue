<script setup lang="ts">
// A video opened by a direct link while it is in the trash: said, with the way back. Floats, so the one-window
// screens (the storyboard, the canvas, the montage) keep their height.
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import Icon from './Icon.vue'
import { SH, loadShelf, restore } from '../lib/shelf'

const { t } = useI18n()
const route = useRoute()
const pid = computed(() => (['board', 'video', 'graph', 'gedit', 'edit', 'gmontage'].includes(String(route.name)) ? String(route.params.id || '') : ''))
watch(pid, (id) => { if (id) loadShelf() }, { immediate: true })
</script>

<template>
  <div v-if="pid && SH.trashed.includes(pid)" class="trash-strip" role="status">
    <Icon name="trash" /><span>{{ t('organize.strip') }}</span>
    <button type="button" class="btn" @click="restore([pid])">{{ t('organize.undo') }}</button>
  </div>
</template>

<style scoped>
.trash-strip { position: fixed; left: 50%; bottom: 14px; transform: translateX(-50%); z-index: 40; display: flex; align-items: center; gap: 10px; max-width: calc(100vw - 24px); padding: 8px 8px 8px 14px; border-radius: 12px; border: 1px solid var(--warn); background: var(--panel); color: var(--text); font-size: 14px; white-space: nowrap; box-shadow: 0 10px 30px rgba(0, 0, 0, .5); }
</style>
