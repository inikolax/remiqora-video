<script setup lang="ts">
// «Начать с готового холста» (both modes, right under the start block): the canvas's
// templates as cards - the server's own list (lib/templates list(): the user's two newest first, then the built-in
// ones in their order), «Пустой холст» and «Все шаблоны · N» (the templates window). A card draws its template small
// from what the server says of it (`mini` - its node types by layers, `needs` - the empty inputs to fill, graph_io.digest):
// nodes coloured by their ribbon step (lib/flow.ts), named as the canvas names them (lib/graphDoc.ts typeTitle). A click
// makes the graph with the home's frame and model and opens its canvas (what GraphStart.vue did with its cards).
// `bare`: inside «С чего начать» (StartHere.vue), whose heading and switch stand above it - only the line about templates.
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import TemplatesModal from '../graph/TemplatesModal.vue'
import { post } from '../../lib/api'
import { banner } from '../../lib/store'
import { STEP_COLOR, nodeStep } from '../../lib/flow'
import { typeTitle } from '../../lib/graphDoc'
import { list, type Tpl } from '../../lib/templates'
import { onShelf } from '../../lib/tplGallery'
import { injectHome } from '../../lib/useHome'

defineProps<{ bare?: boolean }>()
type Cell = { type: string; n: number }
type Card = Tpl & { mini?: Cell[][]; needs?: string[]; sample?: string[] }
const SHOWN = 3   // template cards; with «Пустой холст» and «Все шаблоны» they fill two rows of three

const h = injectHome()
const router = useRouter()
const { t, locale } = useI18n()
const all = ref<Card[]>([])
const shown = computed(() => [...[...all.value.filter((x) => x.own)].sort((a, b) => (b.saved || 0) - (a.saved || 0)).slice(0, 2), ...all.value.filter((x) => !x.own)].slice(0, SHOWN))
const load = async () => { try { all.value = (await list()).filter((x) => onShelf(x, 'graph')) } catch (e) { banner((e as Error).message) } }
onMounted(load)
watch(locale, load)   // the built-in templates have an English twin
const modal = ref(false)
const busy = ref('')
async function create(tp: Tpl | null) {
  if (busy.value) return
  busy.value = tp?.id || 'empty'
  try {
    const r = await post('/api/graphs', { name: tp?.name || t('idea.graph'), aspect: h.aspect, template: tp?.id || null, video_model: h.videoId })
    modal.value = false
    router.push(`/g/${r.project}`)
  } catch (e) { banner((e as Error).message); busy.value = '' }
}

// a node of the small picture: its name as the canvas has it (×3 for three of a kind), the colour of its ribbon step
const color = (type: string) => { const s = type === 'scene' ? 'shoot' : nodeStep(type); return s ? STEP_COLOR[s] : '#8a8a9b' }
const label = (c: Cell) => `${typeTitle(c.type)}${c.n > 1 ? ` ×${c.n}` : ''}`
const names = (a: string[]) => a.map((x) => typeTitle(x).toLowerCase()).join(', ')
// what to give: the empty inputs; a template that comes with an example inside says what to replace with one's own
const need = (tp: Card) => (tp.needs?.length ? t('homemodes.tplNeed', { list: names(tp.needs) }) : tp.sample?.length ? t('homemodes.tplSample', { list: names(tp.sample) }) : t('homemodes.tplNeedNone'))
</script>

<template>
  <section class="hv-sec" :aria-label="t('homemodes.canvasH')">
    <p v-if="bare" class="cv-about">{{ t('homemodes.tplAbout') }}</p>
    <h2 v-else class="hv-h">{{ t('homemodes.canvasH') }}<span>{{ t('homemodes.tplAbout') }}</span></h2>
    <div class="cv-tpls">
      <button v-for="tp in shown" :key="tp.id" type="button" class="cv-tpl" :disabled="!!busy" :title="tp.about" :aria-label="t('homemodes.canvasOpen', { name: tp.name })" @click="create(tp)">
        <h3>{{ busy === tp.id ? t('home.canvasBusy') : tp.name }}<em v-if="tp.own">{{ t('homemodes.tplMine') }}</em></h3>
        <span class="cv-mini" aria-hidden="true">
          <template v-for="(col, i) in tp.mini || []" :key="i">
            <span v-if="i" class="cv-ln" />
            <span class="cv-col"><span v-for="c in col" :key="c.type" class="cv-m" :style="{ '--c': color(c.type) }" :title="label(c)"><span>{{ label(c) }}</span></span></span>
          </template>
        </span>
        <span class="cv-need">{{ need(tp) }}</span>
      </button>
      <button type="button" class="cv-tpl cv-blank" :disabled="!!busy" @click="create(null)">
        <span class="cv-plus"><Icon name="plus" :size="20" /></span>
        <h3>{{ busy === 'empty' ? t('home.canvasBusy') : t('homemodes.emptyCanvas') }}</h3><span class="cv-need">{{ t('homemodes.tplBlankSub') }}</span>
      </button>
      <button type="button" class="cv-all" :disabled="!!busy" @click="modal = true">{{ t('homemodes.allTpl') }}{{ all.length ? ` · ${all.length}` : '' }}</button>
    </div>
    <TemplatesModal :open="modal" mode="new" :model="h.videoId" @close="modal = false" @pick="create" />
  </section>
</template>
