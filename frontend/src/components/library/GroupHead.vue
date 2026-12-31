<script setup lang="ts">
// A category's or a playlist's own line: rename, its place in the list, delete.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { SH, askName, drop, rename, reorder, type Kind } from '../../lib/shelf'

const props = defineProps<{ kind: Kind; id: string }>()
const { t } = useI18n()
const list = computed<{ id: string; name: string }[]>(() => SH[props.kind])
const at = computed(() => list.value.findIndex((x) => x.id === props.id))
const name = computed(() => list.value[at.value]?.name || '')
async function doRename() {
  const next = askName(t('organize.rename'), name.value)
  if (next && next !== name.value) await rename(props.kind, props.id, next)
}
async function move(by: number) {
  const order = list.value.map((x) => x.id)
  order.splice(at.value + by, 0, ...order.splice(at.value, 1))
  await reorder(props.kind, order)
}
async function remove() {
  if (confirm(t(props.kind === 'categories' ? 'organize.delCategory' : 'organize.delList', { name: name.value }))) await drop(props.kind, props.id)
}
</script>

<template>
  <div class="ghead">
    <h3><Icon :name="kind === 'categories' ? 'folder' : 'list'" />{{ name }}</h3>
    <button type="button" class="btn lib-btn-sm" @click="doRename"><Icon name="pen" />{{ t('organize.rename') }}</button>
    <button type="button" class="btn lib-btn-sm" :disabled="at <= 0" @click="move(-1)"><Icon name="up" />{{ t('organize.listUp') }}</button>
    <button type="button" class="btn lib-btn-sm" :disabled="at >= list.length - 1" @click="move(1)"><Icon name="down" />{{ t('organize.listDown') }}</button>
    <button type="button" class="btn lib-btn-sm danger" @click="remove"><Icon name="trash" />{{ t('common.delete') }}</button>
  </div>
</template>
