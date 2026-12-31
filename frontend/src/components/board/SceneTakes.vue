<script setup lang="ts">
// A scene's takes and its own LoRA: every take shot stays in the cache, the chosen one (seed) goes into the video and
// the continuations; «Ещё дубль» shoots one more now, this scene alone. LoRA: the scene's additions to the video's.
// The storyboard's panel and its graph view share it; a change is saved at once. The scene's full page shows the takes
// itself (loraOnly); the panel's tabs show the takes (takesOnly) and the LoRA (loraOnly) apart.
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import LoraChip from '../LoraChip.vue'
import LoraAdd, { type Lib } from '../LoraAdd.vue'
import CompareTakes from '../review/CompareTakes.vue'
import { catalogLib, entryOf, familyOf, loadCatalog, pickOf, type Pick } from '../../lib/loraCatalog'
import { P, scheduleSave } from '../../lib/project'
import { moreTake, openerOf, pickTake, takesOf, taking } from '../../lib/board'
import type { Scene } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ s: Scene; loraOnly?: boolean; takesOnly?: boolean }>()
const proj = computed(() => P.proj!)
const fileUrl = (path: string) => `/api/projects/${proj.value.id}/files/${path}`

const takes = computed(() => takesOf(props.s))
const busy = computed(taking)
const comparing = ref(false)
const canCompare = computed(() => takes.value.filter((x) => x.cached || x.raw_cached).length > 1)
function dropTake(seed: number) {
  const left = takes.value.map((x) => x.seed).filter((x) => x !== seed)
  if (!left.length) return
  props.s.takes = left
  if (props.s.seed === seed) props.s.seed = left[left.length - 1]
  scheduleSave()
}

// the scene's own LoRA (stage 4): additions over the video's (lora_extra, the catalogue's picker, the scene's model's
// family only); an older scene's own set instead of the video's (`loras`, [] = none) still shoots so and is shown so,
// with the way back to «as the video + additions»
const sceneModel = computed(() => (P.proj?.plan && openerOf(P.proj.plan, props.s) || props.s).model || proj.value.settings.video_model || 'h3')
const fam = computed(() => familyOf(sceneModel.value))
const nameOf = (id: string) => entryOf(fam.value, id)?.name || id.split(/[\\/]/).pop()!.replace(/\.safetensors$/, '')
const extra = computed<Pick[]>(() => ((props.s as any).lora_extra || []).map((x: any) => ({ id: x.id, name: x.name || nameOf(x.id), strength: x.strength ?? 0.8 })))
const own = computed<Pick[] | null>(() => (Array.isArray(props.s.loras) ? props.s.loras.map((x: any) => ({ id: x.id, name: x.name || nameOf(x.id), strength: x.strength ?? 0.8 })) : null))
const lib = computed(() => catalogLib(fam.value, t))
const groups = computed(() => {
  const cur = own.value || extra.value
  const items = lib.value.filter((l) => !cur.some((u) => u.id === l.id))
  return [{ key: fam.value, items, total: lib.value.length }]
})
function put(list: Pick[]) {
  const v = list.map((x) => ({ id: x.id, name: x.name, strength: x.strength }))
  if (own.value) props.s.loras = v
  else if (v.length) (props.s as any).lora_extra = v
  else delete (props.s as any).lora_extra
  scheduleSave()
}
const cur = () => own.value || extra.value
const add = (_k: string, l: Lib) => put([...cur(), pickOf(l)])
const setStrength = (id: string, v: number) => put(cur().map((u) => (u.id === id ? { ...u, strength: v } : u)))
const remove = (id: string) => put(cur().filter((u) => u.id !== id))
function asVideo() { delete props.s.loras; scheduleSave() }
onMounted(() => loadCatalog())
</script>

<template>
  <div v-if="!loraOnly" class="stack takes-box" style="gap:8px"><span class="lbl">{{ t('board.takes.label') }} <HelpQ id="inspector" term="Дубли" /> <small>{{ t('board.takes.sub') }}</small></span>
    <div class="takes"><button v-for="(tk, i) in takes" :key="tk.seed" type="button" class="take" :class="{ on: tk.seed === s.seed }" :title="t('board.takes.seed', { seed: tk.seed }) + (tk.cached ? '' : ' · ' + t('board.takes.notShot'))" @click="pickTake(s, tk.seed)">
      <img v-if="tk.cached && tk.key" :src="fileUrl(`scenes/${tk.key}.png`)" alt=""><span v-else>{{ tk.cached ? t('board.takes.shot') : t('board.takes.notShot') }}</span><b>{{ i + 1 }}</b>
      <i v-if="takes.length > 1" role="button" :aria-label="t('board.takes.drop')" :title="t('board.takes.dropTitle')" @click.stop="dropTake(tk.seed)">×</i></button></div>
    <button v-if="!takesOnly" type="button" class="btn" :disabled="busy" :title="t('board.takes.moreTitle')" @click="moreTake(s)"><Icon name="clapper" />{{ busy ? t('board.takes.taking') : t('board.takes.more') }}</button>
    <button v-if="canCompare" type="button" class="btn" @click="comparing = true"><Icon name="grid" />{{ t('review.compare') }}</button>
    <CompareTakes v-if="comparing" :s="s" open @close="comparing = false" />
  </div>

  <div v-if="!takesOnly" class="stack" style="gap:8px"><span class="lbl">{{ t('board.takes.lora') }} <HelpQ id="inspector" term="LoRA сцены" /></span>
    <template v-if="own">
      <span class="warn-line"><Icon name="warn" :size="14" />{{ t('lora.scene.own') }}</span>
      <div class="lx-chips"><LoraChip v-for="u in own" :key="u.id" :name="u.name" :strength="u.strength" @update:strength="setStrength(u.id, $event)" @remove="remove(u.id)" />
        <LoraAdd :groups="groups" :more="!!own.length" :label="t('lora.scene.add')" @pick="add" /></div>
      <button type="button" class="btn lx-sm" @click="asVideo">{{ t('lora.scene.reset') }}</button>
    </template>
    <template v-else>
      <div class="lx-chips"><LoraChip v-for="u in extra" :key="u.id" :name="u.name" :strength="u.strength" @update:strength="setStrength(u.id, $event)" @remove="remove(u.id)" />
        <LoraAdd :groups="groups" :more="!!extra.length" :label="t('lora.scene.add')" @pick="add" /></div>
      <span class="muted" style="font-size:12.5px">{{ t('lora.scene.note') }}</span>
    </template>
  </div>
</template>
