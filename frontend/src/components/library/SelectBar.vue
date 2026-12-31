<script setup lang="ts">
// «Выбрать»: what can be done with the picked videos at once.
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { change, toTrash } from '../../lib/shelf'

const props = defineProps<{ ids: string[] }>()
const emit = defineEmits<{ all: []; more: []; done: []; clear: [] }>()
const { t } = useI18n()
async function trash() {
  const ids = [...props.ids]
  emit('clear')
  await toTrash(ids)
}
</script>

<template>
  <div class="selbar" role="toolbar" :aria-label="t('organize.picking')">
    <b aria-live="polite">{{ t('organize.pickedN', ids.length) }}</b>
    <button type="button" class="btn" @click="emit('all')">{{ t('organize.pickAll') }}</button>
    <span class="sb-keys">{{ t('organize.pickKeys') }}</span>
    <span class="grow" />
    <button type="button" class="btn sb-i" :title="t('organize.fav')" :disabled="!ids.length" @click="change(ids, { fav: true })"><Icon name="star-fill" />{{ t('organize.fav') }}</button>
    <button type="button" class="btn sb-i" :title="t('organize.unfav')" :disabled="!ids.length" @click="change(ids, { fav: false })"><Icon name="star" />{{ t('organize.unfav') }}</button>
    <button type="button" class="btn sb-i" :title="t('organize.organize')" :disabled="!ids.length" aria-haspopup="dialog" @click="emit('more')"><Icon name="folder" />{{ t('organize.organize') }}</button>
    <button type="button" class="btn danger sb-i" :title="t('organize.toTrash')" :disabled="!ids.length" @click="trash"><Icon name="trash" />{{ t('organize.toTrash') }}</button>
    <button type="button" class="btn" @click="emit('done')">{{ t('organize.done') }}</button>
  </div>
</template>
