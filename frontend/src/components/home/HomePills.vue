<script setup lang="ts">
// The video's settings in the composer's foot, as quiet buttons - an icon, a muted label,
// the value in bold: «Получится» (what the studio made of what was given - overridable), «Формат», «Длина», «Вид», and
// in «Профи» «Модель» and «Качество». Each opens one small list under it (one open at a time; Esc, a click outside or a
// change of mode close it). A choice writes the home's own fields (lib/useHome.ts) - nothing here is a copy. The LoRA,
// the stage switches, the music and the hero in words live in the steps' panels (FlowSteps.vue). `only` shows some of
// them: the home's form puts «Получится» in its own section and the rest under «Как это выглядит».
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import LookPick from '../LookPick.vue'
import { S } from '../../lib/store'
import { LENGTHS } from '../../lib/consts'
import { L, loadLooks, lookName, lookOf, tileStyle, AUTO } from '../../lib/looks'
import { mins, mmss } from '../../lib/format'
import { injectHome } from '../../lib/useHome'

type Id = 'kind' | 'model' | 'frame' | 'len' | 'look' | 'quality'
const props = defineProps<{ only?: Id[] }>()
const h = injectHome()
const { t, locale } = useI18n()
const pro = computed(() => h.mode === 'pro')
const has = (id: Id) => !props.only || props.only.includes(id)
const root = ref<HTMLElement | null>(null)
const open = ref<Id | ''>('')
const popEl = ref<HTMLElement | null>(null)
const pos = ref({ top: '0px', left: '0px' })
let from: HTMLElement | null = null
async function toggle(id: Id, e: Event) {
  const btn = e.currentTarget as HTMLElement
  if (open.value === id) { open.value = ''; return }
  from = btn
  open.value = id
  await nextTick()
  const host = popEl.value?.offsetParent as HTMLElement | null   // the line's box: the list is placed in it
  if (!host || !popEl.value) return
  const r = btn.getBoundingClientRect(), c = host.getBoundingClientRect()
  pos.value = { top: `${r.bottom - c.top + 6}px`, left: `${Math.max(4, Math.min(r.left - c.left, c.width - popEl.value.offsetWidth - 4))}px` }
}
const close = (back = false) => { const b = from; open.value = ''; if (back) b?.focus() }
const outside = (e: Event) => { if (open.value && !root.value?.contains(e.target as Node)) open.value = '' }
const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && open.value) { e.stopPropagation(); close(true) } }
onMounted(() => { document.addEventListener('pointerdown', outside); document.addEventListener('keydown', esc); loadLooks().catch(() => {}) })
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', esc) })
watch(() => h.mode, () => { open.value = '' })
watch(locale, () => loadLooks().catch(() => {}))
const pick = (fn: () => void) => { fn(); close(true) }

// ---- Получится: as understood, or the user's own choice among the kinds that fit
const picked = computed(() => !!(h.f.what && h.f.what !== 'beat' && h.what === h.f.what))
// an idea taken from «С чего начать» keeps its kind until the song / photo it needs is given: said with what it waits for
const waits = computed(() => (h.need && h.f.what && h.f.what !== 'beat' && h.f.what !== h.what ? h.f.what : ''))
const kindVal = computed(() => (waits.value ? h.whatName(waits.value) : h.what ? h.whatName(h.what) : ''))
// ---- Формат
const FRAMES = ['16:9', '9:16', '1:1'] as const
// ---- Длина: a song's piece, or a story's seconds
const fmtS = (s: number) => (s >= 120 ? `${s / 60} ${t('common.min')}` : `${s} ${t('common.s')}`)
const lenKey = (k: string) => (k === 's30' ? 'S30' : k === 'best' ? 'Best' : k === 'own' ? 'Own' : 'Whole')
const lenValue = computed(() => (h.isClip ? t(`homemodes.len${lenKey(h.length)}`) : fmtS(h.f.seconds)))
const clipLens = computed(() => (['s30', 'best', 'whole', 'own'] as const))
// ---- Вид
// a «Мой вид» deleted since it was picked: the server takes «Решит сценарист» for it (looks.choose) - said so, not its id
const lookGone = computed(() => h.choice.look.startsWith('my_') && !!L.lang && !lookOf(h.choice.look) && !L.hidden.some((x) => x.id === h.choice.look))
const lookVal = computed(() => (h.choice.look === AUTO ? t('homemodes.lookAuto') : lookGone.value ? t('homemodes.lookGone') : lookName(h.choice.look)))
const fitsLook = (x: { models?: string[] | null }) => !x.models || !h.videoId || x.models.includes(h.videoId)
const lookGroups = computed(() => L.groups.filter((g) => g.id !== 'mine').map((g) => ({ ...g, items: L.looks.filter((x) => x.group === g.id && x.id !== AUTO && fitsLook(x)).slice(0, 3) })).filter((g) => g.items.length))
const setLook = (id: string) => pick(() => h.setChoice({ ...h.choice, look: id }))
// ---- Модель
const cards = computed(() => (S.cfg?.video_models || []).filter((m) => !m.imported))
const modelVal = computed(() => h.est?.model || cards.value.find((m) => m.id === h.videoId)?.short || h.videoId)
const perScene = (id: string) => (h.est?.models?.[id] != null ? mins(h.est.models[id]) : '')
// ---- Качество
const qVal = computed(() => t(`homemodes.q${h.quality === 'draft' ? 'Draft' : 'Final'}`))
const frameIcon = computed(() => (h.aspect === '9:16' ? 'tall' : h.aspect === '1:1' ? 'square' : 'wide'))
</script>

<template>
  <div ref="root" class="h3-sets" :aria-label="t('home3.setsAria')" role="group">
    <button v-if="has('kind')" type="button" class="h3-set" :aria-expanded="open === 'kind'" aria-haspopup="dialog" :aria-label="`${t('flow.cKind')}: ${kindVal || t('home3.kindAuto')}`" @click="toggle('kind', $event)">
      <Icon name="kind" :size="20" /><b v-if="kindVal">{{ kindVal }}</b><span v-else>{{ t('home3.kindAuto') }}</span>
      <i v-if="waits">· {{ t(h.need === 'photo' ? 'home3.waitsPhoto' : 'home3.waitsSong') }}</i><i v-else-if="picked">· {{ t('flow.kindPicked') }}</i></button>
    <button v-if="has('frame')" type="button" class="h3-set" :aria-expanded="open === 'frame'" aria-haspopup="dialog" :aria-label="`${t('flow.cFormat')}: ${h.aspect}`" :title="t('flow.cFormat')" @click="toggle('frame', $event)">
      <Icon :name="frameIcon" :size="20" /><b>{{ h.aspect }}</b></button>
    <button v-if="has('len')" type="button" class="h3-set" :aria-expanded="open === 'len'" aria-haspopup="dialog" :aria-label="`${t('flow.cLen')}: ${lenValue}`" :title="t('flow.cLen')" @click="toggle('len', $event)">
      <Icon name="time" :size="20" /><b>{{ lenValue }}</b></button>
    <button v-if="has('look')" type="button" class="h3-set" :aria-expanded="open === 'look'" aria-haspopup="dialog" @click="toggle('look', $event)">
      <Icon name="look" :size="20" /><span>{{ t('flow.cLook') }}</span><b>{{ lookVal }}</b></button>
    <button v-if="pro && has('model')" type="button" class="h3-set" :aria-expanded="open === 'model'" aria-haspopup="dialog" :aria-label="`${t('flow.cModel')}: ${modelVal}`" :title="t('flow.cModel')" @click="toggle('model', $event)">
      <Icon name="model" :size="20" /><b>{{ modelVal }}</b></button>
    <button v-if="pro && has('quality')" type="button" class="h3-set" :aria-expanded="open === 'quality'" aria-haspopup="dialog" :aria-label="`${t('flow.cQuality')}: ${qVal}`" :title="t('flow.cQuality')" @click="toggle('quality', $event)">
      <Icon name="quality" :size="20" /><b>{{ qVal }}</b></button>

    <div v-if="open" ref="popEl" class="hv-pop hv-pillpop" :style="pos" role="dialog" :aria-label="t(`flow.c${open === 'frame' ? 'Format' : open[0].toUpperCase() + open.slice(1)}`)">
      <template v-if="open === 'kind'">
        <button type="button" class="hv-o" role="radio" :aria-checked="!picked" @click="pick(() => h.set('what', ''))"><span>{{ t('flow.kindAuto') }}<span class="hv-d">{{ h.guessed ? h.whatName(h.guessed) : t('flow.kindAutoHint') }}</span></span></button>
        <button v-for="w in h.options" :key="w" type="button" class="hv-o" role="radio" :aria-checked="picked && h.what === w" @click="pick(() => h.force(w))">
          <span>{{ h.whatName(w) }}<span class="hv-d">{{ w === 'beat' ? t('homemodes.modeBeatHint') : h.whatSub(w) }}</span></span></button>
      </template>
      <template v-else-if="open === 'frame'">
        <button v-for="a in FRAMES" :key="a" type="button" class="hv-o" role="radio" :aria-checked="h.aspect === a" @click="pick(() => h.set('aspect', a))">
          <i class="hv-asp" :data-a="a" />{{ a }}<small>{{ t(a === '16:9' ? 'homemodes.frameWide' : a === '1:1' ? 'homemodes.frameSquare' : 'homemodes.frameTall') }}</small></button>
      </template>
      <template v-else-if="open === 'len' && h.isClip">
        <button v-for="k in clipLens" :key="k" type="button" class="hv-o" role="radio" :aria-checked="h.length === k" @click="pick(() => h.set('autoLength', k))">
          <span>{{ t(`homemodes.len${lenKey(k)}`) }}<span class="hv-d">{{ t(`homemodes.len${lenKey(k)}Hint`) }}</span></span><small v-if="k === 'whole' && h.song">{{ mmss(h.song.duration) }}</small></button>
      </template>
      <template v-else-if="open === 'len'">
        <div class="hv-gp">{{ t('homemodes.lenStory') }}</div>
        <button v-for="s in LENGTHS" :key="s" type="button" class="hv-o" role="radio" :aria-checked="h.f.seconds === s" @click="pick(() => h.set('seconds', s))">{{ fmtS(s) }}</button>
        <div class="hv-ft">{{ t('homemodes.lenStoryHint') }}</div>
      </template>
      <template v-else-if="open === 'look'">
        <button type="button" class="hv-o" role="radio" :aria-checked="h.choice.look === AUTO" @click="setLook(AUTO)"><i class="hv-sw hv-sw-auto" /><span>{{ t('homemodes.lookAuto') }}<span class="hv-d">{{ t('homemodes.lookAutoHint') }}</span></span></button>
        <template v-for="g in lookGroups" :key="g.id"><div class="hv-gp">{{ g.name }}</div>
          <button v-for="x in g.items" :key="x.id" type="button" class="hv-o" role="radio" :aria-checked="h.choice.look === x.id" @click="setLook(x.id)"><i class="hv-sw" :style="tileStyle(x)" />{{ x.name }}</button></template>
        <template v-if="L.mine.length"><div class="hv-gp">{{ t('looks.mine') }}</div>
          <button v-for="x in L.mine" :key="x.id" type="button" class="hv-o" role="radio" :aria-checked="h.choice.look === x.id" @click="setLook(x.id)"><i class="hv-sw" :style="tileStyle(lookOf(x.id))" />{{ x.name }}</button></template>
        <div class="hv-ft hv-lookmore"><LookPick :model-value="h.choice" :video="h.videoId" @update:model-value="h.setChoice" /><span>{{ t('homemodes.lookMore') }}</span></div>
      </template>
      <template v-else-if="open === 'model'">
        <button v-for="m in cards" :key="m.id" type="button" class="hv-o" role="radio" :aria-checked="m.id === h.videoId" :aria-disabled="m.missing.length > 0 || undefined" :class="{ miss: m.missing.length }"
          @click="m.missing.length ? undefined : pick(() => h.setModel(m.id))"><span>{{ m.name }}<span class="hv-d">{{ m.missing.length ? t('idea.pick.noWeights') : m.text }}</span></span><small v-if="perScene(m.id)">{{ t('home.perScene', { t: perScene(m.id) }) }}</small></button>
        <div class="hv-ft"><router-link v-if="cards.some((m) => m.missing.length)" class="link-btn" to="/settings/models">{{ t('idea.pick.download') }}</router-link><template v-else-if="h.est">{{ t('homemodes.modelHint') }}</template></div>
      </template>
      <template v-else-if="open === 'quality'">
        <button v-for="q in (['draft', 'final'] as const)" :key="q" type="button" class="hv-o" role="radio" :aria-checked="h.quality === q" @click="pick(() => h.set('autoQuality', q))">
          <span>{{ t(q === 'draft' ? 'homemodes.qDraft' : 'homemodes.qFinal') }}<span class="hv-d">{{ t(q === 'draft' ? 'homemodes.qDraftHint' : 'homemodes.qFinalHint') }}</span></span></button>
      </template>
    </div>
  </div>
</template>
