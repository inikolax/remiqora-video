<script setup lang="ts">
// The global search (the header's «Поиск», Ctrl+K - like Krea's): one field over the studio's own lists - the videos and
// canvases (/api/projects), actors, items, the LoRA catalogue, songs - and the commands (lib/commands.ts: screens,
// creating, a few harmless actions, the hotkeys). Results come grouped, each
// with its picture where it has one; ↑ ↓ move, Enter opens, Esc closes. Every list is read when the sheet opens (they
// are small: hundreds at most), so the search itself runs in the page. On a phone the sheet is the whole screen.
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import Icon from './Icon.vue'
import { S, loadProjects } from '../lib/store'
import { faceUrl, listActors, listSongs, type Actor, type Song } from '../lib/library'
import { itemPhoto, listItems, type Item } from '../lib/items'
import { C, loadCatalog } from '../lib/loraCatalog'
import { dur, when } from '../lib/format'
import { commands, hotkeys, type Command } from '../lib/commands'
import { list as listTemplates, type Tpl } from '../lib/templates'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const router = useRouter()

type Group = 'commands' | 'videos' | 'actors' | 'items' | 'loras' | 'songs'
interface Hit { id: string; g: Group; title: string; sub: string; pic?: string; icon: string; to: string; hay: string; rank?: number; cmd?: Command }

const q = ref('')
const input = ref<HTMLInputElement | null>(null)
const listEl = ref<HTMLElement | null>(null)
const active = ref(0)
const loading = ref(false)
const actors = ref<Actor[]>([])
const items = ref<Item[]>([])
const songs = ref<Song[]>([])
const templates = ref<Tpl[]>([])
const showKeys = ref(false)   // «Горячие клавиши»: the list takes the results' place
const route = useRoute()

// the lists, read anew on every opening (a failed one simply has no results)
async function load() {
  loading.value = true
  await Promise.allSettled([
    loadProjects(),
    listActors().then((x) => { actors.value = x }),
    listItems().then((x) => { items.value = x }),
    listSongs().then((x) => { songs.value = x }),
    loadCatalog(),
    listTemplates().then((x) => { templates.value = x }),
  ])
  loading.value = false
}
let before: HTMLElement | null = null
watch(() => props.open, async (on) => {
  if (on) {
    before = document.activeElement as HTMLElement | null
    q.value = ''
    active.value = 0
    showKeys.value = false
    document.body.classList.add('modal-open')
    load()
    await nextTick()
    input.value?.focus()
  } else {
    document.body.classList.remove('modal-open')
    before?.focus?.()
  }
})

const norm = (s: string) => s.toLowerCase().replace(/ё/g, 'е')
const KIND = ['board', 'manual', 'clip', 'graph']
const cmdHits = computed<Hit[]>(() => commands({ path: route.path, templates: templates.value })
  .map((c) => ({ id: `c:${c.id}`, g: 'commands' as Group, title: c.title, sub: c.sub || '', icon: c.icon, to: c.to || '', hay: c.words, cmd: c })))
const all = computed<Hit[]>(() => {
  const out: Hit[] = []
  for (const p of [...S.projects].sort((a, b) => (b.updated || 0) - (a.updated || 0))) {
    const kind = t(`shelf.kind.${KIND.includes(p.kind) ? p.kind : 'board'}`)
    const len = p.seconds ? dur(p.seconds) : ''
    out.push({ id: `v:${p.id}`, g: 'videos', title: p.name || t('header.untitled'), sub: [kind, len, when(p.updated)].filter(Boolean).join(', '),
      pic: p.poster || p.photo || undefined, icon: p.kind === 'graph' ? 'layers' : p.kind === 'clip' ? 'music' : 'film',
      to: p.type === 'graph' ? `/g/${p.id}` : `/p/${p.id}`, hay: `${p.name} ${kind}` })
  }
  for (const a of actors.value) {
    out.push({ id: `a:${a.id}`, g: 'actors', title: a.name, sub: t(`library.kindOne.${['person', 'animal', 'robot', 'creature'].includes(a.kind) ? a.kind : 'person'}`),
      pic: faceUrl(a) || undefined, icon: 'user', to: `/library/actors/${a.id}`, hay: `${a.name} ${a.look_ru} ${a.look_en} ${a.outfit_ru} ${a.outfit_en}` })
  }
  for (const x of items.value) {
    out.push({ id: `i:${x.id}`, g: 'items', title: x.name, sub: x.desc_ru || x.desc_en || '', pic: itemPhoto(x) || undefined, icon: 'box',
      to: `/library/items/${x.id}`, hay: `${x.name} ${x.desc_ru} ${x.desc_en}` })
  }
  for (const e of C.list) {
    const name = e.parsed ? e.name : e.file
    out.push({ id: `l:${e.key}`, g: 'loras', title: name, sub: [e.model_name, e.parsed ? t(`lora.type.${e.type || 'other'}`) : t('sendto.unsorted'), e.trigger].filter(Boolean).join(', '),
      icon: 'layers', to: `/library/loras?q=${encodeURIComponent(name)}`, hay: `${e.name} ${e.file} ${e.trigger} ${e.trigger_file} ${e.model_name}` })
  }
  for (const s of songs.value) {
    out.push({ id: `s:${s.id}`, g: 'songs', title: s.title, sub: [dur(s.duration), s.has_lyrics ? t('sendto.lyrics') : ''].filter(Boolean).join(', '),
      icon: 'music', to: '/library/songs', hay: s.title })
  }
  return out
})

// every word of the query must be somewhere; a name that starts with the query ranks first, then a name that has it
const MAX = 6
const ORDER: Group[] = ['videos', 'actors', 'items', 'loras', 'songs']
const groups = computed(() => {
  const words = norm(q.value).split(/\s+/).filter(Boolean)
  if (!words.length) {
    const recent = all.value.filter((h) => h.g === 'videos').slice(0, 4)
    return [
      { g: 'videos' as Group, label: t('sendto.recent'), hits: recent, more: 0, to: '' },
      { g: 'commands' as Group, label: t('journal.cmd.quick'), hits: cmdHits.value.filter((h) => h.cmd!.quick), more: 0, to: '' },
    ].filter((x) => x.hits.length)
  }
  const whole = norm(q.value.trim())
  // the name matches anywhere; the description only at a word's start («ни» finds «Ника», not every «длинные» in a look)
  const match = (h: Hit) => {
    const name = norm(h.title)
    const desc = ` ${norm(h.hay || '').replace(/[^\p{L}\p{N}]+/gu, ' ')} ${name.replace(/[^\p{L}\p{N}]+/gu, ' ')}`
    return words.every((w) => (h.g !== 'commands' && name.includes(w)) || desc.includes(` ${w}`))
  }
  const rank = (h: Hit) => (norm(h.title).startsWith(whole) ? 0 : norm(h.title).includes(whole) ? 1 : 2)
  const found = all.value.concat(cmdHits.value).filter(match).map((h) => ({ ...h, rank: rank(h) }))
  const group = (g: Group) => {
    const hits = found.filter((h) => h.g === g).sort((a, b) => a.rank! - b.rank!)
    const commands_ = g === 'commands'
    return { g, label: commands_ ? t('journal.cmd.group') : t(`sendto.g.${g}`), hits: hits.slice(0, commands_ ? 8 : MAX),
      more: commands_ ? 0 : Math.max(0, hits.length - MAX), to: commands_ ? '' : `/library/${g}` }
  }
  // the commands lead when one is what was typed (by its name, or nothing of the studio's matches by name); else they follow
  const lead = found.some((h) => h.g === 'commands' && h.rank! < 2) || !found.some((h) => h.g !== 'commands' && h.rank! < 2)
  return (lead ? ['commands' as Group, ...ORDER] : [...ORDER, 'commands' as Group]).map(group).filter((x) => x.hits.length)
})
const flat = computed(() => groups.value.flatMap((x) => x.hits))
const total = computed(() => flat.value.length)
watch(q, () => { active.value = 0; showKeys.value = false; listEl.value?.scrollTo({ top: 0 }) })

function go(h?: Hit) {
  if (!h) return
  if (h.cmd?.keys) { showKeys.value = true; input.value?.focus(); nextTick(() => listEl.value?.scrollTo({ top: 0 })); return }
  emit('close')
  if (h.to) router.push(h.to)
  else h.cmd?.run?.(router)
}
function key(e: KeyboardEvent) {
  if (showKeys.value) {   // the keys' list: the arrows scroll it, Esc goes back to the results
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); listEl.value?.scrollBy({ top: e.key === 'ArrowDown' ? 80 : -80 }) }
    else if (e.key === 'Escape') { e.preventDefault(); showKeys.value = false }
    return
  }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    if (!total.value) return
    active.value = (active.value + (e.key === 'ArrowDown' ? 1 : -1) + total.value) % total.value
    nextTick(() => listEl.value?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }))
  } else if (e.key === 'Enter') { e.preventDefault(); go(flat.value[active.value]) }
  else if (e.key === 'Escape') { e.preventDefault(); emit('close') }
}
const indexOf = (h: Hit) => flat.value.indexOf(h)
// the matched part of a name, for <mark>
function parts(title: string) {
  const w = norm(q.value.trim())
  const k = w ? norm(title).indexOf(w) : -1
  return k < 0 ? [title, '', ''] : [title.slice(0, k), title.slice(k, k + w.length), title.slice(k + w.length)]
}
</script>

<template>
  <Teleport to="body">
    <Transition name="hm-fade">
      <div v-if="open" class="gs-back" @mousedown.self="emit('close')">
        <div class="gs" role="dialog" aria-modal="true" :aria-label="t('sendto.search')">
          <div class="gs-field">
            <Icon name="search" :size="20" />
            <input ref="input" v-model="q" type="search" role="combobox" aria-autocomplete="list" aria-controls="gs-list" :aria-expanded="total > 0"
              :aria-activedescendant="flat[active] ? `gs-${flat[active].id}` : undefined" :placeholder="t('sendto.ph')" :aria-label="t('sendto.search')"
              autocomplete="off" spellcheck="false" enterkeyhint="go" @keydown="key">
            <kbd class="gs-esc" aria-hidden="true">Esc</kbd>
            <button type="button" class="gs-cancel" @click="emit('close')">{{ t('sendto.cancel') }}</button>
          </div>

          <div v-if="showKeys" ref="listEl" class="gs-list gs-keys">
            <button type="button" class="gs-back-btn" @click="showKeys = false; input?.focus()"><Icon name="back" :size="16" />{{ t('journal.cmd.back') }}</button>
            <section v-for="g in hotkeys()" :key="g.title" class="gs-g">
              <h3>{{ g.title }}</h3>
              <dl><div v-for="[act, keys] in g.rows" :key="act"><dt>{{ act }}</dt><dd><kbd v-for="(k, i) in keys.split(' + ')" :key="i">{{ k }}</kbd></dd></div></dl>
            </section>
          </div>
          <div v-else id="gs-list" ref="listEl" class="gs-list" role="listbox" :aria-label="t('sendto.search')">
            <p v-if="loading && !total" class="gs-note" role="status"><i class="spin" /> {{ t('sendto.loading') }}</p>
            <p v-else-if="q.trim() && !total" class="gs-note" role="status">{{ t('sendto.none', { q: q.trim() }) }}</p>
            <section v-for="x in groups" :key="x.g" class="gs-g" role="group" :aria-label="x.label">
              <h3>{{ x.label }}</h3>
              <div v-for="h in x.hits" :id="`gs-${h.id}`" :key="h.id" class="gs-hit" role="option" :aria-selected="indexOf(h) === active"
                :data-g="h.g" @mousemove="active = indexOf(h)" @click="go(h)">
                <span class="gs-pic" :class="{ face: h.g === 'actors' || h.g === 'items' }">
                  <img v-if="h.pic" :src="h.pic" alt="" loading="lazy"><Icon v-else :name="h.icon" :size="18" /></span>
                <span class="gs-t"><b><template v-for="(p, k) in parts(h.title)" :key="k"><mark v-if="k === 1 && p">{{ p }}</mark><template v-else>{{ p }}</template></template></b>
                  <small v-if="h.sub">{{ h.sub }}</small></span>
                <Icon class="gs-go" name="forward" :size="16" />
              </div>
              <router-link v-if="x.more && x.to" class="gs-more" :to="x.to" @click="emit('close')">{{ t('sendto.more', { n: x.more }) }}</router-link>
            </section>
          </div>

          <footer class="gs-foot"><span>{{ t('sendto.keys') }}</span><span v-if="q.trim() && total" class="gs-n">{{ t('sendto.results', total) }}</span></footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
