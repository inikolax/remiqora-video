<script setup lang="ts">
// A clip's own piece of the song («Свой отрезок»): ▶, the wave with its two edges, the usual lengths. The old home's
// block as it was (a click inside the piece seeks, one outside moves it), shown whenever that length is chosen.
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import SongStrip from '../SongStrip.vue'
import { mmss } from '../../lib/format'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()
</script>

<template>
  <template v-if="h.isClip && h.song && h.length === 'own'">
    <div class="hv-wave">
      <button type="button" class="hv-play" :class="{ on: h.head !== null }" :title="t('idea.clip.listenTitle')"
        :aria-label="h.head !== null ? t('idea.clip.listenStop') : t('idea.clip.listen')" @click="h.listen"><Icon :name="h.head !== null ? 'stop' : 'play'" :size="16" /></button>
      <SongStrip :song="h.song" :from="h.ownFrom" :to="h.ownFrom + h.ownSecs" :head="h.head" editable @pick="h.set('songFrom', $event)" @range="(a, s) => { h.set('songFrom', a); h.set('songSecs', s) }" @seek="h.seek" /></div>
    <audio :ref="(el) => (h.audio = el as HTMLAudioElement | null)" :src="`/api/songs/${h.song.id}/file`" preload="none" @timeupdate="h.onTime" @ended="h.head = null" @pause="h.head = null" />
    <div class="chips hv-own"><button v-for="[s, l] in h.OWN" :key="s" type="button" class="chip" :class="{ on: h.ownSecs === s }" :aria-pressed="h.ownSecs === s" @click="h.set('songSecs', s)">{{ l }}</button>
      <span class="hv-mu">{{ mmss(h.ownFrom) }}–{{ mmss(h.ownFrom + h.ownSecs) }} · {{ t('home.ownNote') }}</span></div>
  </template>
</template>
