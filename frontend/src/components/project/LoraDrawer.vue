<script setup lang="ts">
// «Каталог LoRA»: the catalogue of the video's model - each LoRA with its type,
// trigger and its strength to add it with (the recommended one first, on the one scale); the ones already in the video
// or coming with the look or an actor say so; the other video models' LoRA are listed dimmed, «не подходит».
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import LoraChip from '../LoraChip.vue'
import { C, forFamily, loadCatalog, type Entry, type VideoLoras } from '../../lib/loraCatalog'

const props = defineProps<{ data: VideoLoras }>()
const emit = defineEmits<{ close: []; add: [l: { id: string; name: string; strength: number }, key: string] }>()
const { t } = useI18n()
const q = ref('')
const pick = ref<Record<string, number>>({})
onMounted(() => loadCatalog())
const match = (e: Entry) => !q.value.trim() || `${e.name} ${e.file} ${e.trigger}`.toLowerCase().includes(q.value.trim().toLowerCase())
const mine = computed(() => forFamily(props.data.model).filter(match))
const others = computed(() => C.list.filter((e) => e.kind === 'video' && e.model !== props.data.model && match(e)))
const row = (e: Entry) => props.data.video.find((r) => r.key === e.key)
const strengthOf = (e: Entry) => pick.value[e.key] ?? e.strength
const esc = (ev: KeyboardEvent) => { if (ev.key === 'Escape') emit('close') }
onMounted(() => document.addEventListener('keydown', esc))
onUnmounted(() => document.removeEventListener('keydown', esc))
</script>

<template>
  <Teleport to="body">
    <div class="lx-ov lx-ov-side" @mousedown.self="emit('close')">
      <aside class="lx-drawer" role="dialog" aria-modal="true" :aria-label="t('lora.video.catalog')">
        <header><h3>{{ t('lora.video.catalog') }}</h3><span class="lx-mut">{{ t('lora.video.catalogFor', { m: data.model_name }) }}</span>
          <button type="button" class="ghost lx-x" :aria-label="t('lora.dlg.close')" @click="emit('close')"><Icon name="close" /></button></header>
        <input v-model="q" class="field-in" :placeholder="t('loraset.search')" :aria-label="t('loraset.search')">
        <div class="lx-dlist">
          <div v-for="e in mine" :key="e.key" class="lx-di">
            <div class="lx-row-t"><b>{{ e.name }}</b><span class="lx-kind" :class="{ warn: !e.parsed }">{{ e.parsed ? t(`lora.type.${e.type || 'other'}`) : t('lora.unparsed') }}</span>
              <small><template v-if="e.trigger">{{ t('lora.trig', { x: '' }) }}<code>{{ e.trigger }}</code></template><template v-else>{{ t('lora.noTrig') }}</template>
                <template v-if="row(e)?.origin.kind === 'manual'"> · {{ t('lora.video.inVideo') }}</template>
                <template v-else-if="row(e) && !row(e)!.off"> · {{ t('lora.video.comes') }}</template></small></div>
            <template v-if="!row(e) || row(e)!.off">
              <LoraChip :name="e.name" :strength="strengthOf(e)" fixed @update:strength="pick[e.key] = $event" />
              <button type="button" class="btn lx-sm" @click="emit('add', { id: e.id, name: e.name, strength: strengthOf(e) }, e.key)">{{ t('lora.video.addBtn') }}</button>
            </template>
            <span v-else class="lx-str">{{ (+row(e)!.strength).toFixed(2) }}</span>
          </div>
          <p v-if="!mine.length" class="lx-mut">{{ t('loraset.empty') }}</p>
          <details v-if="others.length" class="lx-others"><summary>{{ t('lora.video.others', { n: others.length }) }}</summary>
            <div v-for="e in others" :key="e.key" class="lx-di off">
              <div class="lx-row-t"><b>{{ e.name }}</b><small>{{ t('lora.video.notFit', { m: e.model_name }) }}</small></div><span class="lx-str">—</span>
            </div></details>
        </div>
      </aside>
    </div>
  </Teleport>
</template>
