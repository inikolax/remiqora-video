<script setup lang="ts">
// «Мой вид»: a ready look as its base, own words, and a style LoRA - one per
// model family, with its strength on the one scale. A video shot in this look takes the LoRA of its own model's family
// (app/lora_catalog.py); of another model - nothing, and the home says so.
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import LoraChip from '../LoraChip.vue'
import LoraAdd from '../LoraAdd.vue'
import { api, post } from '../../lib/api'
import { L, loadLooks, type MyLook } from '../../lib/looks'
import { C, attachedRows, catalogLib, clampStrength, loadCatalog, type Attach } from '../../lib/loraCatalog'
import { banner } from '../../lib/store'

const props = defineProps<{ look: MyLook | null; base?: string }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const { t } = useI18n()
const name = ref(props.look?.name || '')
const base = ref(props.look?.base || props.base || 'live_cinema')
const own = ref(props.look?.own || '')
const loras = ref<Attach[]>(JSON.parse(JSON.stringify(props.look?.loras || [])))
const busy = ref(false)
onMounted(() => loadCatalog())

const bases = computed(() => L.looks.filter((x) => x.id !== 'auto'))
const drawn = computed(() => !!L.looks.find((x) => x.id === base.value)?.needs_frame)
const rows = computed(() => attachedRows(loras.value))
// the families a style LoRA can still be added for (one per family)
const groups = computed(() => C.families.filter((f) => !loras.value.some((a) => a.model === f.id)).map((f) => {
  const items = catalogLib(f.id, t, 'style')
  return { key: f.id, label: f.name, items, total: items.length }
}).filter((g) => g.total))
function add(fam: string, l: { id: string; strength?: number }) { loras.value = [...loras.value, { model: fam, id: l.id, strength: l.strength ?? 0.8 }] }
const setStrength = (i: number, v: number) => { loras.value = loras.value.map((a, j) => (j === i ? { ...a, strength: clampStrength(v) } : a)) }
const remove = (i: number) => { loras.value = loras.value.filter((_, j) => j !== i) }

async function save() {
  busy.value = true   // no name: the server says «Назовите свой вид»
  try {
    const body = { name: name.value.trim(), base: base.value, own: own.value.trim(), loras: loras.value }
    if (props.look) await api(`/api/looks/mine/${encodeURIComponent(props.look.id)}`, { method: 'PUT', body })
    else await post('/api/looks/mine', body)
    await loadLooks(true)
    banner(t('lora.looks.saved', { x: body.name }), 'info')
    emit('saved')
  } catch (err) { banner((err as Error).message) } finally { busy.value = false }
}
const esc = (ev: KeyboardEvent) => { if (ev.key === 'Escape') emit('close') }
onMounted(() => document.addEventListener('keydown', esc))
onUnmounted(() => document.removeEventListener('keydown', esc))
</script>

<template>
  <Teleport to="body">
    <div class="lx-ov" @mousedown.self="emit('close')">
      <div class="lx-dlg" role="dialog" aria-modal="true" :aria-label="look?.name || t('lora.looks.dlgNew')">
        <div class="lx-hd"><h2>{{ look?.name || t('lora.looks.dlgNew') }}</h2><span class="lx-kind">{{ t('lora.looks.kind') }}</span>
          <button type="button" class="ghost lx-x" :aria-label="t('lora.dlg.close')" @click="emit('close')"><Icon name="close" /></button></div>
        <div class="lx-bd">
          <div class="lx-r"><span>{{ t('lora.looks.name') }}</span><div class="lx-v"><input v-model="name" class="field-in lx-grow" maxlength="60" :placeholder="t('lora.looks.namePh')" :aria-label="t('lora.looks.name')"></div></div>
          <div class="lx-r"><span>{{ t('lora.looks.baseL') }}</span><div class="lx-v">
            <select v-model="base" class="field-in" :aria-label="t('lora.looks.baseL')"><option v-for="x in bases" :key="x.id" :value="x.id">{{ x.name }}</option></select>
            <span class="lx-note">{{ t('lora.looks.baseNote') }}</span></div></div>
          <div class="lx-r"><span>{{ t('lora.looks.ownL') }}</span><div class="lx-v"><textarea v-model="own" class="field-in lx-grow" rows="2" maxlength="600" :placeholder="t('lora.looks.ownPh')" :aria-label="t('lora.looks.ownL')" /></div></div>
          <div class="lx-r"><span>{{ t('lora.looks.how') }}</span><div class="lx-v"><b>{{ drawn ? t('lora.looks.howDrawn') : t('lora.looks.howShot') }}</b><span class="lx-note">{{ t('lora.looks.howNote') }}</span></div></div>
          <div class="lx-r"><span>{{ t('lora.looks.lora') }}</span><div class="lx-v lx-col">
            <div v-for="(r, i) in rows" :key="r.model + r.id" class="lx-at">
              <div class="lx-at-t"><b>{{ r.name }}</b><small>{{ r.model_name }}<template v-if="r.trigger"> · {{ t('lora.trig', { x: '' }) }}<code>{{ r.trigger }}</code></template></small></div>
              <LoraChip :name="r.name" :strength="r.strength" @update:strength="setStrength(i, $event)" @remove="remove(i)" />
            </div>
            <LoraAdd v-if="groups.length" :groups="groups" :more="!!rows.length" :label="t('lora.looks.addLora')" @pick="add" />
            <span class="lx-note">{{ t('lora.looks.loraNote') }}</span></div></div>
        </div>
        <div class="lx-ft">
          <button type="button" class="btn lx-main" :disabled="busy" @click="save">{{ t('lora.looks.save') }}</button>
          <button type="button" class="btn" @click="emit('close')">{{ t('lora.dlg.cancel') }}</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
