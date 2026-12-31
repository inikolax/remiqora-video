<script setup lang="ts">
// «Просто | Профи»: the home's two views of one form. A group of two toggle buttons (arrows move between them).
import { useI18n } from 'vue-i18n'

defineProps<{ modelValue: 'easy' | 'pro' }>()
const emit = defineEmits<{ 'update:modelValue': [m: 'easy' | 'pro'] }>()
const { t } = useI18n()
function arrow(e: KeyboardEvent, m: 'easy' | 'pro') {
  const to = (e.key === 'ArrowLeft' || e.key === 'ArrowUp') ? 'easy' : (e.key === 'ArrowRight' || e.key === 'ArrowDown') ? 'pro' : null
  if (!to || to === m) return
  e.preventDefault()
  emit('update:modelValue', to)
  ;((e.currentTarget as HTMLElement).parentElement?.querySelector(`[data-m="${to}"]`) as HTMLElement | null)?.focus()
}
</script>

<template>
  <div class="hv-seg" role="group" :aria-label="t('homemodes.modeLabel')">
    <button v-for="m in (['easy', 'pro'] as const)" :key="m" type="button" :data-m="m" :aria-pressed="modelValue === m" :title="t(`homemodes.${m}Title`)"
      @click="emit('update:modelValue', m)" @keydown="arrow($event, m)">{{ t(`homemodes.${m}`) }}</button>
  </div>
</template>
