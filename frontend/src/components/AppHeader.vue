<script setup lang="ts">
// The header, one band in two halves. Left - where you are: the brand, which video and its stages with their state
// (ProjectRail). Right - the machine and the pages: the cloud chip (cloud mode), what the video card is doing
// (StatusBar: a button with two level meters and its panel), the places («Библиотека», «Лаборатория» / «Студия»), the
// tools as icons («Настройки», «Справка») and the interface's language (RU | EN). On a phone the pages and the language
// are one menu. «Поиск» (Ctrl+K) opens the global search over videos, actors, items, LoRA and songs (SearchSheet).
// The writer's model is chosen on «Настройки» → «Сценарист» and shown in the footer.
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from './Icon.vue'
import ProjectRail from './ProjectRail.vue'
import StatusBar from './StatusBar.vue'
import CloudChip from './CloudChip.vue'
import SearchSheet from './SearchSheet.vue'
import { S, reloadWords } from '../lib/store'
import { setLocale, type LocaleCode } from '../i18n'

const route = useRoute()
const view = computed(() => String(route.name || ''))
const inLibrary = computed(() => ['library', 'actor', 'actornew', 'actorview'].includes(view.value))
const { t, locale } = useI18n()
function pickLocale(next: LocaleCode) {
  if (locale.value === next) return
  setLocale(next)
  locale.value = next
  reloadWords()   // the server's words (model cards, problems) in the new language
}

// the phone's menu: the pages and the language (on a wider window they stand in the band and this stays closed)
const menu = ref(false)
const away = () => { menu.value = false }
const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') menu.value = false }
// the global search (SearchSheet): the header's button or Ctrl+K / ⌘K on any screen (by the key's place, so the
// Russian layout's Ctrl+Л works too)
const search = ref(false)
const hotkey = (e: KeyboardEvent) => {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.code === 'KeyK') { e.preventDefault(); menu.value = false; search.value = !search.value }
}
watch(() => route.fullPath, away)
onMounted(() => { document.addEventListener('click', away); document.addEventListener('keydown', esc); document.addEventListener('keydown', hotkey) })
onUnmounted(() => { document.removeEventListener('click', away); document.removeEventListener('keydown', esc); document.removeEventListener('keydown', hotkey) })
</script>

<template>
  <header class="top">
    <router-link class="brand" to="/" :aria-label="t('header.home')" :title="t('header.tagline')"><span class="mark" aria-hidden="true"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="white" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6.5 7l5.5 11 5.5-11" /></svg></span>
      <span class="brand-t"><b>Remiqora Video</b><small>{{ t('header.tagline') }}</small></span></router-link>
    <ProjectRail />
    <CloudChip />
    <StatusBar />
    <div class="top-more" @click.stop>
      <button type="button" class="top-search" :title="t('sendto.searchTitle')" :aria-label="t('sendto.searchTitle')" aria-haspopup="dialog" :aria-expanded="search"
        aria-keyshortcuts="Control+K" @click="menu = false; search = true"><Icon name="search" :size="18" /><span>{{ t('sendto.search') }}</span><kbd>Ctrl K</kbd></button>
      <button type="button" class="top-menu-btn" :title="t('header.menu')" :aria-label="t('header.menu')" aria-haspopup="true" aria-controls="top-nav" :aria-expanded="menu" @click="menu = !menu"><Icon name="menu" :size="20" /></button>
      <div id="top-nav" class="top-nav" :class="{ open: menu }">
        <nav class="top-pages" :aria-label="t('header.section')">
          <router-link v-if="view === 'lab'" to="/" class="nav-l" :title="t('header.studioTitle')" :aria-label="t('header.studio')"><Icon name="film" :size="20" /><span>{{ t('header.studio') }}</span></router-link>
          <router-link to="/library" class="nav-l" :class="{ on: inLibrary }" :aria-current="inLibrary ? 'page' : undefined" :title="t('library.navTitle')" :aria-label="t('library.nav')"><Icon name="folder" :size="20" /><span>{{ t('library.nav') }}</span></router-link>
          <router-link v-if="view !== 'lab'" to="/lab" class="nav-l" :title="t('header.labTitle')" :aria-label="t('header.lab')"><Icon name="flask" :size="20" /><span>{{ t('header.lab') }}</span></router-link>
          <!-- «Собрать граф» (#/make): the form that builds a canvas graph - an experiment beside the autopilot, marked so -->
          <router-link to="/make" class="nav-l nav-exp" :class="{ on: view === 'make' }" :aria-current="view === 'make' ? 'page' : undefined" :title="t('header.makeTitle')" :aria-label="t('header.make') + ' (' + t('header.experimental') + ')'"><Icon name="nodes" :size="20" /><span>{{ t('header.make') }}</span><em class="exp-tag">{{ t('header.experimental') }}</em></router-link>
          <i class="nav-sep" aria-hidden="true" />
          <router-link to="/settings" class="nav-l util" :class="{ on: view === 'settings' }" :aria-current="view === 'settings' ? 'page' : undefined" :title="t('header.settingsTitle')" :aria-label="t('header.settings')"><Icon name="gear" :size="18" /><span>{{ t('header.settings') }}</span></router-link>
          <!-- the app's help window (Remiqora's way); the full reference is a button inside it and at #/help -->
          <button type="button" class="nav-l util" :title="t('header.helpTitle')" :aria-label="t('header.help')" @click.stop="S.guide = 'app'; menu = false"><Icon name="help" :size="18" /><span>{{ t('header.help') }}</span></button>
        </nav>
        <div class="lang-seg" role="group" :aria-label="t('header.language')">
          <button type="button" :class="{ on: locale === 'ru' }" :aria-pressed="locale === 'ru'" :title="t('header.langRu')" lang="ru" @click="pickLocale('ru')">RU</button>
          <button type="button" :class="{ on: locale === 'en' }" :aria-pressed="locale === 'en'" :title="t('header.langEn')" lang="en" @click="pickLocale('en')">EN</button>
        </div>
      </div>
    </div>
    <SearchSheet :open="search" @close="search = false" />
  </header>
</template>
