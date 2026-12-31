<script setup lang="ts">
// Under a video's card: its category and tags, then the star, «⋯» and the trash (always there: no hover on a phone).
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { SH, change, toTrash } from '../../lib/shelf'

const props = defineProps<{ p: Record<string, any> }>()
const emit = defineEmits<{ more: []; tag: [string] }>()
const { t } = useI18n()
const category = computed(() => SH.categories.find((c) => c.id === props.p.cat)?.name)
</script>

<template>
  <div class="ca">
    <span class="ca-labels">
      <router-link v-if="category" class="ca-cat" :to="{ path: '/library/videos', query: { cat: p.cat } }"><Icon name="folder" :size="12" />{{ category }}</router-link>
      <button v-for="x in p.tags || []" :key="x" type="button" class="ca-tag" :title="t('organize.byTag', { tag: x })" @click="emit('tag', x)">#{{ x }}</button>
    </span>
    <span class="ca-btns">
      <button type="button" class="ca-b" :class="{ on: p.fav }" :aria-pressed="!!p.fav" :aria-label="t('organize.favLabel', { name: p.name })" :title="t(p.fav ? 'organize.unfav' : 'organize.fav')"
        @click="change([p.id], { fav: !p.fav })"><Icon :name="p.fav ? 'star-fill' : 'star'" :size="17" /></button>
      <button type="button" class="ca-b" :aria-label="t('organize.moreLabel', { name: p.name })" :title="t('organize.more')" aria-haspopup="dialog" @click="emit('more')"><Icon name="more" :size="17" /></button>
      <button type="button" class="ca-b ca-del" :aria-label="t('organize.trashLabel', { name: p.name })" :title="t('organize.toTrash')" @click="toTrash([p.id])"><Icon name="trash" :size="16" /></button>
    </span>
  </div>
</template>
