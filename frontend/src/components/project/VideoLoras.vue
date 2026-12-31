<script setup lang="ts">
// «LoRA в этом ролике» on step «Съёмка»: the one place a video's LoRA are seen - each with
// where it came from (the look, an actor, by hand, one scene only), the one strength scale, whether the video's model
// takes it and whether its trigger goes in by itself (app/lora_catalog.video_rows). A LoRA that came with the look or
// an actor is taken out of this video by settings.lora_off; its strength changed here is kept as a hand's entry
// (settings.loras) that wins. «Добавить вручную» opens the catalogue drawer of the video's model. The pictures' LoRA
// (Krea 2's portraits and places, FLUX.2 Klein's first frames) below, the same way.
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import LoraChip from '../LoraChip.vue'
import LoraAdd from '../LoraAdd.vue'
import LoraDrawer from './LoraDrawer.vue'
import { P, flushSave, scheduleSave } from '../../lib/project'
import { catalogLib, clampStrength, familyName, loadCatalog, picFams, videoLoras, type VRow, type VideoLoras as VL } from '../../lib/loraCatalog'

const { t } = useI18n()
const data = ref<VL | null>(null)
const drawer = ref(false)
const st = computed(() => P.proj!.settings as Record<string, any>)
async function load() {
  if (!P.proj) return
  try { data.value = await videoLoras(P.proj.id) } catch { /* the list stays as it was */ }
}
onMounted(() => { loadCatalog(); load() })
// the model, the look, the heroes or the scenes changed elsewhere: read again
watch(() => [P.proj?.id, P.proj?.settings.video_model, P.proj?.plan?.look, JSON.stringify(P.proj?.plan?.cast?.map((c: any) => c.loras || null)),
  JSON.stringify(P.proj?.plan?.scenes?.map((s: any) => [s.lora_extra, s.loras, s.model]))], load)

async function commit() {
  scheduleSave('settings')
  await flushSave()
  await load()
}
const origin = (r: VRow) => {
  const o = r.origin
  if (o.kind === 'look') return t('lora.video.fromLook', { x: o.name || '' })
  if (o.kind === 'actor') return t('lora.video.fromActor', { x: o.name || '' })
  if (o.kind === 'scene') return t('lora.video.scene', { n: o.n })
  if (o.kind === 'scene_own') return t('lora.video.sceneOwn', { n: o.n })
  return t('lora.video.manual')
}
const isAuto = (r: VRow) => r.origin.kind === 'look' || r.origin.kind === 'actor'
const off = () => (st.value.lora_off || []) as string[]

// the video model's LoRA
function setStrength(r: VRow, v: number, pics = false) {
  v = clampStrength(v)
  const list: any[] = pics ? [...((st.value.pic_loras || {})[r.model] || [])] : [...(st.value.loras || [])]
  const i = list.findIndex((x) => x.id === r.id)
  if (i >= 0) list[i] = { ...list[i], strength: v }
  else list.push({ id: r.id, name: r.name, strength: v })   // a look's or an actor's: the hand's value wins in this video
  if (pics) st.value.pic_loras = { ...(st.value.pic_loras || {}), [r.model]: list }
  else st.value.loras = list
  r.strength = v
  commit()
}
function remove(r: VRow, pics = false) {
  if (pics) st.value.pic_loras = { ...(st.value.pic_loras || {}), [r.model]: ((st.value.pic_loras || {})[r.model] || []).filter((x: any) => x.id !== r.id) }
  else st.value.loras = (st.value.loras || []).filter((x: any) => x.id !== r.id)
  if (isAuto(r)) st.value.lora_off = [...new Set([...off(), r.key])]
  commit()
}
function back(r: VRow) { st.value.lora_off = off().filter((k) => k !== r.key); commit() }
function addVideo(l: { id: string; name: string; strength?: number }, key: string) {
  if (!(st.value.loras || []).some((x: any) => x.id === l.id)) st.value.loras = [...(st.value.loras || []), { id: l.id, name: l.name, strength: l.strength ?? 0.8 }]
  st.value.lora_off = off().filter((k) => k !== key)
  commit()
}
// the pictures' LoRA: a group per picture model
const picGroups = computed(() => picFams().map((m) => {
  const have = (data.value?.pictures || []).filter((r) => r.model === m).map((r) => r.id)
  const items = catalogLib(m, t).filter((l) => !have.includes(l.id))
  return { key: m, label: familyName(m), items, total: catalogLib(m, t).length }
}))
function addPic(m: string, l: { id: string; name: string; strength?: number }) {
  const pl = st.value.pic_loras || {}
  st.value.pic_loras = { ...pl, [m]: [...(pl[m] || []), { id: l.id, name: l.name, strength: l.strength ?? 0.8 }] }
  commit()
}
const anyInsert = computed(() => (data.value?.video || []).some((r) => r.insert && r.applies))
</script>

<template>
  <div class="lx-vl">
    <h3>{{ t('lora.video.title') }}</h3>
    <p v-if="!data" class="lx-mut">{{ t('lora.video.loading') }}</p>
    <template v-else>
      <div v-for="r in data.video" :key="r.key" class="lx-row" :class="{ dim: !r.applies }">
        <div class="lx-row-t"><b>{{ r.name }}</b><span v-if="r.type" class="lx-kind">{{ t(`lora.type.${r.type}`) }}</span>
          <small>{{ origin(r) }}<template v-if="r.trigger"> · {{ r.insert ? t('lora.video.insertSome', { x: r.trigger }) : t('lora.video.insertSelf', { x: r.trigger }) }}</template></small>
          <small v-if="r.foreign" class="warn"><Icon name="warn" :size="12" /> {{ t('lora.video.foreign', { m: r.model_name }) }}</small>
          <small v-else-if="r.off" class="lx-mut">{{ t('lora.video.off') }}</small></div>
        <button v-if="r.off" type="button" class="btn lx-sm" @click="back(r)">{{ t('lora.video.back') }}</button>
        <LoraChip v-else :name="r.name" :strength="r.strength" @update:strength="setStrength(r, $event)" @remove="remove(r)" />
      </div>
      <p v-if="!data.video.length" class="lx-mut">{{ t('lora.video.empty') }}</p>
      <div class="lx-acts"><button type="button" class="btn lx-sm acc" @click="drawer = true"><Icon name="plus" :size="14" />{{ t('lora.video.add') }}</button>
        <router-link class="btn lx-sm" to="/library/loras">{{ t('lora.video.manage') }}</router-link></div>
      <p v-if="anyInsert" class="lx-tog"><Icon name="check" :size="14" />{{ t('lora.video.insert') }}</p>
      <template v-if="data.scenes.length">
        <div class="lx-sub">{{ t('lora.video.scenes') }}</div>
        <div v-for="(r, i) in data.scenes" :key="r.key + i" class="lx-row" :class="{ dim: !r.applies }">
          <div class="lx-row-t"><b>{{ r.name }}</b><span v-if="r.type" class="lx-kind">{{ t(`lora.type.${r.type}`) }}</span><small>{{ origin(r) }}</small>
            <small v-if="r.foreign" class="warn">{{ t('lora.video.foreign', { m: r.model_name }) }}</small></div>
          <span class="lx-str">{{ (+r.strength).toFixed(2) }}</span>
        </div>
      </template>
      <div class="lx-sub">{{ t('lora.video.pics') }} <small class="lx-mut">{{ t('lora.video.picsSub') }}</small></div>
      <div v-for="r in data.pictures" :key="r.key" class="lx-row" :class="{ dim: !r.applies }">
        <div class="lx-row-t"><b>{{ r.name }}</b><span class="lx-kind">{{ r.model_name }}</span><small>{{ origin(r) }}</small>
          <small v-if="r.off" class="lx-mut">{{ t('lora.video.off') }}</small></div>
        <button v-if="r.off" type="button" class="btn lx-sm" @click="back(r)">{{ t('lora.video.back') }}</button>
        <LoraChip v-else :name="r.name" :strength="r.strength" @update:strength="setStrength(r, $event, true)" @remove="remove(r, true)" />
      </div>
      <LoraAdd :groups="picGroups" :more="!!data.pictures.length" :label="t('lora.video.pics')" @pick="addPic" />
    </template>
    <LoraDrawer v-if="drawer && data" :data="data" @close="drawer = false" @add="addVideo" />
  </div>
</template>
