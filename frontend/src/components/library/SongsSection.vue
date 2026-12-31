<script setup lang="ts">
// «Песни»: the song library as a list: title, length, date, «Есть текст», the videos it is in (links), play / pause on
// one shared <audio> (/api/songs/{id}/file, the song streams as it plays).
import { onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { banner } from '../../lib/store'
import { dur } from '../../lib/format'
import { dateOf, projectRoute, type Song } from '../../lib/library'

defineProps<{ songs: Song[] | null; unavailable?: boolean; error?: string }>()
const { t } = useI18n()

const audio = ref<HTMLAudioElement | null>(null)
const playing = ref('')
function toggle(s: Song) {
  const a = audio.value
  if (!a) return
  if (playing.value === s.id) { a.pause(); playing.value = ''; return }
  a.src = `/api/songs/${encodeURIComponent(s.id)}/file`
  playing.value = s.id
  a.play().catch(() => { playing.value = ''; banner(t('library.playFailed')) })
}
function ended() { playing.value = '' }
onBeforeUnmount(() => { audio.value?.pause() })
</script>

<template>
  <section aria-labelledby="lib-songs-h" class="lib-songs-wrap">
    <div class="lib-head"><h2 id="lib-songs-h">{{ t('library.sec.songs') }}</h2></div>
    <p v-if="songs === null" class="lib-note">{{ t('common.loading') }}</p>
    <p v-else-if="unavailable" class="lib-empty">{{ t('library.unavailable') }}</p>
    <p v-else-if="error" class="lib-err">{{ t('library.loadFailed', { msg: error }) }}</p>
    <p v-else-if="!songs.length" class="lib-empty">{{ t('library.songsEmpty') }}</p>
    <ul v-else class="lib-songs">
      <li v-for="s in songs" :key="s.id" class="lib-song">
        <button type="button" class="lib-play" :aria-pressed="playing === s.id" :aria-label="t(playing === s.id ? 'library.pause' : 'library.play', { name: s.title })" @click="toggle(s)">
          <Icon :name="playing === s.id ? 'pause' : 'play'" :size="20" /></button>
        <div>
          <b>{{ s.title }}</b>
          <div class="lib-song-meta">
            <span v-if="s.duration">{{ dur(s.duration) }}</span>
            <span v-if="dateOf(s.created)">{{ dateOf(s.created) }}</span>
            <span class="lib-tag" :class="{ ok: s.has_lyrics }">{{ s.has_lyrics ? t('library.hasLyrics') : t('library.noLyrics') }}</span>
          </div>
          <div class="lib-song-meta lib-song-used">
            <template v-if="s.used?.length">
              <span>{{ t('library.usedIn') }}</span>
              <router-link v-for="u in s.used" :key="u.project" :to="projectRoute(u.project)">{{ u.name }}</router-link>
            </template>
            <span v-else>{{ t('library.unused') }}</span>
          </div>
        </div>
      </li>
    </ul>
    <audio ref="audio" preload="none" @ended="ended" />
  </section>
</template>
