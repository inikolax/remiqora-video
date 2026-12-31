<script setup lang="ts">
// A clip's song over its «Сценарий» (stage 5; it takes the place of the board's «Песня» view):
// ▶ / ⏸, the song's name, length and tempo, the clip's piece of it (read-only: the server cuts the scenes on the bars of
// the piece chosen at the start and has no request to move it in a made clip), «Со сцены N», and the strip - the
// piece close up with the scenes' cuts (a click on a scene's piece selects it and plays from there), or the whole song
// with the piece framed. The parts (verse / chorus / …) are the song's analysis', shown only where it found them.
// The scene that plays is told to the rows (`cur`); playAt() plays from a moment of the song.
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import SongStrip from '../SongStrip.vue'
import { api } from '../../lib/api'
import { P } from '../../lib/project'
import { mmss } from '../../lib/format'
import { sceneAt, sceneEnd, songFrom } from '../../lib/clipScene'
import type { Plan, Song } from '../../lib/types'

const { t } = useI18n()
const props = defineProps<{ p: Plan }>()
const emit = defineEmits<{ cur: [i: number] }>()
const song = ref<Song | null>(null)
const failed = ref(false)
const clip = computed(() => props.p.clip || {})
const from = computed(() => songFrom(props.p))
const to = computed(() => from.value + (Number(props.p.seconds) || 0))
const cuts = computed(() => props.p.scenes.map((s) => sceneAt(props.p, s)))
async function load() {
  if (!clip.value.song || song.value?.id === clip.value.song) return
  try { song.value = await api<Song>(`/api/songs/${clip.value.song}`); failed.value = false } catch { song.value = null; failed.value = true }
}
onMounted(load)
watch(() => clip.value.song, load)

// ---- the player: the clip's piece by default, the whole song on demand (the strip follows: close up or whole)
const audio = ref<HTMLAudioElement | null>(null)
const now = ref(0)
const playing = ref(false)
const whole = ref(false)
const src = computed(() => (song.value ? `/api/songs/${song.value.id}/file` : ''))
const end = computed(() => (whole.value ? song.value?.duration || to.value : to.value))
const start0 = computed(() => (whole.value ? 0 : from.value))
let raf = 0
function tick() {
  const a = audio.value
  if (a) {
    now.value = a.currentTime
    if (!whole.value && a.currentTime >= to.value) { a.pause(); a.currentTime = from.value }
  }
  if (playing.value) raf = requestAnimationFrame(tick)
}
async function playAt(at?: number) {
  const a = audio.value
  if (!a) return
  if (at != null) a.currentTime = at
  else if (a.currentTime < start0.value || a.currentTime >= end.value - 0.05) a.currentTime = start0.value
  try { await a.play() } catch { /* the browser said no: the button stays «play» */ }
}
const toggle = () => (playing.value ? audio.value?.pause() : playAt())
function onPlay() { playing.value = true; cancelAnimationFrame(raf); raf = requestAnimationFrame(tick) }
function onPause() { playing.value = false; cancelAnimationFrame(raf); now.value = audio.value?.currentTime || 0 }
onBeforeUnmount(() => { cancelAnimationFrame(raf); audio.value?.pause() })
watch(whole, () => { if (!whole.value && (now.value < from.value || now.value > to.value)) { if (audio.value) audio.value.currentTime = from.value; now.value = from.value } })
const fromScene = () => playAt(cuts.value[P.sel] ?? from.value)
function pickScene(i: number) { P.picked = []; P.sel = i; if (playing.value) playAt(cuts.value[i]); else { now.value = cuts.value[i]; if (audio.value) audio.value.currentTime = cuts.value[i] } }

// the scene under the playhead, while it plays
const cur = computed(() => (playing.value ? props.p.scenes.findIndex((s) => now.value >= sceneAt(props.p, s) && now.value < sceneEnd(props.p, s)) : -1))
watch(cur, (i) => emit('cur', i))
const head = computed(() => (playing.value || now.value > from.value ? now.value : null))
const parts = computed(() => !!song.value?.sections?.length)
defineExpose({ playAt })
</script>

<template>
  <section class="csg" :aria-label="t('scn.clip.songH')">
    <audio v-if="song" ref="audio" :src="src" preload="metadata" @play="onPlay" @pause="onPause" @ended="onPause" />
    <div class="csg-hd">
      <button type="button" class="csg-play" :disabled="!song" :aria-label="playing ? t('board.song.pause') : t('board.song.play')" @click="toggle"><Icon :name="playing ? 'pause' : 'play'" :size="18" /></button>
      <div class="csg-what"><b>{{ clip.name || song?.name || t('scn.clip.song') }}</b>
        <span v-if="song" class="muted">{{ t('scn.clip.songLen', { d: mmss(song.duration), bpm: Math.round(song.bpm) }) }}<template v-if="playing"> · <b class="csg-now">{{ mmss(now) }}</b></template></span>
        <span v-else-if="failed" class="muted">{{ t('scn.clip.noSong') }}</span>
        <span v-else class="muted">{{ t('board.song.loading') }}</span></div>
      <span class="grow" />
      <span class="csg-piece">{{ t('scn.clip.piece') }} <b>{{ mmss(from) }} – {{ mmss(to) }}</b> · {{ Math.round(to - from) }} {{ t('common.s') }}</span>
      <button v-if="song" type="button" class="btn" :title="t('board.song.fromSceneTitle')" @click="fromScene"><Icon name="play" :size="13" />{{ t('board.song.fromScene', { n: P.sel + 1 }) }}</button>
      <nav v-if="song" class="seg csg-range" :aria-label="t('board.song.range')">
        <button type="button" :class="{ on: !whole }" :aria-pressed="!whole" @click="whole = false">{{ t('scn.clip.showPiece') }}</button>
        <button type="button" :class="{ on: whole }" :aria-pressed="whole" @click="whole = true">{{ t('board.song.whole', { d: mmss(song.duration) }) }}</button>
      </nav>
    </div>
    <SongStrip v-if="song" :song="song" :from="from" :to="to" :cuts="cuts" :sel="P.sel" :zoom="!whole" :head="head" @scene="pickScene" />
    <p class="csg-note">{{ t('scn.clip.pieceNote') }}<template v-if="song && !parts"> {{ t('scn.clip.noParts') }}</template></p>
  </section>
</template>
