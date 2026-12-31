<script setup lang="ts">
// The home form's «О чём ролик» and «Кто и что в кадре» (HomeComposer.vue): the big field - empty, it shows an example, one of the story ideas («С чего начать», lib/ideas.ts), a new one every few
// seconds (one, still, under reduced motion) - and one row of what to give: the cast's chips (the Library's actors with
// their faces), the hero in words, the song, the photo or a video's frame, and the chips that add them - «Герой» (the
// actors' list, a hero from a photo, a hero in words), «Песня» (a file or the Library), «Фото», «Видео». An idea taken
// from «С чего начать» outlines the chip it still needs (h.need). «@» in the words opens the same actors' list as
// «Герой», and the Library's items under them; «Предмет» opens the items' own list (clothes for the main hero, props in
// the shots). It only reads and writes the home's form (lib/useHome.ts), so a switch of the mode keeps the words and files.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import ActorRows from './ActorRows.vue'
import ItemRows from './ItemRows.vue'
import HeroKind from '../board/HeroKind.vue'
import type { Actor } from '../../lib/library'
import type { Item } from '../../lib/items'
import { api } from '../../lib/api'
import { mmss } from '../../lib/format'
import { injectHome } from '../../lib/useHome'
import { IDEAS, ideaText, loadIdeas } from '../../lib/ideas'

const h = injectHome()
const { t } = useI18n()
const f = h.f
const router = useRouter()

// ---- «песня»: a file, or a song the Library has
const songOpen = ref(false)
const songWrap = ref<HTMLElement | null>(null)
const q = ref('')
const songs = ref<{ id: string; title?: string; name: string; duration: number | string }[]>([])
const libState = ref<'' | 'loading' | 'error'>('')
async function openSong() {
  songOpen.value = !songOpen.value
  if (!songOpen.value) return
  closePop()
  if (songs.value.length) return
  libState.value = 'loading'
  try { songs.value = await api('/api/songs'); libState.value = '' } catch { libState.value = 'error' }
}
const found = computed(() => {
  const w = q.value.trim().toLowerCase()
  return songs.value.filter((s) => !w || (s.title || s.name).toLowerCase().includes(w)).slice(0, 40)
})
const closeSong = () => { songOpen.value = false; q.value = '' }
function pickSong(id: string) { h.useSong(id); closeSong() }
function chosen(e: Event) { h.fromInput(e); closeSong(); closePop() }

// ---- the cast: «@» in the words and «+ герой» open one list (pop: 'at' filters by the letters after «@» and lists the
// actors, then the items; 'btn' has its own search box and the other ways to give a hero; 'item' - the «Предмет»
// button's list with its own search box); picking puts the actor in f.actors (the item in f.items), the chips are the truth
const pop = ref<'' | 'at' | 'btn' | 'item'>('')
const aq = ref('')          // the letters after «@» / the search box
const aAt = ref(-1)         // where the «@» stands in the words
const aSel = ref(0)         // the active row (among the ones that can be picked)
let dismissed = -2          // an «@» closed by Esc stays closed until the words around it change
const popEl = ref<HTMLElement | null>(null)
const actWrap = ref<HTMLElement | null>(null)
const itemWrap = ref<HTMLElement | null>(null)
const searchEl = ref<HTMLInputElement | null>(null)
const rows = computed(() => (pop.value === 'item' ? [] : h.actorsFor(aq.value).slice(0, 40)))
const itemRows = computed(() => (pop.value === 'at' || pop.value === 'item' ? h.itemsFor(aq.value).slice(0, 40) : []))
// the rows the keys walk: the actors that can play, then the items with a photo (the lists show those first)
const picks = computed<({ a: Actor } | { i: Item })[]>(() => [...rows.value.filter(h.actorOk).map((a) => ({ a })), ...itemRows.value.filter(h.itemOk).map((i) => ({ i }))])
const nPick = computed(() => picks.value.length)
const nAct = computed(() => rows.value.filter(h.actorOk).length)
const activeItem = computed(() => { const p = picks.value[aSel.value]; return p && 'i' in p ? p.i.id : '' })
const hoverItem = (id: string) => { const k = picks.value.findIndex((p) => 'i' in p && p.i.id === id); if (k >= 0) aSel.value = k }
const activeId = computed(() => (aSel.value < nAct.value ? `hv-act-${aSel.value}` : activeItem.value ? `hv-item-${activeItem.value}` : undefined))
watch(aq, () => { aSel.value = 0 })
function closePop() { pop.value = ''; aq.value = '' }
function scanAt() {
  const el = h.ideaEl
  if (!el || pop.value === 'btn' || pop.value === 'item') return
  const m = /(^|\s)@([^\s@]*)$/.exec(el.value.slice(0, el.selectionStart ?? 0))
  if (!m || m[2].length > 30) { if (pop.value === 'at') closePop(); dismissed = -2; return }
  const at = (el.selectionStart ?? 0) - m[2].length - 1
  if (at === dismissed) return
  aAt.value = at
  aq.value = m[2]
  if (pop.value !== 'at') { closeSong(); pop.value = 'at'; aSel.value = 0; h.loadActors(); h.loadItemsList() }
}
function openBtn() {
  if (pop.value === 'btn') { closePop(); return }
  closeSong()
  pop.value = 'btn'; aq.value = ''; aSel.value = 0
  h.loadActors()
  nextTick(() => searchEl.value?.focus())
}
function openItems() {
  if (pop.value === 'item') { closePop(); return }
  closeSong()
  pop.value = 'item'; aq.value = ''; aSel.value = 0
  h.loadItemsList()
  nextTick(() => searchEl.value?.focus())
}
// «@Имя» in place of the typed «@…» once `pick` takes the actor or the item
function mention(name: string, pick: () => boolean) {
  const el = h.ideaEl
  const v = f.idea || '', end = aAt.value + 1 + aq.value.length
  const was = aAt.value
  closePop()
  if (!pick()) { dismissed = was; el?.focus(); return }   // refused (a note says why): the words stay as typed
  const tail = v.slice(end), ins = `@${name}${tail.startsWith(' ') ? '' : ' '}`
  const caret = was + ins.length + (tail.startsWith(' ') ? 1 : 0)
  h.set('idea', v.slice(0, was) + ins + tail)
  nextTick(() => { el?.focus(); el?.setSelectionRange(caret, caret) })
}
function choose(a: Actor) {
  if (!h.actorOk(a)) return
  if (pop.value === 'at') { mention(a.name, () => h.pickActor(a)); return }
  closePop()
  h.pickActor(a)
  h.ideaEl?.focus()
}
function chooseItem(a: Item) {
  if (!h.itemOk(a)) return
  if (pop.value === 'at') { mention(a.name, () => h.pickItem(a)); return }
  closePop()
  h.pickItem(a)
  itemWrap.value?.querySelector('button')?.focus()
}
// ↑/↓ move, Enter/Tab pick (the field's and the search box's keys alike)
function nav(e: KeyboardEvent) {
  if (!pop.value || e.isComposing) return
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    if (!nPick.value) return
    e.preventDefault()
    aSel.value = (aSel.value + (e.key === 'ArrowDown' ? 1 : -1) + nPick.value) % nPick.value
  } else if ((e.key === 'Enter' || e.key === 'Tab') && !e.shiftKey) {
    const p = picks.value[aSel.value]
    if (p && 'a' in p) { e.preventDefault(); choose(p.a) }
    else if (p && 'i' in p) { e.preventDefault(); chooseItem(p.i) }
    else if (!h.actors.length && !h.actorsState && pop.value === 'at') { e.preventDefault(); closePop(); router.push('/library/actors/new') }
    else if (!h.itemsAll.length && !h.itemsState && pop.value === 'item') { e.preventDefault(); closePop(); router.push('/library/items/new') }
  }
}
function typed(e: Event) { h.set('idea', (e.target as HTMLTextAreaElement).value); scanAt() }
const moved = (e: KeyboardEvent) => { if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) scanAt() }
watch(() => f.idea, () => { if (pop.value === 'at') scanAt() })

// ---- a hero in words (a story without actors: «Герой своими словами», the writer keeps it as the main hero)
const words = ref(false)
const wordsEl = ref<HTMLTextAreaElement | null>(null)
const canWords = computed(() => !h.isClip && !h.castIds.length)
const heroText = computed(() => (f.heroText || '').trim())
function openWords() { closePop(); words.value = true; nextTick(() => wordsEl.value?.focus()) }
const dropWords = () => { h.set('heroText', ''); words.value = false }
function newActor() { closePop(); router.push('/library/actors/new') }
function newItem() { closePop(); router.push('/library/items/new') }

const outside = (e: Event) => {
  const n = e.target as Node
  if (songOpen.value && songWrap.value && !songWrap.value.contains(n)) closeSong()
  if (pop.value && !popEl.value?.contains(n) && !actWrap.value?.contains(n) && !itemWrap.value?.contains(n) && !(pop.value === 'at' && h.ideaEl?.contains(n))) closePop()
}
const esc = (e: KeyboardEvent) => {
  if (e.key !== 'Escape') return
  if (pop.value) {
    e.stopPropagation()
    const btn = pop.value === 'btn', item = pop.value === 'item'
    if (!btn && !item) dismissed = aAt.value
    closePop()
    if (btn) actWrap.value?.querySelector('button')?.focus(); else if (item) itemWrap.value?.querySelector('button')?.focus(); else h.ideaEl?.focus()
  } else if (songOpen.value) { e.stopPropagation(); closeSong(); songWrap.value?.querySelector('button')?.focus() }
}
onMounted(() => { document.addEventListener('pointerdown', outside); document.addEventListener('keydown', esc) })
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', esc) })
watch(() => h.mode, () => { closeSong(); closePop() })

// ---- the empty field's example: the story ideas' words (lib/ideas.ts), else the home's own four; a new one every
// 4.5 s while the field is empty, one and still under reduced motion
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
const examples = computed(() => {
  const own = IDEAS.list.filter((x) => x.kind === 'story').map(ideaText).filter(Boolean)
  return own.length ? own : (['story', 'clip', 'cartoon', 'photo'] as const).map((k) => t(`homemodes.ex.${k}.d`))
})
const exN = ref(0)
let exTimer = 0
onMounted(() => { loadIdeas(); if (!calm) exTimer = window.setInterval(() => { if (!(f.idea || '').trim()) exN.value++ }, 4500) })
onBeforeUnmount(() => clearInterval(exTimer))
const sub = computed(() => (h.song ? t('flow.phSong') : t('home3.example', { x: examples.value[exN.value % examples.value.length] })))

// ---- the field grows with its words (up to a limit, then it scrolls); empty, it is as tall as its question and example
const phEl = ref<HTMLElement | null>(null)
function grow() {
  const el = h.ideaEl
  if (!el) return
  el.style.height = 'auto'
  const ph = !f.idea && phEl.value ? phEl.value.offsetTop + phEl.value.offsetHeight + 10 : 0
  el.style.height = `${Math.max(el.scrollHeight + 2, ph)}px`
}
watch([() => f.idea, sub], () => nextTick(grow))
onMounted(() => { nextTick(grow); window.addEventListener('resize', grow) })
onBeforeUnmount(() => window.removeEventListener('resize', grow))

// the photo's role, said on its chip: a story without actors, both kinds possible
const roles = computed(() => !!h.photo && !h.isClip && !h.castIds.length && h.options.includes('story_hero') && h.options.includes('story_start'))
</script>

<template>
  <div class="hv-field h3-field">
    <div class="f5-row f5-about">
    <h2 class="f5-l"><label for="f5-idea">{{ t('home4.about') }}</label></h2>
    <div class="h3-ask f5-c">
      <textarea id="f5-idea" :ref="(el) => (h.ideaEl = el as HTMLTextAreaElement | null)" class="h3-txt" rows="2" :value="f.idea" aria-describedby="h3-at"
        :aria-controls="pop === 'at' ? 'hv-act-list' : undefined" :aria-activedescendant="pop === 'at' && nPick ? activeId : undefined"
        @input="typed" @click="scanAt" @keyup="moved" @keydown="nav" />
      <div v-if="!f.idea" ref="phEl" class="h3-ph" aria-hidden="true"><small>{{ sub }}</small></div>
    </div>
    </div>

    <!-- what to give: the cast, the song, the photo, and the chips that add them -->
    <div class="f5-row f5-give">
    <h2 id="f5-give-l" class="f5-l">{{ t('home4.give') }}</h2>
    <div class="h3-give f5-c" role="group" aria-labelledby="f5-give-l">
      <span v-for="(a, i) in h.cast" :key="a.id" class="h3-chip has" :class="{ off: h.isClip && i > 0 }" :title="h.isClip && i > 0 ? t('homemodes.castClipOne') : undefined">
        <img v-if="h.actorFace(a)" :src="h.actorFace(a)" alt=""><Icon v-else name="user" :size="16" /><b :title="a.name">{{ a.name }}</b><i>{{ i ? t('homemodes.roleN', { n: i + 1 }) : t('homemodes.role1') }}</i>
        <button type="button" class="hv-x" :aria-label="`${t('home.remove')}: ${a.name}`" :title="t('home.remove')" @click="h.dropActor(a.id)"><Icon name="close" :size="14" /></button></span>
      <span v-if="h.castIds.length && !h.cast.length && h.actorsState === 'loading'" class="h3-chip has"><i class="spin" />{{ t('home.loading') }}</span>
      <span v-if="heroText && !words" class="h3-chip has" :class="{ off: !canWords }" :title="canWords ? undefined : t(h.castIds.length ? 'homemodes.castHeroNote' : 'homemodes.clipHeroNote')">
        <Icon name="pen" :size="16" /><button type="button" class="fl-tokb" :title="t('flow.heroWordsEdit')" :disabled="!canWords" @click="openWords"><span>{{ t('flow.heroWords') }}</span><i class="hv-ell">{{ heroText }}</i></button>
        <button type="button" class="hv-x" :aria-label="`${t('home.remove')}: ${t('flow.heroWords')}`" :title="t('home.remove')" @click="dropWords"><Icon name="close" :size="14" /></button></span>
      <div ref="actWrap" class="hv-act-wrap"><button type="button" class="h3-chip" :aria-expanded="pop === 'btn'" aria-haspopup="listbox" :title="t('homemodes.actHint')" @click="openBtn"><Icon name="hero-add" :size="20" />{{ t('home3.hero') }}</button></div>

      <span v-for="a in h.chosenItems" :key="a.id" class="h3-chip has">
        <img v-if="h.itemPic(a)" class="hv-thumb" :src="h.itemPic(a)" alt=""><Icon v-else name="box" :size="16" /><b :title="a.name">{{ a.name }}</b><i>{{ t(`homemodes.itemRole.${a.group || 'props'}`) }}</i>
        <button type="button" class="hv-x" :aria-label="`${t('home.remove')}: ${a.name}`" :title="t('home.remove')" @click="h.dropItem(a.id)"><Icon name="close" :size="14" /></button></span>
      <span v-if="h.itemIds.length && !h.chosenItems.length && h.itemsState === 'loading'" class="h3-chip has"><i class="spin" />{{ t('home.loading') }}</span>
      <div ref="itemWrap" class="hv-act-wrap"><button type="button" class="h3-chip" :aria-expanded="pop === 'item'" aria-haspopup="listbox" :title="t('homemodes.itemHint')" @click="openItems"><Icon name="box" :size="20" />{{ t('homemodes.itemBtn') }}</button></div>

      <span v-if="h.song" class="h3-chip has"><Icon name="song" :size="18" /><b :title="h.song.name">{{ h.song.name }}</b><i>{{ mmss(h.song.duration) }}</i><i v-if="h.songNote" class="hv-ell">{{ h.songNote }}</i>
        <button type="button" class="hv-x" :aria-label="`${t('home.remove')}: ${h.song.name}`" :title="t('home.remove')" @click="h.dropSong"><Icon name="close" :size="14" /></button></span>
      <div v-else ref="songWrap" class="fl-songw">
        <button type="button" class="h3-chip" data-give="song" :class="{ need: h.need === 'song' }" :title="h.need === 'song' ? t('home3.needSong') : undefined" :aria-expanded="songOpen" aria-haspopup="true" @click="openSong"><Icon name="song" :size="20" />{{ t('home3.song') }}</button>
        <div v-if="songOpen" class="hv-pop fl-songpop" role="menu" :aria-label="t('flow.addSong')">
          <label class="hv-o" role="menuitem"><Icon name="music" :size="16" />{{ t('flow.songPop.file') }}<small>{{ t('flow.songPop.fileHint') }}</small>
            <input type="file" class="hv-in" :accept="h.ACCEPT.song" :aria-label="t('home.srcTitle.song')" @change="chosen"></label>
          <div class="hv-gp">{{ t('flow.songPop.lib') }}</div>
          <div class="hv-lib">
            <input v-model="q" type="search" class="field-in" :placeholder="t('homemodes.libFind')" :aria-label="t('homemodes.libFind')">
            <p v-if="libState === 'loading'" class="hv-mu"><i class="spin" /> {{ t('home.loading') }}</p>
            <p v-else-if="libState === 'error'" class="hv-mu">{{ t('homemodes.libErr') }}</p>
            <p v-else-if="!songs.length" class="hv-mu">{{ t('homemodes.libEmpty') }}</p>
            <p v-else-if="!found.length" class="hv-mu">{{ t('homemodes.libNone') }}</p>
            <div class="hv-libl" role="group" :aria-label="t('homemodes.fromLib')"><button v-for="s in found" :key="s.id" type="button" class="hv-o" @click="pickSong(s.id)">
              <Icon name="music" :size="16" /><span class="hv-ell">{{ s.title || s.name }}</span><small>{{ mmss(+s.duration) }}</small></button></div>
          </div>
        </div>
      </div>

      <span v-if="h.photo" class="h3-chip has"><img :src="h.photo.url" alt=""><b :title="h.photo.name">{{ h.photo.from_video || t('home.src.photo') }}</b><i v-if="h.photo.from_video">{{ t('home.fromVideo') }}</i>
        <span v-if="roles" class="fl-role" role="radiogroup" :aria-label="t('flow.photoRole.label')">
          <button v-for="r in (['hero', 'start'] as const)" :key="r" type="button" role="radio" :aria-checked="h.photoRole === r" :title="t(`flow.photoRole.${r}Hint`)" @click="h.setPhotoRole(r)">{{ t(`flow.photoRole.${r}`) }}</button></span>
        <i v-if="h.photoNote" class="hv-ell">{{ h.photoNote }}</i>
        <button type="button" class="hv-x" :aria-label="`${t('home.remove')}: ${h.photo.from_video || t('home.src.photo')}`" :title="t('home.remove')" @click="h.set('autoPhoto', null)"><Icon name="close" :size="14" /></button></span>
      <template v-else>
        <label class="h3-chip" data-give="photo" :class="{ need: h.need === 'photo' }" :title="h.need === 'photo' ? t('home3.needPhoto') : undefined"><Icon name="photo" :size="20" />{{ t('home3.photo') }}<input type="file" class="hv-in" :accept="h.ACCEPT.photo" :aria-label="t('home.srcTitle.photo')" @change="chosen"></label>
        <label class="h3-chip"><Icon name="video" :size="20" />{{ t('home3.video') }}<input type="file" class="hv-in" :accept="h.ACCEPT.video" :aria-label="t('home.srcTitle.video')" @change="chosen"></label>
      </template>
      <span v-if="h.loading" class="h3-chip has"><i class="spin" />{{ t('home.loading') }}</span>
      <span id="h3-at" class="h3-at">{{ t('home3.at') }}</span>
    </div>
    </div>

    <div class="hv-atw"><div v-if="pop" ref="popEl" class="hv-pop hv-act-pop">
      <input v-if="pop === 'btn'" ref="searchEl" v-model="aq" type="search" class="field-in" :placeholder="t('homemodes.actFind')" :aria-label="t('homemodes.actFind')" aria-controls="hv-act-list" :aria-activedescendant="nPick ? activeId : undefined" @keydown="nav">
      <input v-if="pop === 'item'" ref="searchEl" v-model="aq" type="search" class="field-in" :placeholder="t('homemodes.itemFind')" :aria-label="t('homemodes.itemFind')" aria-controls="hv-item-list" :aria-activedescendant="nPick ? activeId : undefined" @keydown="nav">
      <template v-if="pop !== 'item'">
        <div v-if="pop === 'at'" class="hv-gp">{{ t('homemodes.actTitle') }}</div>
        <ActorRows :items="rows" :active="aSel < nAct ? aSel : -1" :note="pop === 'btn'" @pick="choose" @hover="aSel = $event" />
      </template>
      <ItemRows v-if="pop === 'at' || pop === 'item'" :items="itemRows" :active="activeItem" :note="pop === 'item'" :head="pop === 'at'" @pick="chooseItem" @hover="hoverItem" />
      <button v-if="pop === 'item' && h.itemsAll.length" type="button" class="hv-o" @click="newItem"><Icon name="plus" :size="16" />{{ t('homemodes.itemCreate') }}</button>
      <template v-if="pop === 'btn'">
        <div class="hv-gp">{{ t('flow.heroPop.or') }}</div>
        <label class="hv-o"><Icon name="image" :size="16" />{{ t('flow.heroPop.photo') }}<input type="file" class="hv-in" :accept="h.ACCEPT.photo" :aria-label="t('flow.heroPop.photo')" @change="chosen"></label>
        <button v-if="canWords" type="button" class="hv-o" @click="openWords"><Icon name="pen" :size="16" />{{ t('flow.heroPop.words') }}</button>
        <button v-if="h.actors.length" type="button" class="hv-o" @click="newActor"><Icon name="user" :size="16" />{{ t('flow.heroPop.create') }}</button>
      </template>
    </div></div>
    <div v-if="words && canWords" class="fl-words">
      <HeroKind :model-value="f.heroKind || 'person'" @update:model-value="h.set('heroKind', $event)" />
      <textarea ref="wordsEl" class="field-in" rows="2" maxlength="1200" :aria-label="t('home.heroOwn')" :value="f.heroText || ''" :placeholder="t('home.heroOwnPh')"
        @input="h.set('heroText', ($event.target as HTMLTextAreaElement).value)" @keydown.esc.stop="words = false" />
      <div class="fl-words-ft"><small class="hv-mu">{{ t('home.heroOwnNote') }}</small><button type="button" class="btn hv-sm" @click="words = false">{{ t('home.got') }}</button></div>
    </div>
    <p v-if="h.castNote || h.castClipNote" class="hv-hint hv-castnote" role="status">{{ h.castNote || t('homemodes.castClipOne') }}</p>
    <div v-if="h.err" class="hv-err" role="alert"><Icon name="warn" :size="16" /><span>{{ h.err }}</span><button type="button" class="link-btn" @click="h.err = ''">{{ t('home.got') }}</button></div>
  </div>
</template>
