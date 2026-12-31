<script setup lang="ts">
// «LoRA персонажа» on the actor's card: the character LoRA that
// comes into a video with the actor, one per model family, each with its strength on the one scale; «+ LoRA для другой
// модели» offers the catalogue's character LoRA (and the unsorted ones) of the families not taken yet.
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import LoraChip from '../LoraChip.vue'
import LoraAdd from '../LoraAdd.vue'
import { C, attachedRows, catalogLib, clampStrength, loadCatalog, putActorLoras, type Attach } from '../../lib/loraCatalog'
import { banner } from '../../lib/store'
import type { Actor } from '../../lib/library'

const props = defineProps<{ actor: Actor & { loras?: Attach[] } }>()
const emit = defineEmits<{ reload: [] }>()
const { t } = useI18n()
const list = ref<Attach[]>([])
watch(() => props.actor, (a) => { list.value = JSON.parse(JSON.stringify(a.loras || [])) }, { immediate: true })
onMounted(() => loadCatalog())
const rows = computed(() => attachedRows(list.value))
const groups = computed(() => C.families.filter((f) => !list.value.some((a) => a.model === f.id)).map((f) => {
  const items = catalogLib(f.id, t, 'character')
  return { key: f.id, label: f.name, items, total: items.length }
}).filter((g) => g.total))
let timer: ReturnType<typeof setTimeout> | undefined
function save(now = true) {
  clearTimeout(timer)
  const go = async () => {
    try { await putActorLoras(props.actor.id, list.value); emit('reload') } catch (err) { banner((err as Error).message) }
  }
  if (now) go(); else timer = setTimeout(go, 600)   // a strength being dragged: once it stops
}
function add(fam: string, l: { id: string; strength?: number }) { list.value = [...list.value, { model: fam, id: l.id, strength: l.strength ?? 0.8 }]; save() }
function setStrength(i: number, v: number) { list.value = list.value.map((a, j) => (j === i ? { ...a, strength: clampStrength(v) } : a)); save(false) }
function remove(i: number) { list.value = list.value.filter((_, j) => j !== i); save() }
</script>

<template>
  <div class="lib-sec lx-actor"><div class="lb">{{ t('lora.actor.title') }}</div>
    <div v-for="(r, i) in rows" :key="r.model + r.id" class="lx-at">
      <div class="lx-at-t"><b>{{ r.name }}</b><small>{{ r.model_name }}<template v-if="r.trigger"> · {{ t('lora.trig', { x: '' }) }}<code>{{ r.trigger }}</code></template></small></div>
      <LoraChip :name="r.name" :strength="r.strength" @update:strength="setStrength(i, $event)" @remove="remove(i)" />
    </div>
    <p v-if="!rows.length" class="lib-note">{{ t('lora.actor.none') }}</p>
    <LoraAdd v-if="groups.length" :groups="groups" :more="!!rows.length" :label="rows.length ? t('lora.actor.addOther') : t('lora.actor.add')" @pick="add" />
    <p v-if="rows.length" class="lib-note">{{ t('lora.actor.note') }}</p>
  </div>
</template>
