<script setup lang="ts">
// The library: a column of sections (Ролики, Песни, Актёры) with their counts, the open section beside it. Videos are
// the home's shelf (Shelf.vue); songs and actors come from the server's lists. A list the server cannot give yet
// (a 404 until the library's endpoints are merged) says so in words and leaves the other sections working.
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import Shelf from '../components/Shelf.vue'
import ShelfNav from '../components/library/ShelfNav.vue'
import GroupHead from '../components/library/GroupHead.vue'
import PlaylistView from '../components/library/PlaylistView.vue'
import TrashView from '../components/library/TrashView.vue'
import { SH, loadShelf } from '../lib/shelf'
import SongsSection from '../components/library/SongsSection.vue'
import ActorsSection from '../components/library/ActorsSection.vue'
import ItemsSection from '../components/library/ItemsSection.vue'
import LorasSection from '../components/library/LorasSection.vue'
import LooksSection from '../components/library/LooksSection.vue'
import { C, loadCatalog } from '../lib/loraCatalog'
import { L, loadLooks } from '../lib/looks'
import { S, loadProjects } from '../lib/store'
import { isMissing, listActors, listSongs, type Actor, type Song } from '../lib/library'
import { listItems, type Item } from '../lib/items'

const props = defineProps<{ section?: string; aid?: string; iid?: string }>()
const { t } = useI18n()
const section = computed(() => props.section || 'videos')

// «Ролики»: which of them - the address says it (?view=fav|trash, ?cat=, ?list=)
const route = useRoute()
const router = useRouter()
const view = computed(() => {
  const s = (x: unknown) => (typeof x === 'string' ? x : '')
  return { fav: route.query.view === 'fav', trash: route.query.view === 'trash', cat: s(route.query.cat), list: s(route.query.list) }
})
// a category or a playlist that is gone (deleted, an old link): all the videos
watch(() => [view.value.cat, view.value.list, SH.loaded, SH.categories.length, SH.playlists.length], () => {
  const { cat, list } = view.value
  if (section.value === 'videos' && SH.loaded && ((cat && !SH.categories.some((c) => c.id === cat)) || (list && !SH.playlists.some((l) => l.id === list)))) router.replace('/library/videos')
}, { immediate: true })

const actors = ref<Actor[] | null>(null)
const songs = ref<Song[] | null>(null)
const items = ref<Item[] | null>(null)
const itemsGone = ref(false)
const itemsError = ref('')
const errors = ref<{ actors: string; songs: string }>({ actors: '', songs: '' })
const gone = ref<{ actors: boolean; songs: boolean }>({ actors: false, songs: false })

async function loadActors() {
  try { actors.value = await listActors(); errors.value.actors = ''; gone.value.actors = false } catch (e) {
    actors.value = []; gone.value.actors = isMissing(e); errors.value.actors = isMissing(e) ? '' : (e as Error).message
  }
}
async function loadSongs() {
  try { songs.value = await listSongs(); errors.value.songs = ''; gone.value.songs = false } catch (e) {
    songs.value = []; gone.value.songs = isMissing(e); errors.value.songs = isMissing(e) ? '' : (e as Error).message
  }
}
async function loadItems() {
  try { items.value = await listItems(); itemsError.value = ''; itemsGone.value = false } catch (e) {
    items.value = []; itemsGone.value = isMissing(e); itemsError.value = isMissing(e) ? '' : (e as Error).message
  }
}
onMounted(() => { loadProjects().catch(() => {}); loadShelf(); loadActors(); loadItems(); loadSongs(); loadCatalog(); loadLooks() })

const NAV = [
  { id: 'videos', icon: 'film', n: () => S.projects.length },
  { id: 'songs', icon: 'music', n: () => (songs.value && !gone.value.songs ? songs.value.length : null) },
  { id: 'actors', icon: 'users', n: () => (actors.value && !gone.value.actors ? actors.value.length : null) },
  { id: 'items', icon: 'box', n: () => (items.value && !itemsGone.value ? items.value.length : null) },
  { id: 'loras', icon: 'layers', n: () => (C.loaded ? C.list.length : null) },   // the LoRA catalogue (stage 4)
  { id: 'looks', icon: 'palette', n: () => (L.looks.length ? L.mine.length : null) },   // «Мои виды»
]
</script>

<template>
  <div class="lib-page">
    <nav class="lib-nav" :aria-label="t('library.sections')">
      <template v-for="x in NAV" :key="x.id">
        <router-link :to="`/library/${x.id}`" :class="{ on: section === x.id, open: x.id === 'videos' && section === 'videos' }" :aria-current="section === x.id ? 'page' : undefined">
          <span><Icon :name="x.icon" :size="18" />{{ t(`library.sec.${x.id}`) }}</span>
          <small v-if="x.n() !== null">{{ x.n() }}</small>
        </router-link>
        <ShelfNav v-if="x.id === 'videos' && section === 'videos'" />
      </template>
    </nav>
    <main class="lib-body">
      <template v-if="section === 'videos'">
        <div class="shnav-mobile"><ShelfNav /></div>
        <p v-if="SH.broken" class="lib-note lib-warn" role="alert">{{ t('organize.broken', { name: SH.broken }) }}</p>
        <TrashView v-if="view.trash" />
        <PlaylistView v-else-if="view.list" :key="view.list" :id="view.list" />
        <template v-else>
          <GroupHead v-if="view.cat" kind="categories" :id="view.cat" />
          <Shelf in-library :only="{ fav: view.fav, cat: view.cat }" />
        </template>
      </template>
      <SongsSection v-else-if="section === 'songs'" :songs="songs" :unavailable="gone.songs" :error="errors.songs" />
      <ItemsSection v-else-if="section === 'items'" :items="items" :unavailable="itemsGone" :error="itemsError" :iid="iid" @reload="loadItems" />
      <LorasSection v-else-if="section === 'loras'" :actors="actors" />
      <LooksSection v-else-if="section === 'looks'" />
      <ActorsSection v-else :actors="actors" :unavailable="gone.actors" :error="errors.actors" :aid="aid" @reload="loadActors" />
    </main>
  </div>
</template>
