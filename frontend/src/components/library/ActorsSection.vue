<script setup lang="ts">
// «Актёры»: a wall of portraits (4:5 tiles, the name and the kind over the photo, a mark only
// when something is missing), a search and the kinds with their numbers. The first tile makes a new actor. A chosen
// actor (the route's #/library/actors/<id>) is one card at the right, instead of the wall on a narrow screen; with
// nobody chosen the wall has the whole width. A picture dropped on the wall makes an actor from it and opens the form.
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import Icon from '../Icon.vue'
import ActorCard from './ActorCard.vue'
import { banner } from '../../lib/store'
import { baseName, createActor, faceUrl, hasFace, hasSheet, hasVoice, isImage, uploadPhoto, KINDS, type Actor } from '../../lib/library'

const props = defineProps<{ actors: Actor[] | null; unavailable?: boolean; error?: string; aid?: string }>()
const emit = defineEmits<{ reload: [] }>()
const { t } = useI18n()
const router = useRouter()

const q = ref('')
const kind = ref<'all' | string>('all')
const over = ref(false)
const busy = ref(false)

const usedOf = (a: Actor) => a.used || []
const sorted = computed(() => [...(props.actors || [])].sort((a, b) => usedOf(b).length - usedOf(a).length || a.name.localeCompare(b.name)))
const shown = computed(() => {
  const w = q.value.trim().toLowerCase()
  return sorted.value.filter((a) => (kind.value === 'all' || a.kind === kind.value)
    && (!w || `${a.name} ${a.look_ru} ${a.look_en}`.toLowerCase().includes(w)))
})
// the kinds that exist, with their numbers (a kind nobody has is not shown as an empty button)
const count = (k: string) => (props.actors || []).filter((a) => k === 'all' || a.kind === k).length
const kinds = computed(() => ['all', ...KINDS].filter((k) => k === 'all' || count(k) > 0 || kind.value === k))
const chosen = computed(() => (props.actors || []).find((a) => a.id === props.aid) || null)
// an id in the address that the library does not have (deleted, a stale link): say so and go to the wall
watch(() => [props.actors, props.aid] as const, ([l, id]) => {
  if (l && id && !l.some((a) => a.id === id)) { banner(t('library.gone')); router.replace('/library/actors') }
}, { immediate: true })
const kindName = (k: string) => t(`library.kindOne.${KINDS.includes(k as any) ? k : 'person'}`)
const pick = (a: Actor) => router.push(`/library/actors/${a.id}`)
const closeCard = () => router.push('/library/actors')
function reset() { q.value = ''; kind.value = 'all' }
// what is missing from an actor: the tile says so (nothing on a complete one)
const lack = (a: Actor) => [!hasFace(a) && t('actorwall.lackFace'), !hasSheet(a) && t('actorwall.lackSheet'), !hasVoice(a) && t('actorwall.lackVoice')].filter(Boolean).join(' · ')

function deleted() {
  closeCard()
  emit('reload')
}
async function dropped(ev: DragEvent) {
  over.value = false
  const f = [...(ev.dataTransfer?.files || [])].find(isImage)
  if (!f || busy.value) return
  busy.value = true
  try {
    const a = await createActor(baseName(f) || t('library.untitled'))
    await uploadPhoto(a.id, f)
    router.push(`/library/actors/${a.id}/edit`)
  } catch (e) { banner((e as Error).message) } finally { busy.value = false }
}
const isFileDrag = (ev: DragEvent) => [...(ev.dataTransfer?.types || [])].includes('Files')
function dragOver(ev: DragEvent) { if (isFileDrag(ev)) { ev.preventDefault(); over.value = true } }
</script>

<template>
  <section aria-labelledby="lib-actors-h" class="aw" :class="{ 'aw-card': !!chosen }">
    <div class="aw-bar">
      <h2 id="lib-actors-h">{{ t('library.actorsTitle') }}</h2>
      <label class="lib-search"><Icon name="search" :size="16" />
        <input v-model="q" type="search" :placeholder="t('library.find')" :aria-label="t('library.findLabel')"></label>
      <div class="aw-kinds" role="group" :aria-label="t('library.kinds')">
        <button v-for="k in kinds" :key="k" type="button" :aria-pressed="kind === k" @click="kind = k">{{ t(`library.kind.${k}`) }}<span>{{ count(k) }}</span></button>
      </div>
    </div>

    <p v-if="actors === null" class="lib-note">{{ t('common.loading') }}</p>
    <p v-else-if="unavailable" class="lib-empty">{{ t('library.unavailable') }}</p>
    <p v-else-if="error" class="lib-err">{{ t('library.loadFailed', { msg: error }) }}</p>
    <div v-else class="aw-stage">
      <div class="aw-main">
        <div class="aw-wall" :class="{ over }" @dragover="dragOver" @dragleave.self="over = false" @drop.prevent="dropped">
          <div v-if="over" class="lib-over">{{ t('library.dropHere') }}</div>
          <router-link class="aw-face aw-add" to="/library/actors/new"><span><i aria-hidden="true">+</i>{{ t('actorwall.new') }}<small>{{ t('actorwall.newSub') }}</small></span></router-link>
          <button v-for="a in shown" :key="a.id" type="button" class="aw-face" :aria-current="a.id === aid ? 'true' : undefined" :aria-label="`${a.name}, ${kindName(a.kind)}${lack(a) ? ', ' + lack(a) : ''}`" @click="pick(a)">
            <img v-if="faceUrl(a)" :src="faceUrl(a)" alt="" loading="lazy">
            <span v-else class="aw-noface" aria-hidden="true"><Icon name="user" :size="34" /></span>
            <span v-if="lack(a)" class="aw-lack">{{ lack(a) }}</span>
            <span class="aw-nm">{{ a.name }}<small>{{ kindName(a.kind) }}</small></span>
          </button>
        </div>
        <div v-if="!shown.length" class="lib-empty" style="margin-top: 12px">
          <template v-if="!actors.length">{{ t('library.actorsEmpty') }}</template>
          <template v-else>{{ t('library.nobody') }} <button type="button" class="btn lib-btn-sm" @click="reset">{{ t('library.resetFilters') }}</button></template>
        </div>
        <p class="lib-note" style="margin-top: 12px">{{ t('library.dropHint') }}</p>
      </div>
      <ActorCard v-if="chosen" :key="chosen.id" :actor="chosen" @close="closeCard" @deleted="deleted" @reload="emit('reload')" />
    </div>
  </section>
</template>
