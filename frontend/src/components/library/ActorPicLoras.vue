<script setup lang="ts">
// «LoRA для <модель>» on the actor's form: the LoRA
// one picture model draws the actor's own pictures with - Krea 2 for the photo, FLUX.2 Klein for the sheet, the tries and
// (when chosen) the photo. The same chip and the same «+ LoRA» list as «LoRA картинок» of a video (LoraChip, LoraAdd),
// fed from the catalogue with this model's LoRA only. The picks are the form's (pic_loras), saved with the actor.
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import LoraChip from '../LoraChip.vue'
import LoraAdd from '../LoraAdd.vue'
import { C, catalogLib, clampStrength, entryOf, loadCatalog, familyName } from '../../lib/loraCatalog'
import type { PicLoras } from '../../lib/library'

type Pic = { id: string; name: string; strength: number }
const props = defineProps<{ model: 'krea' | 'moss' | 'flux2'; picks: PicLoras; label?: string; disabled?: boolean }>()
const emit = defineEmits<{ change: [list: Pic[]] }>()
const { t } = useI18n()
onMounted(() => loadCatalog())

const list = computed<Pic[]>(() => props.picks[props.model] || [])
const name = (x: Pic) => entryOf(props.model, x.id)?.name || x.name || x.id
const total = computed(() => catalogLib(props.model, t).length)
const groups = computed(() => [{ key: props.model, items: catalogLib(props.model, t).filter((l) => !list.value.some((x) => x.id === l.id)), total: total.value }])
const model = computed(() => familyName(props.model))
const set = (next: Pic[]) => emit('change', next)
const add = (_k: string, l: { id: string; name: string; strength?: number }) => set([...list.value, { id: l.id, name: l.name, strength: l.strength ?? 0.8 }])
const strength = (i: number, v: number) => set(list.value.map((x, j) => (j === i ? { ...x, strength: clampStrength(v) } : x)))
const remove = (i: number) => set(list.value.filter((_, j) => j !== i))
</script>

<template>
  <div class="apl">
    <div class="apl-row">
      <span class="apl-lb">{{ label || t('actorform.loraFor', { model }) }}</span>
      <LoraChip v-for="(x, i) in list" :key="x.id" :name="name(x)" :strength="x.strength" @update:strength="strength(i, $event)" @remove="remove(i)" />
      <LoraAdd v-if="total" :groups="groups" :more="!!list.length" :disabled="disabled" :label="t('actorform.loraAdd', { model })" @pick="add" />
    </div>
    <p v-if="C.loaded && !total" class="lib-note">{{ t('actorform.loraNone', { model }) }} <router-link to="/library/loras">{{ t('actorform.loraCatalog') }}</router-link></p>
  </div>
</template>
