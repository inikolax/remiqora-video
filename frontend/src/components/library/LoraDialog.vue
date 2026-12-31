<script setup lang="ts">
// The catalogue record of one LoRA: the studio read the file - the model (by its
// folder) and the trigger when the file has one; the user names only what a file cannot tell: the name, the type, the
// trigger and whether the studio inserts it, the strength on the one scale, what it is attached to.
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import LoraChip from '../LoraChip.vue'
import { TYPES, forgetRecord, saveRecord, type Entry, type LoraType } from '../../lib/loraCatalog'
import { L } from '../../lib/looks'
import { banner } from '../../lib/store'
import type { Actor } from '../../lib/library'

const props = defineProps<{ entry: Entry; actors: Actor[] }>()
const emit = defineEmits<{ close: []; saved: [e: Entry] }>()
const { t } = useI18n()
const e = props.entry
const name = ref(e.name)
const type = ref<LoraType>((e.type || (e.model === 'krea' || e.model === 'flux2' ? 'style' : 'style')) as LoraType)
const trigger = ref(e.trigger)
const insert = ref(e.parsed ? e.insert_trigger : e.insert_default)
const strength = ref(e.strength)
const at0 = e.attached[0]
const attach = ref<'none' | 'look' | 'actor'>(at0 ? at0.kind : 'none')
const target = ref(at0?.id || '')
const busy = ref(false)
const canLook = computed(() => type.value === 'style')
const canActor = computed(() => type.value === 'character')
const targets = computed(() => (attach.value === 'look' ? L.mine.map((m) => ({ id: m.id, name: m.name })) : props.actors.map((a) => ({ id: a.id, name: a.name }))))

function setType(x: LoraType) {
  type.value = x
  if ((attach.value === 'look' && x !== 'style') || (attach.value === 'actor' && x !== 'character')) attach.value = 'none'
}
function setAttach(x: 'none' | 'look' | 'actor') {
  attach.value = x
  if (x !== 'none' && !targets.value.some((o) => o.id === target.value)) target.value = targets.value[0]?.id || ''
}
async function save() {
  if (attach.value !== 'none' && !target.value) return
  busy.value = true
  try {
    const r = await saveRecord({ model: e.model, id: e.id, name: name.value.trim(), type: type.value, trigger: trigger.value.trim(), insert_trigger: insert.value,
      strength: strength.value, attach: { kind: attach.value, id: attach.value === 'none' ? '' : target.value } })
    banner(t('lora.dlg.saved', { x: r.name }), 'info')
    emit('saved', r)
  } catch (err) { banner((err as Error).message) } finally { busy.value = false }
}
async function forget() {
  if (!confirm(t('lora.dlg.forgetAsk', { x: e.name }))) return
  try { await forgetRecord(e.model, e.id); emit('close') } catch (err) { banner((err as Error).message) }
}
const esc = (ev: KeyboardEvent) => { if (ev.key === 'Escape') emit('close') }
onMounted(() => document.addEventListener('keydown', esc))
onUnmounted(() => document.removeEventListener('keydown', esc))
</script>

<template>
  <Teleport to="body">
    <div class="lx-ov" @mousedown.self="emit('close')">
      <div class="lx-dlg" role="dialog" aria-modal="true" :aria-label="e.file">
        <div class="lx-hd"><h2>{{ e.parsed ? e.name : e.file }}</h2>
          <span class="lx-kind" :class="{ warn: !e.parsed }">{{ e.parsed ? t(`lora.type.${e.type || 'other'}`) : t('lora.unparsed') }}</span>
          <button type="button" class="ghost lx-x" :aria-label="t('lora.dlg.close')" @click="emit('close')"><Icon name="close" /></button></div>
        <div class="lx-bd">
          <div class="lx-r"><span>{{ t('lora.dlg.name') }}</span><div class="lx-v"><input v-model="name" class="field-in lx-grow" maxlength="120" :aria-label="t('lora.dlg.name')"></div></div>
          <div class="lx-r"><span>{{ t('lora.dlg.model') }}</span><div class="lx-v"><b>{{ e.model_name }}</b><span class="lx-note">{{ t('lora.dlg.modelNote') }} · <code>{{ e.folder ? e.folder + '/' : '' }}{{ e.file }}</code></span>
            <span v-if="e.verdict === 'warn' && e.note" class="lx-note warn"><Icon name="warn" :size="13" /> {{ e.note }}</span></div></div>
          <div class="lx-r"><span>{{ t('lora.dlg.type') }}</span><div class="lx-v">
            <span class="lx-seg" role="radiogroup" :aria-label="t('lora.dlg.type')"><button v-for="x in TYPES" :key="x" type="button" role="radio" :aria-checked="type === x" @click="setType(x)">{{ t(`lora.typeCap.${x}`) }}</button></span>
            <span class="lx-note">{{ t('lora.dlg.typeNote') }}</span></div></div>
          <div class="lx-r"><span>{{ t('lora.dlg.trigger') }}</span><div class="lx-v">
            <input v-model="trigger" class="field-in lx-grow" maxlength="600" :placeholder="t('lora.dlg.trigPh')" :aria-label="t('lora.dlg.trigger')">
            <span class="lx-seg" role="radiogroup" :aria-label="t('lora.dlg.trigger')"><button type="button" role="radio" :aria-checked="insert" @click="insert = true">{{ t('lora.dlg.insert') }}</button><button type="button" role="radio" :aria-checked="!insert" @click="insert = false">{{ t('lora.dlg.self') }}</button></span>
            <span v-if="e.trigger_file && e.trigger_file !== trigger" class="lx-note">{{ t('lora.dlg.trigFrom', { x: e.trigger_file }) }} <button type="button" class="lx-link" @click="trigger = e.trigger_file">↺</button></span>
            <span class="lx-note">{{ t('lora.dlg.insertNote') }}</span></div></div>
          <div class="lx-r"><span>{{ t('lora.dlg.strength') }}</span><div class="lx-v">
            <LoraChip :name="t('lora.dlg.strength')" :strength="strength" fixed @update:strength="strength = $event" />
            <span class="lx-note">{{ t('lora.dlg.strengthNote') }}</span></div></div>
          <div class="lx-r"><span>{{ t('lora.dlg.attach') }}</span><div class="lx-v">
            <span class="lx-seg" role="radiogroup" :aria-label="t('lora.dlg.attach')">
              <button type="button" role="radio" :aria-checked="attach === 'none'" @click="setAttach('none')">{{ t('lora.dlg.none') }}</button>
              <button type="button" role="radio" :aria-checked="attach === 'look'" :disabled="!canLook" :title="canLook ? '' : t('lora.dlg.attachStyle')" @click="setAttach('look')">{{ t('lora.dlg.look') }}</button>
              <button type="button" role="radio" :aria-checked="attach === 'actor'" :disabled="!canActor" :title="canActor ? '' : t('lora.dlg.attachChar')" @click="setAttach('actor')">{{ t('lora.dlg.actor') }}</button></span>
            <select v-if="attach !== 'none' && targets.length" v-model="target" class="field-in" :aria-label="attach === 'look' ? t('lora.dlg.pickLook') : t('lora.dlg.pickActor')">
              <option v-for="o in targets" :key="o.id" :value="o.id">{{ o.name }}</option></select>
            <span v-else-if="attach !== 'none'" class="lx-note warn">{{ attach === 'look' ? t('lora.dlg.noLooks') : t('lora.dlg.noActors') }}</span>
            <span v-if="!canLook && !canActor" class="lx-note">{{ t('lora.dlg.attachStyle') }}; {{ t('lora.dlg.attachChar') }}</span></div></div>
        </div>
        <div class="lx-ft">
          <button type="button" class="btn lx-main" :disabled="busy || (attach !== 'none' && !target)" @click="save">{{ t('lora.dlg.save') }}</button>
          <button v-if="e.parsed" type="button" class="btn" :disabled="busy" @click="forget">{{ t('lora.dlg.forget') }}</button>
          <button type="button" class="btn" @click="emit('close')">{{ t('lora.dlg.cancel') }}</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
