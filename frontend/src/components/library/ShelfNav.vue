<script setup lang="ts">
// Under «Ролики» in the library's column: all, favourites, the categories, the playlists, the trash, with counts.
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../Icon.vue'
import { S } from '../../lib/store'
import { SH, askName, create, type Kind } from '../../lib/shelf'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const is = (key: string, value = '') => (key ? route.query[key] === value : !route.query.view && !route.query.cat && !route.query.list)
const to = (query: Record<string, string> = {}) => ({ path: '/library/videos', query })
async function add(kind: Kind) {
  const name = askName(t(kind === 'categories' ? 'organize.catName' : 'organize.listName'))
  const made = name ? await create(kind, name) : null
  if (made) router.push(to({ [kind === 'categories' ? 'cat' : 'list']: made.id }))
}
</script>

<template>
  <div class="shnav" role="group" :aria-label="t('organize.views')">
    <router-link :to="to()" :class="{ on: is('') }" :aria-current="is('') ? 'true' : undefined"><span><Icon name="grid" :size="15" />{{ t('organize.all') }}</span><small>{{ S.projects.length }}</small></router-link>
    <router-link :to="to({ view: 'fav' })" :class="{ on: is('view', 'fav') }" :aria-current="is('view', 'fav') ? 'true' : undefined"><span><Icon name="star" :size="15" />{{ t('organize.favorites') }}</span><small>{{ SH.favorites }}</small></router-link>
    <span class="shnav-h">{{ t('organize.categories') }}<button type="button" :aria-label="t('organize.newCategory')" :title="t('organize.newCategory')" @click="add('categories')"><Icon name="plus" :size="14" /></button></span>
    <router-link v-for="c in SH.categories" :key="c.id" :to="to({ cat: c.id })" :class="{ on: is('cat', c.id) }" :aria-current="is('cat', c.id) ? 'true' : undefined"><span><Icon name="folder" :size="15" /><i>{{ c.name }}</i></span><small>{{ c.count }}</small></router-link>
    <span class="shnav-h">{{ t('organize.playlists') }}<button type="button" :aria-label="t('organize.newList')" :title="t('organize.newList')" @click="add('playlists')"><Icon name="plus" :size="14" /></button></span>
    <router-link v-for="l in SH.playlists" :key="l.id" :to="to({ list: l.id })" :class="{ on: is('list', l.id) }" :aria-current="is('list', l.id) ? 'true' : undefined"><span><Icon name="list" :size="15" /><i>{{ l.name }}</i></span><small>{{ l.count }}</small></router-link>
    <router-link class="shnav-trash" :to="to({ view: 'trash' })" :class="{ on: is('view', 'trash') }" :aria-current="is('view', 'trash') ? 'true' : undefined"><span><Icon name="trash" :size="15" />{{ t('organize.trash') }}</span><small>{{ SH.trash }}</small></router-link>
  </div>
</template>
