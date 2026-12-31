<script setup lang="ts">
// The item's card beside the wall (the same pattern as ActorCard.vue): the photo (it opens big), the name, the kind and the
// date, the description in Russian with the English for the model under a folded line, and «Снять ролик с ним» (the home
// with this item in S.form.items) / «Изменить» / «Удалить».
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import Icon from '../Icon.vue'
import ZoomPic from './ZoomPic.vue'
import { api } from '../../lib/api'
import { S, banner, keep } from '../../lib/store'
import { dateOf } from '../../lib/library'
import { itemPhoto, kindLabel, openItemPhoto, type Item, type ItemKind } from '../../lib/items'

const props = defineProps<{ item: Item; kinds: ItemKind[] }>()
const emit = defineEmits<{ close: []; deleted: [] }>()
const { t } = useI18n()
const router = useRouter()

const a = computed(() => props.item)
const photo = computed(() => itemPhoto(a.value))
const kind = computed(() => kindLabel(props.kinds, a.value.kind))
const since = computed(() => dateOf(a.value.created))
const ru = computed(() => (a.value.desc_ru || '').trim())
const en = computed(() => (a.value.desc_en || '').trim())
const main = computed(() => ru.value || en.value)
const canPlay = computed(() => !!photo.value)

function shoot() {
  S.form.items = [a.value.id]
  keep()
  router.push('/')
}
async function remove() {
  if (!confirm(t('items.delAsk', { name: a.value.name }))) return
  try {
    await api(`/api/items/${a.value.id}`, { method: 'DELETE' })
    banner(t('items.deleted', { name: a.value.name }), 'info')
    emit('deleted')
  } catch (e) { banner((e as Error).message) }
}
</script>

<template>
  <aside class="ac" :aria-label="`${t('items.card')}: ${a.name}`">
    <div class="ac-top">
      <button type="button" class="ac-back" @click="emit('close')"><Icon name="back" :size="14" />{{ t('items.back') }}</button>
      <button type="button" class="ac-x" :aria-label="t('items.close')" :title="t('items.close')" @click="emit('close')"><Icon name="close" :size="16" /></button>
    </div>
    <div class="ac-hd">
      <div class="ac-pic">
        <ZoomPic v-if="photo" :src="photo" :alt="`${t('items.photoAlt')}: ${a.name}`" @open="openItemPhoto(a)" />
        <span v-else class="lib-noface" aria-hidden="true"><Icon name="box" :size="32" /></span>
      </div>
      <div class="ac-who">
        <h2>{{ a.name }}</h2>
        <p class="ac-sub">{{ kind }}<template v-if="since">, {{ t('items.since', { date: since }) }}</template></p>
        <button type="button" class="ac-go" :disabled="!canPlay" :title="canPlay ? '' : t('items.needPhoto')" @click="shoot"><Icon name="camera" :size="18" />{{ t('items.shoot') }}</button>
        <p v-if="!canPlay" class="lib-note" style="margin-top: 6px">{{ t('items.needPhoto') }}</p>
      </div>
    </div>

    <dl class="ac-dl">
      <dt>{{ t('items.desc') }}</dt>
      <dd>
        <template v-if="main"><span :lang="ru ? undefined : 'en'">{{ main }}</span>
          <details v-if="ru && en" class="ac-en"><summary>{{ t('items.enForModel') }}</summary><p lang="en">{{ en }}</p></details></template>
        <span v-else class="lib-note">{{ t('items.notSet') }}</span>
      </dd>
    </dl>

    <div class="ac-acts">
      <button type="button" class="btn" @click="router.push(`/library/items/${a.id}/edit`)"><Icon name="pen" :size="15" />{{ t('items.edit') }}</button>
      <span class="ac-sp" />
      <button type="button" class="btn danger" @click="remove"><Icon name="trash" :size="15" />{{ t('items.del') }}</button>
    </div>
  </aside>
</template>
