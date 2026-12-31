<script setup lang="ts">
// One playlist: its videos in order (dragged, or moved by the arrows), «Смотреть подряд».
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import GroupHead from './GroupHead.vue'
import PlaylistPlayer from './PlaylistPlayer.vue'
import { S } from '../../lib/store'
import { SH, change, reorderItems } from '../../lib/shelf'
import { dur } from '../../lib/format'

const props = defineProps<{ id: string }>()
const { t } = useI18n()
const list = computed(() => SH.playlists.find((l) => l.id === props.id))
const videos = computed(() => (list.value?.items || []).map((i) => S.projects.find((p) => p.id === i)).filter(Boolean) as Record<string, any>[])
const playable = computed(() => videos.value.filter((v) => v.video_url))
const skipped = computed(() => videos.value.length - playable.value.length)
const playing = ref(false)
const start = ref('')
function play(id = '') { start.value = id; playing.value = true }

const root = ref<HTMLElement | null>(null)
async function move(from: number, to: number, focus?: string) {
  const l = list.value
  if (!l || to < 0 || to >= videos.value.length || from === to) return
  const ids = videos.value.map((v) => v.id)
  const [id] = ids.splice(from, 1)
  ids.splice(to, 0, id)
  l.items = ids   // shown at once; the answer reads it again
  await reorderItems(props.id, ids)
  if (!focus) return
  await nextTick()
  const row = root.value?.querySelector(`[data-id="${id}"]`)
  const b = row?.querySelector<HTMLButtonElement>(`[data-move="${focus}"]:not(:disabled)`) || row?.querySelector<HTMLButtonElement>('[data-move]:not(:disabled)')
  b?.focus()
}
const dragged = ref(-1)
function dragStart(e: DragEvent, i: number) { dragged.value = i; e.dataTransfer?.setData('text/plain', videos.value[i].id) }
function dropOn(i: number) { if (dragged.value >= 0) move(dragged.value, i); dragged.value = -1 }
</script>

<template>
  <section v-if="list" ref="root" class="stack">
    <GroupHead kind="playlists" :id="id" />
    <div class="pl-acts">
      <button type="button" class="lib-btn-main" :disabled="!playable.length" @click="play()"><Icon name="play" />{{ t('organize.playAll') }}</button>
      <span v-if="skipped" class="lib-note">{{ t('organize.skippedN', skipped) }}</span>
    </div>
    <p v-if="!videos.length" class="lib-empty">{{ t('organize.emptyList') }}</p>
    <ol v-else class="vrows">
      <li v-for="(v, i) in videos" :key="v.id" class="vrow" :data-id="v.id" draggable="true" :class="{ dragged: dragged === i }"
        @dragstart="dragStart($event, i)" @dragend="dragged = -1" @dragover.prevent @drop.prevent="dropOn(i)">
        <span class="vrow-grip" aria-hidden="true"><Icon name="grip" /></span>
        <span class="vrow-n">{{ i + 1 }}</span>
        <span class="vrow-pic"><img v-if="v.poster || v.photo" :src="v.poster || v.photo" alt="" loading="lazy" draggable="false"><Icon v-else name="film" /></span>
        <span class="vrow-text">
          <router-link :to="v.type === 'graph' ? `/g/${v.id}` : `/p/${v.id}`">{{ v.name }}</router-link>
          <small>{{ v.video_url ? dur(v.seconds || 0) : t('organize.notReady') }}</small></span>
        <span class="vrow-btns">
          <button v-if="v.video_url" type="button" class="ca-b" :aria-label="t('organize.playFrom', { name: v.name })" :title="t('organize.playOne')" @click="play(v.id)"><Icon name="play" :size="14" /></button>
          <button type="button" class="ca-b" data-move="up" :disabled="i === 0" :aria-label="t('organize.moveUp', { name: v.name })" :title="t('organize.listUp')" @click="move(i, i - 1, 'up')"><Icon name="up" /></button>
          <button type="button" class="ca-b" data-move="down" :disabled="i === videos.length - 1" :aria-label="t('organize.moveDown', { name: v.name })" :title="t('organize.listDown')" @click="move(i, i + 1, 'down')"><Icon name="down" /></button>
          <button type="button" class="ca-b" :aria-label="t('organize.outOfList', { name: v.name })" :title="t('organize.remove')" @click="change([v.id], { remove_playlist: id })"><Icon name="close" /></button>
        </span>
      </li>
    </ol>
    <PlaylistPlayer :open="playing" :title="list.name" :videos="playable" :skipped="skipped" :start="start" @close="playing = false" />
  </section>
</template>
