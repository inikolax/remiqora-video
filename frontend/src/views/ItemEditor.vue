<script setup lang="ts">
// The item's form (new, or one's own: #/library/items/new, #/library/items/<id>/edit), one screen like the actor's: the
// photo on the left (a drop zone, or the photo; «Нарисовать по описанию» by Krea 2), on the right the name, the kind
// (buttons), the description in Russian with the English for the model under a folded line (translated only from its own
// button). The item is created on the server the first time something needs an id (a photo, a drawing).
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import ZoomPic from '../components/library/ZoomPic.vue'
import { api, post } from '../lib/api'
import { banner } from '../lib/store'
import type { Job } from '../lib/types'
import { baseName, isImage, isMissing, waitJob } from '../lib/library'
import { createItem, getItem, itemPhoto, loadItems, openItemPhoto, uploadItemPhoto, type Item, type ItemKind } from '../lib/items'
import { currentLocale } from '../i18n'

const props = defineProps<{ iid: string }>()
const { t } = useI18n()
const router = useRouter()

type Fields = { name: string; kind: string; desc_ru: string; desc_en: string }
const blank = (): Fields => ({ name: '', kind: 'top', desc_ru: '', desc_en: '' })
const id = ref('')
const item = ref<Item | null>(null)
const form = reactive<Fields>(blank())
const kinds = ref<ItemKind[]>([])
const loaded = ref(false)
const dirty = ref(false)
const saved = ref('')
function markClean() { saved.value = JSON.stringify(form); dirty.value = false }
const bust = ref(0)
const existing = ref(false)
const createdHere = ref(false)   // this form made the item on the server (a photo, a drawing) ...
const savedOnce = ref(false)     // ... and «Сохранить» was not pressed yet: leaving takes the half-made item away
let leaving = false
let alive = true
onBeforeUnmount(() => { alive = false })
const openEn = ref(false)

const kindName = (k: ItemKind) => (currentLocale() === 'en' ? k.en : k.ru)
const groups = computed(() => (['clothes', 'props'] as const).map((g) => ({ g, list: kinds.value.filter((k) => k.group === g) })).filter((x) => x.list.length))

function fill(a: Item) {
  id.value = a.id; item.value = a
  Object.assign(form, { name: a.name || '', kind: a.kind || 'prop', desc_ru: a.desc_ru || '', desc_en: a.desc_en || '' })
  openEn.value = !form.desc_ru.trim() && !!form.desc_en.trim()
}
async function load() {
  loaded.value = false
  if (props.iid && props.iid !== 'new' && props.iid !== id.value) {
    try {
      const a = await getItem(props.iid)
      if (!a) { banner(t('items.gone')); router.replace('/library/items'); return }
      fill(a); existing.value = true
    } catch (e) { banner(t('library.loadFailed', { msg: (e as Error).message })); router.replace('/library/items'); return }
  }
  loaded.value = true
  markClean()
  await nextTick()
}
onMounted(() => { load(); loadItems().then((r) => { kinds.value = r.kinds }).catch(() => {}) })
function resetNew() {
  id.value = ''; item.value = null
  Object.assign(form, blank())
  openEn.value = false; work.value = null; workErr.value = ''; nameErr.value = ''; trErr.value = ''
  drawOpen.value = false; existing.value = false; createdHere.value = false; savedOnce.value = false
  bust.value++; loaded.value = true; markClean()
}
watch(() => props.iid, (n) => {
  if (n === id.value) return
  if (n === 'new') resetNew()
  else { resetNew(); load() }
})
const needsAsk = () => !leaving && (dirty.value || (createdHere.value && !savedOnce.value))
async function discardGhost() {
  if (!(createdHere.value && !savedOnce.value && id.value)) return
  const gone = id.value
  createdHere.value = false
  try { await api(`/api/items/${gone}`, { method: 'DELETE' }) } catch { /* a drawing job still runs: the item stays, nameless */ }
}
onBeforeRouteUpdate((to) => (to.params.iid === id.value || !needsAsk() ? true : confirm(t('items.leaveAsk'))))
watch(form, () => { dirty.value = loaded.value && JSON.stringify(form) !== saved.value }, { deep: true })
onBeforeRouteLeave(() => {
  if (!needsAsk()) return true
  if (!confirm(t('items.leaveAsk'))) return false
  discardGhost()
  return true
})
function cancel() {
  if (needsAsk() && !confirm(t('items.leaveAsk'))) return
  discardGhost()
  leaving = true
  router.push(existing.value && id.value ? `/library/items/${id.value}` : '/library/items')
}

const refresh = async () => { if (id.value) { const a = await getItem(id.value); if (a) { item.value = a; bust.value++ } } }
const photo = computed(() => (item.value ? itemPhoto(item.value, bust.value) : ''))
const noPhoto = computed(() => !item.value?.images?.photo)

// ---- the id, saving ----
const moveTo = (path: string) => { leaving = true; return router.replace({ path }).finally(() => { leaving = false }) }
let creating: Promise<string> | null = null
function ensureId(): Promise<string> {
  if (id.value) return Promise.resolve(id.value)
  creating ||= createItem(form.name.trim() || t('items.untitled'), { ...form, name: form.name.trim() || t('items.untitled') })
    .then((a) => { id.value = a.id; item.value = a; createdHere.value = true; moveTo(`/library/items/${a.id}/edit`); return a.id })
    .finally(() => { creating = null })
  return creating
}
const body = () => ({ ...form, name: form.name.trim() || item.value?.name || t('items.untitled') })
const saving = ref(false)
const nameErr = ref('')
async function persist(): Promise<void> {
  const aid = await ensureId()
  const a = await api<Item>(`/api/items/${aid}`, { method: 'PUT', body: body() })
  item.value = { ...item.value, ...a } as Item
  markClean()
}
const canSave = computed(() => !!form.name.trim() && (!noPhoto.value || existing.value))
const need = computed(() => (!form.name.trim() && noPhoto.value ? t('items.needBoth') : noPhoto.value ? t('items.needPhotoSave') : t('items.needNameSave')))
const nameEl = ref<HTMLInputElement | null>(null)
async function save() {
  if (!form.name.trim()) { nameErr.value = t('items.needName'); nameEl.value?.focus(); return }
  if (!canSave.value) return
  nameErr.value = ''
  saving.value = true
  try {
    await persist(); await refresh()
    savedOnce.value = true; createdHere.value = false; leaving = true
    banner(t('items.saved', { name: form.name }), 'info')
    router.push(`/library/items/${id.value}`)
  } catch (e) { leaving = false; banner((e as Error).message) } finally { saving.value = false }
}

// ---- the photo: a file, or drawn from the description ----
const fileEl = ref<HTMLInputElement | null>(null)
const over = ref(false)
const upBusy = ref(false)
async function takeFile(f: File | undefined) {
  if (!f) return
  if (!isImage(f)) { banner(t('items.photoSub')); return }
  upBusy.value = true
  try {
    if (!id.value && !form.name.trim()) form.name = baseName(f)
    const aid = await ensureId()
    const r = await uploadItemPhoto(aid, f)
    item.value = { ...item.value, ...r } as Item
    bust.value++; drawOpen.value = false
  } catch (e) { banner((e as Error).message) } finally { upBusy.value = false }
}
function pickFile(ev: Event) {
  const el = ev.target as HTMLInputElement
  const f = el.files?.[0]; el.value = ''
  takeFile(f)
}
function dropFile(ev: DragEvent) { over.value = false; takeFile([...(ev.dataTransfer?.files || [])].find(isImage)) }

// ---- the description: the translation only from its button ----
const tr = ref(false)
const trErr = ref('')
async function translate(): Promise<void> {
  if (!form.desc_ru.trim()) return
  tr.value = true; trErr.value = ''
  try {
    const r = await post<{ text: string }>('/api/actors/translate', { text: form.desc_ru, to: 'en', field: 'outfit', kind: 'person' })
    form.desc_en = r.text; openEn.value = true
  } catch (e) { trErr.value = isMissing(e) ? t('library.unavailable') : `${t('items.translateFail')}: ${(e as Error).message}` } finally { tr.value = false }
}

// ---- the drawing (a job, ~20 s) ----
const drawOpen = ref(false)
interface Work { what: string; secs: number; queued: boolean; est: number }
const work = ref<Work | null>(null)
const workErr = ref('')
const pct = (w: Work) => (w.queued ? 3 : Math.min(95, (100 * w.secs) / Math.max(1, w.est)))
async function drawPhoto() {
  if (work.value) return
  workErr.value = ''
  if (!form.desc_ru.trim() && !form.desc_en.trim()) { workErr.value = t('items.needDesc'); return }
  if (!form.desc_en.trim()) { workErr.value = t('items.needEn'); openEn.value = true; return }   // no automatic translation: it has its button
  try {
    await persist()   // the description is on the server before it draws
    const first = await post<Job>(`/api/items/${id.value}/draw-photo`, {})
    const j = await waitJob(first, (x) => { work.value = { what: t('items.drawing'), secs: Math.round(x.elapsed || 0), queued: x.status === 'queued', est: x.estimate || 20 } }, () => alive)
    work.value = null
    if (!j) return
    if (j.status !== 'done') { workErr.value = j.error || t('items.failed'); return }
    await refresh(); drawOpen.value = false
  } catch (e) { work.value = null; workErr.value = (e as Error).message }
}
</script>

<template>
  <div>
    <div class="ae-crumb"><router-link to="/library/items">{{ t('items.crumb') }}</router-link><span aria-hidden="true">›</span>
      <router-link v-if="existing && id" :to="`/library/items/${id}`">{{ form.name.trim() || t('items.formNew') }}</router-link><b v-else>{{ t('items.formNew') }}</b></div>
    <div v-if="loaded" class="af">
      <div class="af-grid">
        <!-- the photo -->
        <div class="af-portrait">
          <template v-if="!noPhoto">
            <div class="af-shot" :class="{ over }" @dragover.prevent="over = true" @dragleave="over = false" @drop.prevent="dropFile">
              <ZoomPic :src="photo" :alt="t('items.photoAlt')" @open="item && openItemPhoto(item, bust)" />
            </div>
            <p v-if="upBusy" class="lib-note">{{ t('items.uploading') }}</p>
            <p class="af-src"><button type="button" class="af-link" :disabled="upBusy" @click="fileEl?.click()">{{ t('items.replacePhoto') }}</button>
              · <button type="button" class="af-link" @click="drawOpen = !drawOpen">{{ t('items.drawAnother') }}</button></p>
          </template>
          <template v-else-if="!drawOpen">
            <div class="af-drop" :class="{ over }" @dragover.prevent="over = true" @dragleave="over = false" @drop.prevent="dropFile">
              <div><b>{{ upBusy ? t('items.uploading') : t('items.photoTitle') }}</b>
                <template v-if="!upBusy">{{ t('items.dropPhoto') }} <button type="button" class="af-link" @click="fileEl?.click()">{{ t('items.chooseFile') }}</button><br>
                  <span class="lib-note">{{ t('items.photoSub') }}</span></template></div>
            </div>
            <p class="af-src">{{ t('items.noPhoto') }} <button type="button" class="af-link" @click="drawOpen = true">{{ t('items.drawFromWords') }}</button></p>
          </template>
          <div v-if="drawOpen" class="af-gen">
            <h3>{{ t('items.drawTitle') }}</h3>
            <p>{{ t('items.drawSub') }}</p>
            <button type="button" class="af-draw" :disabled="!!work" @click="drawPhoto"><Icon name="brush" :size="15" />{{ t('items.drawPhoto') }}</button>
            <template v-if="work">
              <div class="ae-prog" role="progressbar" :aria-valuenow="Math.round(pct(work))" aria-valuemin="0" aria-valuemax="100"><i :style="{ width: pct(work) + '%' }" /></div>
              <p class="lib-note" role="status">{{ work.queued ? t('items.queue') : t('items.working', { what: work.what, s: work.secs }) }}</p>
            </template>
            <p v-if="workErr" class="lib-err">{{ workErr }}</p>
            <p v-if="noPhoto" class="af-src"><button type="button" class="af-link" @click="drawOpen = false">{{ t('items.chooseFile') }}</button></p>
          </div>
          <input ref="fileEl" type="file" accept="image/png,image/jpeg,image/webp" hidden @change="pickFile">
        </div>
        <!-- the words -->
        <div class="af-fields">
          <div class="af-name">
            <input ref="nameEl" v-model="form.name" class="af-nameline" :placeholder="t('items.namePh')" maxlength="200" :aria-label="t('items.nameLabel')" :aria-invalid="!!nameErr">
            <p v-if="nameErr" class="lib-err">{{ nameErr }}</p>
          </div>
          <div class="af-fld"><div class="af-lab" id="if-kind">{{ t('items.kind') }}</div>
            <div v-for="x in groups" :key="x.g" class="lib-seg" role="group" aria-labelledby="if-kind" style="margin-bottom: 6px">
              <button v-for="k in x.list" :key="k.id" type="button" :aria-pressed="form.kind === k.id" @click="form.kind = k.id">{{ kindName(k) }}</button>
            </div></div>
          <div class="af-fld">
            <div class="af-lab"><label for="if-desc">{{ t('items.descLabel') }}</label><small>{{ t('items.descNote') }}</small></div>
            <textarea id="if-desc" v-model="form.desc_ru" class="field-in" rows="3" maxlength="2000" :placeholder="t('items.descPh')" />
            <details class="af-en" :open="openEn" @toggle="openEn = ($event.target as HTMLDetailsElement).open">
              <summary>{{ t('items.enForModel') }}</summary>
              <textarea v-model="form.desc_en" class="field-in en" rows="2" lang="en" maxlength="2000" :aria-label="t('items.descEn')" />
              <div class="lib-chips">
                <button type="button" class="af-ask" :disabled="tr || !form.desc_ru.trim()" @click="translate">{{ tr ? t('items.translating') : t('items.translate') }}</button>
              </div>
            </details>
            <p v-if="trErr" class="lib-err">{{ trErr }}</p>
          </div>
          <div class="lib-note">
            <p style="margin: 0">{{ t('items.help.intro') }}</p>
            <ul style="margin: 4px 0 0; padding-left: 18px"><li>{{ t('items.help.l1') }}</li><li>{{ t('items.help.l2') }}</li><li>{{ t('items.help.l3') }}</li></ul>
          </div>
        </div>
      </div>
      <div class="af-save">
        <p class="af-need" role="status"><template v-if="!canSave">{{ need }}</template><template v-else><b>{{ t('items.ready') }}</b></template></p>
        <button type="button" class="btn" @click="cancel">{{ t('items.cancel') }}</button>
        <button type="button" class="af-sv" :disabled="!canSave || saving || !!work" @click="save">{{ saving ? t('items.saving') : t('items.save') }}</button>
      </div>
    </div>
    <p v-else class="lib-note" style="padding: 24px">{{ t('common.loading') }}</p>
  </div>
</template>
