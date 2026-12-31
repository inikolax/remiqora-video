<script setup lang="ts">
// «Текст для поста»: three fields that save themselves, «Копировать», and «Предложить» - the local writer, only from the
// button (a queue job); what is already typed is never overwritten, the writer's words are offered beside it.
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import HelpQ from '../HelpQ.vue'
import StaleNote from './StaleNote.vue'
import { banner } from '../../lib/store'
import { type ReleaseView, type Words, allText, copyText } from '../../lib/release'

const props = defineProps<{ view: ReleaseView; save: (w: Words) => Promise<ReleaseView> }>()
const emit = defineEmits<{ suggest: []; dismiss: [] }>()
const { t } = useI18n()

const FIELDS = [['title', 'title', 'titlePh', 150, 1], ['description', 'desc', 'descPh', 2000, 4], ['hashtags', 'tags', 'tagsPh', 500, 2]] as const
const form = reactive<Words>({ title: '', description: '', hashtags: '' })
const dirty = ref(false)
const removed = ref(false)
let timer = 0
// the server's words come in unless the user is in the middle of typing theirs
watch(() => [props.view.copy.title, props.view.copy.description, props.view.copy.hashtags], () => {
  if (!dirty.value) Object.assign(form, { title: props.view.copy.title, description: props.view.copy.description, hashtags: props.view.copy.hashtags })
}, { immediate: true })

async function send() {
  clearTimeout(timer)
  const body = { ...form }
  try {
    const r = await props.save(body)
    removed.value = !!r.removed
    if (FIELDS.every(([k]) => form[k] === body[k])) {
      dirty.value = false
      Object.assign(form, { title: r.copy.title, description: r.copy.description, hashtags: r.copy.hashtags })
    }
  } catch (e) { banner(t('release.words.saveFailed', { msg: (e as Error).message })) }
}
function typed() {
  dirty.value = true
  clearTimeout(timer)
  timer = window.setTimeout(send, 800)
}
onBeforeUnmount(() => { if (dirty.value) send() })

const done = ref('')
let doneTimer = 0
async function copy(key: string, text: string) {
  if (!text.trim()) return
  if (!(await copyText(text))) { banner(t('release.words.copyFail')); return }
  done.value = key
  clearTimeout(doneTimer)
  doneTimer = window.setTimeout(() => (done.value = ''), 1800)
}
onBeforeUnmount(() => clearTimeout(doneTimer))

const writing = computed(() => props.view.busy.suggest)
const offer = computed(() => props.view.copy.suggestion)
function take() {
  if (!offer.value) return
  Object.assign(form, offer.value)
  dirty.value = true
  send().then(() => emit('dismiss'))
}
</script>

<template>
  <section id="rel-words" class="rel-card" aria-labelledby="rel-words-h" tabindex="-1">
    <div class="wd-head">
      <h2 id="rel-words-h">{{ t('release.words.h') }} <HelpQ id="video" :title="t('release.q.words.t')" :text="t('release.q.words.d')" /></h2>
      <button type="button" class="btn" :disabled="!!writing" @click="emit('suggest')"><Icon name="spark" />{{ writing ? t(writing.queued ? 'release.words.queued' : 'release.words.writing') : t('release.words.suggest') }}<small v-if="!writing">{{ t('release.words.suggestCost', { s: view.cost.suggest }) }}</small></button>
    </div>
    <div v-if="writing" class="rel-run" role="progressbar" :aria-label="t('release.words.writing')" />
    <p v-if="view.errors.suggest && !writing" class="error" role="alert">{{ t('release.words.failed', { msg: view.errors.suggest }) }}</p>
    <StaleNote v-if="view.copy.stale" :stale="view.copy.stale"><button type="button" class="btn" @click="send">{{ t('release.words.keep') }}</button></StaleNote>
    <p v-if="view.copy.from_node" class="muted rel-small">{{ t('release.words.fromNode') }}</p>

    <div v-if="offer" class="wd-offer">
      <span class="lbl">{{ t('release.words.offer') }}</span>
      <p v-if="offer.title"><b>{{ offer.title }}</b></p>
      <p v-if="offer.description">{{ offer.description }}</p>
      <p v-if="offer.hashtags" class="muted">{{ offer.hashtags }}</p>
      <div class="wd-acts"><button type="button" class="btn" @click="take">{{ t('release.words.take') }}</button><button type="button" class="ghost" @click="emit('dismiss')">{{ t('release.words.drop') }}</button></div>
    </div>

    <div v-for="[k, label, ph, max, rows] in FIELDS" :key="k" class="wd-field">
      <div class="wd-label">
        <label class="lbl" :for="`rel-${k}`">{{ t(`release.words.${label}`) }} <small>{{ form[k].length }}/{{ max }}</small></label>
        <button type="button" class="ghost" :disabled="!form[k].trim()" :aria-label="t('release.words.copyOf', { f: t(`release.words.${label}`) })" @click="copy(k, form[k])"><Icon :name="done === k ? 'check' : 'copy'" />{{ done === k ? t('release.words.copied') : t('release.words.copy') }}</button>
      </div>
      <input v-if="rows === 1" :id="`rel-${k}`" v-model="form[k]" class="field-in" type="text" :maxlength="max" :placeholder="t(`release.words.${ph}`)" @input="typed">
      <textarea v-else :id="`rel-${k}`" v-model="form[k]" class="field-in" :rows="rows" :maxlength="max" :placeholder="t(`release.words.${ph}`)" @input="typed" />
    </div>
    <p v-if="removed" class="muted rel-small" role="status">{{ t('release.words.removed') }}</p>
    <button type="button" class="btn wd-all" :disabled="!allText(form)" @click="copy('all', allText(form))"><Icon :name="done === 'all' ? 'check' : 'copy'" />{{ done === 'all' ? t('release.words.copied') : t('release.words.copyAll') }}</button>
    <span class="sr" aria-live="polite">{{ done ? t('release.words.copied') : '' }}</span>
  </section>
</template>

<style scoped>
.wd-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.wd-head small { color: var(--muted); font-size: 12.5px; font-variant-numeric: tabular-nums; }
.wd-field { display: flex; flex-direction: column; gap: 4px; }
.wd-label { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.wd-label small { font-variant-numeric: tabular-nums; }
.wd-offer { border: 1px solid var(--accent-deep); border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 6px; font-size: 14px; }
.wd-offer p { margin: 0; overflow-wrap: anywhere; }
.wd-acts { display: flex; gap: 8px; }
.wd-all { align-self: flex-start; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
</style>
