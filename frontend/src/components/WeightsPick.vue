<script setup lang="ts">
// Which main weights a video model shoots with: the official file or the user's own found in the weights folders. `slotView`
// is the model's main slot as app/models_page.py slot_view gives it. On «Общие» (SettingsGeneral.vue) and on the model's
// card (SettingsView.vue).
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpQ from './HelpQ.vue'
import Icon from './Icon.vue'
import { gb } from '../lib/format'

const { t } = useI18n()
const props = defineProps<{ name: string; slotView: Record<string, any> }>()
const emit = defineEmits<{ pick: [file: string] }>()
const files = computed(() => props.slotView.files as Record<string, any>[])
const listed = computed(() => files.value.some((f) => f.selected))
// the speed-up LoRA the choice shoots with, or that it is inside already (H3 and LTX 2.3): known only by the file's name
const speed = computed(() => props.slotView.speed as { mark: string; lora: string; inside: boolean } | null)
const official = computed(() => files.value.some((f) => f.selected && f.repo))
// `repo`: a file with a known source is the official one
const label = (f: Record<string, any>) => (f.repo ? t('settings.weightsOfficial', { name: props.name }) : f.name.replace(/\.safetensors$/i, ''))
  + (f.installed ? (f.gb ? ` · ${gb(f.gb)} ${t('common.gb')}` : '') : ` · ${t('settings.defMissing')}`)
</script>

<template>
  <label class="set-field"><span class="lbl">{{ t('settings.weightsOf', { name }) }} <HelpQ id="settings" term="Веса видеомоделей" :title="t('settings.weights')" /></span>
    <select class="field-in" :value="slotView.current" @change="emit('pick', ($event.target as HTMLSelectElement).value)">
      <option v-if="!listed" :value="slotView.current" disabled>{{ slotView.current }} · {{ t('settings.defMissing') }}</option>
      <option v-for="f in files" :key="f.name" :value="f.name" :disabled="!f.installed && !f.selected">{{ label(f) }}</option></select>
    <span v-if="!slotView.ok" class="warn-line" role="alert"><Icon name="warn" :size="14" />{{ t('settings.weightsGone') }}</span>
    <span v-else-if="speed" class="muted">{{ t(speed.inside ? 'settings.weightsInside' : official ? 'settings.weightsLora' : 'settings.weightsLoraOwn', speed) }}</span></label>
</template>
