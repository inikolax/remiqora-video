<script setup lang="ts">
// The «⋯» of a card and «Категория, теги, плейлист» of the picked ones: the category, the tags, the playlists and
// «В корзину» in one window. Every control applies at once.
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import HelpModal from '../help/HelpModal.vue'
import Icon from '../Icon.vue'
import { S } from '../../lib/store'
import { SH, askName, change, create, toTrash } from '../../lib/shelf'

const props = defineProps<{ ids: string[] }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()

const videos = computed(() => S.projects.filter((p) => props.ids.includes(p.id)))
const many = computed(() => props.ids.length > 1)
const title = computed(() => (many.value ? t('organize.pickedN', props.ids.length) : videos.value[0]?.name || ''))
const cat = computed(() => {
  const all = new Set(videos.value.map((p) => p.cat || ''))
  return all.size === 1 ? [...all][0] : '*'
})
const tags = computed(() => [...new Set(videos.value.flatMap((p) => (p.tags || []) as string[]))])
const inList = (items: string[]) => props.ids.filter((id) => items.includes(id)).length
const tag = ref('')
watch(() => props.ids.join(), () => { tag.value = '' })

async function setCat(v: string) { if (v !== '*') await change(props.ids, { cat: v }) }
async function newCat() {
  const name = askName(t('organize.catName'))
  const made = name ? await create('categories', name) : null
  if (made) await change(props.ids, { cat: made.id })
}
async function addTag() {
  const words = tag.value.split(',').map((x) => x.trim()).filter(Boolean)
  if (words.length && await change(props.ids, { add_tags: words })) tag.value = ''
}
const toggleList = (id: string, items: string[]) => change(props.ids, inList(items) === props.ids.length ? { remove_playlist: id } : { add_playlist: id })
async function newList() {
  const name = askName(t('organize.listName'))
  const made = name ? await create('playlists', name) : null
  if (made) await change(props.ids, { add_playlist: made.id })
}
async function trash() {
  const ids = [...props.ids]
  emit('close')
  await toTrash(ids)
}
</script>

<template>
  <HelpModal :open="!!ids.length" :title="title" icon="folder" narrow @close="emit('close')">
    <div class="org">
      <section>
        <label for="org-cat">{{ t('organize.category') }}</label>
        <div class="org-row">
          <select id="org-cat" class="field-in" :value="cat" @change="setCat(($event.target as HTMLSelectElement).value)">
            <option v-if="cat === '*'" value="*" disabled>{{ t('organize.mixed') }}</option>
            <option value="">{{ t('organize.noCategory') }}</option>
            <option v-for="c in SH.categories" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
          <button type="button" class="btn" @click="newCat"><Icon name="plus" />{{ t('organize.newOne') }}</button>
        </div>
      </section>
      <section>
        <label for="org-tag">{{ t('organize.tags') }}</label>
        <div v-if="tags.length" class="org-tags">
          <button v-for="x in tags" :key="x" type="button" class="lib-chip" :aria-label="t('organize.removeTag', { tag: x })" @click="change(ids, { remove_tags: [x] })">#{{ x }}<Icon name="close" :size="12" /></button>
        </div>
        <form class="org-row" @submit.prevent="addTag">
          <input id="org-tag" v-model="tag" class="field-in" list="org-all-tags" maxlength="80" :placeholder="t('organize.tagHint')" autocomplete="off">
          <datalist id="org-all-tags"><option v-for="x in SH.tags" :key="x.name" :value="x.name" /></datalist>
          <button type="submit" class="btn" :disabled="!tag.trim()">{{ t('organize.add') }}</button>
        </form>
      </section>
      <section role="group" :aria-label="t('organize.playlists')">
        <span class="org-h">{{ t('organize.playlists') }}</span>
        <label v-for="l in SH.playlists" :key="l.id" class="check-row">
          <input type="checkbox" :checked="inList(l.items) === ids.length" :indeterminate="inList(l.items) > 0 && inList(l.items) < ids.length" @change="toggleList(l.id, l.items)">
          {{ l.name }}</label>
        <div><button type="button" class="btn" @click="newList"><Icon name="plus" />{{ t('organize.newList') }}</button></div>
      </section>
      <div class="org-foot">
        <button type="button" class="btn danger" @click="trash"><Icon name="trash" />{{ t('organize.toTrash') }}</button>
        <button type="button" class="btn" @click="emit('close')">{{ t('organize.done') }}</button>
      </div>
    </div>
  </HelpModal>
</template>
