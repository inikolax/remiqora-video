<script setup lang="ts">
// The video's head on its own screen: its name, and its line - Формат, Длина, Вид,
// Модель, Качество - the one place these are shown for the whole video. A chip opens a small list under it (one at
// a time; Esc or a click outside close it). What the server can change is changed here: the format, the model and
// the quality (PUT /api/projects/{pid} settings), the look and the delivery (the same PUT: the style is rebuilt). An
// edit that makes shots old asks first with what will be shot again and how long (lib/projectFlow.ts confirmCost).
// The length is the scenes' (a story's script, a clip's piece of the song): shown, not changed here. «Ветка» and
// what a branch changed against its source stay with the name.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import LookPick from '../LookPick.vue'
import GuideButton from '../help/GuideButton.vue'
import { S, banner } from '../../lib/store'
import { api, post } from '../../lib/api'
import { P, flushSave, projectCall, scheduleSave } from '../../lib/project'
import { AUTO, L, type LookChoice, loadLooks, lookName, lookOf, tileStyle } from '../../lib/looks'
import { lenText, confirmCost } from '../../lib/projectFlow'
import { mins } from '../../lib/format'
import type { Plan } from '../../lib/types'

const props = defineProps<{ p: Plan | null; busy?: boolean }>()
const { t, te, locale } = useI18n()
const router = useRouter()
const st = computed(() => P.proj!.settings)

// ---- the name
const setName = (e: Event) => { P.proj!.name = (e.target as HTMLInputElement).value; scheduleSave('name') }

// ---- the chips' lists
type Id = 'format' | 'look' | 'model' | 'quality'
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
  const host = popEl.value?.offsetParent as HTMLElement | null
  if (!host || !popEl.value) return
  const r = btn.getBoundingClientRect(), c = host.getBoundingClientRect()
  pos.value = { top: `${r.bottom - c.top + 6}px`, left: `${Math.max(4, Math.min(r.left - c.left, c.width - popEl.value.offsetWidth - 4))}px` }
}
const close = (back = false) => { const b = from; open.value = ''; if (back) b?.focus() }
const outside = (e: Event) => { if (open.value && !(e.target as HTMLElement).closest('.ph-chips, .ph-pop')) open.value = '' }
const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && open.value) { e.stopPropagation(); close(true) } }
onMounted(() => { document.addEventListener('pointerdown', outside); document.addEventListener('keydown', esc); loadLooks().catch(() => {}) })
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', esc) })
watch(locale, () => loadLooks().catch(() => {}))

// ---- Формат: the server takes any of its frames; the list offers the home's and the one the video has
const FRAMES = computed(() => [...new Set(['16:9', '9:16', '1:1', st.value.aspect || '16:9'])])
async function setAspect(a: string) {
  close(true)
  if (a === (st.value.aspect || '16:9')) return
  if (!(await confirmCost(t('flow.v.cost.aspect', { v: a }), { settings: { aspect: a } }))) return
  st.value.aspect = a
  scheduleSave('settings')
}

// ---- Длина: the scenes' (read only)
const lenSecs = computed(() => { const pl = props.p; return pl?.seconds || pl?.scenes?.reduce((a, x) => a + ((x.end ?? 0) - (x.start ?? 0)), 0) || st.value.seconds || 0 })
const length = computed(() => (lenSecs.value ? lenText(lenSecs.value) : '—'))

// ---- Вид (and «Подача»): GET /api/projects adds `looks`; a change is saved at once, the server rebuilds the style
const looksState = computed(() => ((P.proj as any)?.looks || null) as Record<string, any> | null)
const choice = computed<LookChoice>(() => ({ delivery: looksState.value?.delivery || 'auto', look: looksState.value?.look || 'auto', look_own: looksState.value?.look_own || '' }))
const lookVal = computed(() => (choice.value.look === AUTO && looksState.value?.look_pick?.look ? `✦ ${lookName(looksState.value.look_pick.look)}` : lookName(choice.value.look)))
const lookSw = computed(() => (choice.value.look !== AUTO ? tileStyle(lookOf(choice.value.look)) : looksState.value?.look_pick?.look ? tileStyle(lookOf(looksState.value.look_pick.look)) : null))
const videoId = computed(() => st.value.video_model || 'h3')
const fitsLook = (x: { models?: string[] | null }) => !x.models || x.models.includes(videoId.value)
const lookGroups = computed(() => L.groups.filter((g) => g.id !== 'mine').map((g) => ({ ...g, items: L.looks.filter((x) => x.group === g.id && x.id !== AUTO && fitsLook(x)).slice(0, 3) })).filter((g) => g.items.length))
const changing = ref(false)
async function changeLook(v: LookChoice) {
  close(true)
  const was = choice.value, diff: Record<string, string> = {}
  for (const k of ['delivery', 'look', 'look_own'] as const) if ((v[k] || '') !== (was[k] || '')) diff[k] = v[k] || ''
  if (!Object.keys(diff).length) return
  if (!(await confirmCost(t('flow.v.cost.look'), { settings: diff }))) return
  changing.value = true
  try {
    if (await projectCall('PUT', '', { settings: diff }) && ('look' in diff || 'look_own' in diff) && (props.p?.style_en || props.p?.cast?.length)) banner(t('looks.rebuilt'), 'info')
  } finally { changing.value = false }
}
const setLook = (id: string) => changeLook({ ...choice.value, look: id })

// ---- Модель: another one shoots every scene anew (its shots have keys of their own; the old ones stay in the cache)
const cards = computed(() => (S.cfg?.video_models || []).filter((m) => !m.imported))
const model = computed(() => (S.cfg?.video_models || []).find((m) => m.id === videoId.value))
// each model's time for this video on this card (its speed, timings.py, times the length; design review 2026-12-11)
// and what it is strong at; the size when the speed is unknown
const perScene = (id: string) => {
  const q = st.value.quality || 'draft', m = cards.value.find((c) => c.id === id), r = m?.speed?.[q]
  if (r && lenSecs.value) return `≈ ${mins(r * lenSecs.value)}`
  return m?.sizes?.[q] ? `${m.sizes[q].w}×${m.sizes[q].h}` : ''
}
const strong = (m: { id: string; text: string }) => (te(`idea.pick.strong.${m.id}`) ? t(`idea.pick.strong.${m.id}`) : m.text)
async function setModel(id: string) {
  close(true)
  const to = cards.value.find((m) => m.id === id)
  if (!to || id === videoId.value || to.missing.length) return
  if (!(await confirmCost(t('flow.v.cost.model', { v: to.name }), { settings: { video_model: id } }))) return
  st.value.video_model = id
  if (!to.track) st.value.track_sync = false
  scheduleSave('settings')
}

// ---- Качество: each has its own shots, nothing becomes old - switched at once
const quals = computed(() => S.cfg?.qualities || [])
const qName = (id: string) => (id === 'final' ? t('board.quality.final') : t('board.quality.draft'))
const sizeOf = (id: string) => { const s = model.value?.sizes[id]; return s ? `${s.w}×${s.h}` : '' }
function setQuality(id: string) {
  close(true)
  if (id === (st.value.quality || 'draft')) return
  st.value.quality = id
  scheduleSave('settings')
}

// ---- «Ветка»: a copy with its shots that remembers this one (app/projects.py branch); a branch says what differs
const branching = ref(false)
async function makeBranch() {
  branching.value = true
  try { await flushSave(); const r = await post(`/api/projects/${P.proj!.id}/branch`); router.push(`/p/${r.project}`) }
  catch (e) { banner((e as Error).message) } finally { branching.value = false }
}
type Diff = { id?: string; name?: string; gone?: boolean; changed?: number[]; added?: number[]; removed?: number; settings?: string[]; edit?: boolean }
const diff = ref<Diff | null>(null)
async function loadDiff() { try { diff.value = P.proj?.branch_of ? await api<Diff>(`/api/projects/${P.proj.id}/branch`) : null } catch { diff.value = null } }
watch(() => [P.proj?.id, P.proj?.updated], loadDiff, { immediate: true })
const diffSay = computed(() => {
  const d = diff.value
  if (!d) return ''
  const out = [
    ...(d.changed?.length ? [t('board.branchScenes', { list: d.changed.join(', ') }, d.changed.length)] : []),
    ...(d.added?.length ? [t('board.branchAdded', { list: d.added.join(', ') })] : []),
    ...(d.removed ? [t('board.branchRemoved', d.removed)] : []),
    ...(d.settings?.length ? [t('board.branchSettings')] : []),
    ...(d.edit ? [t('board.branchEdit')] : []),
  ]
  return out.join(', ') || t('board.branchSame')
})
</script>

<template>
  <section class="ph" :aria-label="t('flow.v.lineAria')">
    <div class="ph-top">
      <label class="ph-name" :title="t('board.nameTitle')"><input :value="P.proj!.name" :aria-label="t('board.name')" @change="setName"><Icon name="pen" :size="15" /></label>
      <div class="ph-chips">
        <button type="button" class="hv-pl" :aria-expanded="open === 'format'" aria-haspopup="dialog" :disabled="busy" @click="toggle('format', $event)"><i class="hv-asp" :data-a="st.aspect || '16:9'" /><small>{{ t('flow.cFormat') }}</small><b>{{ st.aspect || '16:9' }}</b><Icon name="down" :size="12" class="hv-car" /></button>
        <span class="hv-pl ph-ro" :title="p?.clip ? t('flow.v.lenClip') : t('flow.v.lenTitle')"><small>{{ t('flow.cLen') }}</small><b>{{ length }}</b></span>
        <button v-if="p && !p.manual" type="button" class="hv-pl" :aria-expanded="open === 'look'" aria-haspopup="dialog" :disabled="busy || changing" @click="toggle('look', $event)"><i v-if="lookSw && Object.keys(lookSw).length" class="hv-sw" :style="lookSw" /><i v-else class="hv-sw hv-sw-auto" /><small>{{ t('flow.cLook') }}</small><b>{{ lookVal }}</b><Icon name="down" :size="12" class="hv-car" /></button>
        <button type="button" class="hv-pl" :aria-expanded="open === 'model'" aria-haspopup="dialog" :disabled="busy" @click="toggle('model', $event)"><small>{{ t('flow.cModel') }}</small><b>{{ model?.short || model?.name || videoId }}</b><Icon name="down" :size="12" class="hv-car" /></button>
        <button type="button" class="hv-pl" :aria-expanded="open === 'quality'" aria-haspopup="dialog" :disabled="busy" @click="toggle('quality', $event)"><small>{{ t('flow.cQuality') }}</small><b>{{ qName(st.quality || 'draft') }}</b><Icon name="down" :size="12" class="hv-car" /></button>
      </div>
      <span class="ph-acts">
        <span v-if="P.saveState" class="bb-save" :class="P.saveState" role="status">
          <template v-if="P.saveState === 'error'"><Icon name="warn" :size="13" />{{ t('board.saveFailed') }} <button type="button" class="link-btn" @click="flushSave()">{{ t('board.saveRetry') }}</button></template>
          <template v-else-if="P.saveState === 'saving'">{{ t('board.saving') }}</template>
          <template v-else><Icon name="check" :size="13" />{{ t('board.saved') }}</template></span>
        <button v-if="p" type="button" class="btn" :disabled="branching || busy" :title="t('board.branchTitle')" @click="makeBranch"><Icon name="layers" />{{ branching ? t('board.branching') : t('board.branch') }}</button>
        <GuideButton guide="board" /></span>
    </div>
    <p v-if="diff?.id" class="muted small ph-branch"><Icon name="layers" :size="13" />
      <template v-if="diff.gone">{{ t('board.branchGone', { name: diff.name }) }}</template>
      <template v-else>{{ t('board.branchOf') }} <router-link :to="`/p/${diff.id}`">«{{ diff.name }}»</router-link>: {{ diffSay }}</template></p>

    <div v-if="open" ref="popEl" class="hv-pop ph-pop" :style="pos" role="dialog" :aria-label="t(`flow.c${open === 'format' ? 'Format' : open[0].toUpperCase() + open.slice(1)}`)">
      <template v-if="open === 'format'">
        <button v-for="a in FRAMES" :key="a" type="button" class="hv-o" role="radio" :aria-checked="(st.aspect || '16:9') === a" @click="setAspect(a)">
          <i class="hv-asp" :data-a="a" />{{ a }}<small>{{ t(a === '16:9' ? 'homemodes.frameWide' : a === '9:16' ? 'homemodes.frameTall' : 'flow.v.none') }}</small></button>
      </template>
      <template v-else-if="open === 'look'">
        <button type="button" class="hv-o" role="radio" :aria-checked="choice.look === AUTO" @click="setLook(AUTO)"><i class="hv-sw hv-sw-auto" /><span>{{ t('homemodes.lookAuto') }}<span class="hv-d">{{ t('homemodes.lookAutoHint') }}</span></span></button>
        <template v-for="g in lookGroups" :key="g.id"><div class="hv-gp">{{ g.name }}</div>
          <button v-for="x in g.items" :key="x.id" type="button" class="hv-o" role="radio" :aria-checked="choice.look === x.id" @click="setLook(x.id)"><i class="hv-sw" :style="tileStyle(x)" />{{ x.name }}</button></template>
        <template v-if="L.mine.length"><div class="hv-gp">{{ t('looks.mine') }}</div>
          <button v-for="x in L.mine" :key="x.id" type="button" class="hv-o" role="radio" :aria-checked="choice.look === x.id" @click="setLook(x.id)"><i class="hv-sw" :style="tileStyle(lookOf(x.id))" />{{ x.name }}</button></template>
        <div class="hv-ft hv-lookmore"><LookPick :model-value="choice" :pick="looksState?.look_pick" :video="videoId" @update:model-value="changeLook" /><span>{{ t('homemodes.lookMore') }}</span></div>
      </template>
      <template v-else-if="open === 'model'">
        <button v-for="m in cards" :key="m.id" type="button" class="hv-o" role="radio" :aria-checked="m.id === videoId" :aria-disabled="m.missing.length > 0 || undefined" :class="{ miss: m.missing.length }"
          @click="setModel(m.id)"><span>{{ m.name }}<span class="hv-d">{{ m.missing.length ? t('idea.pick.noWeights') : strong(m) }}</span></span><small v-if="perScene(m.id)" :title="S.cfg?.gpu ? t('idea.pick.onGpu', { gpu: S.cfg.gpu }) : undefined">{{ perScene(m.id) }}</small></button>
        <div v-if="cards.some((m) => m.missing.length)" class="hv-ft"><router-link class="link-btn" to="/settings/models">{{ t('idea.pick.download') }}</router-link></div>
      </template>
      <template v-else-if="open === 'quality'">
        <button v-for="q in quals" :key="q.id" type="button" class="hv-o" role="radio" :aria-checked="(st.quality || 'draft') === q.id" @click="setQuality(q.id)">
          <span>{{ qName(q.id) }}<span class="hv-d">{{ t(q.id === 'draft' ? 'homemodes.qDraftHint' : 'homemodes.qFinalHint') }}</span></span><small>{{ sizeOf(q.id) }}{{ P.est?.[q.id] ? ` · ~${mins(P.est[q.id].seconds)}` : '' }}</small></button>
      </template>
    </div>
  </section>
</template>
