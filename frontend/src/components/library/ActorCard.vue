<script setup lang="ts">
// The actor's card: beside the wall of portraits, or instead of it on a narrow
// screen (a way back on top). The portrait, the big name, the kind and the date, what the actor brings into a video (the
// face, the sheet, a voice, a character LoRA: a green dot or an empty one), the main button «Снять ролик» (the home with
// this actor already in «Кто»), the sheet, the look / outfit / voice in Russian with the model's English under a
// folded line, the videos the actor played in, and «Изменить» / «Пробы в других видах» / «Удалить». It replaces the old
// side panel and the actor's own page (views/ActorView.vue): everything that page did is here or in the form.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import Icon from '../Icon.vue'
import ZoomPic from './ZoomPic.vue'
import SendTo from '../SendTo.vue'
import { api } from '../../lib/api'
import { S, banner, keep } from '../../lib/store'
import { actorImg, dateOf, hasFace, hasSheet, hasVoice, openActorPic, projectRoute, KINDS, type Actor } from '../../lib/library'

const props = defineProps<{ actor: Actor }>()
const emit = defineEmits<{ close: []; reload: []; deleted: [] }>()
const { t } = useI18n()
const router = useRouter()

const a = computed(() => props.actor)
const bust = computed(() => 0)
const portrait = computed(() => actorImg(a.value, a.value.images?.photo ? 'photo' : 'face', bust.value) || actorImg(a.value, 'face'))
const turn = computed(() => actorImg(a.value, 'turn'))
const kindName = computed(() => t(`library.kindOne.${KINDS.includes(a.value.kind as any) ? a.value.kind : 'person'}`))
const since = computed(() => dateOf(a.value.created))
const used = computed(() => a.value.used || [])
// the actor plays in a video only with a picture (the home refuses one without)
const canPlay = computed(() => hasFace(a.value))
const brings = computed(() => [
  { k: 'face', on: hasFace(a.value), text: t('actorwall.bFace') },
  { k: 'sheet', on: hasSheet(a.value), text: t('actorwall.bSheet') },
  { k: 'voice', on: hasVoice(a.value), text: t('actorwall.bVoice') },
  { k: 'lora', on: !!a.value.loras?.length, text: a.value.loras?.length ? t('actorwall.bLora') : t('actorwall.bLoraNo') },
])
// Russian first; the English for the model under a folded line. An actor with only English shows it as it is.
const texts = computed(() => (['look', 'outfit', 'voice'] as const).map((k) => {
  const ru = ((a.value as any)[`${k}_ru`] as string | undefined || '').trim(), en = ((a.value as any)[`${k}_en`] as string | undefined || '').trim()
  return { k, title: t(`actorwall.${k}`), main: ru || en, en: ru && en ? en : '', ru: !!ru }
}))
const open = (k: Parameters<typeof openActorPic>[1]) => openActorPic(a.value, k)
const edit = (open_?: string) => router.push({ path: `/library/actors/${a.value.id}/edit`, query: open_ ? { open: open_ } : {} })

// «Снять ролик»: the home's «Кто» with this actor (the form keeps the cast as ids, the home loads the faces itself)
function shoot() {
  S.form.actors = [a.value.id]
  keep()
  router.push('/')
}
async function remove() {
  if (!confirm(t('library.delAsk', { name: a.value.name }))) return
  try {
    await api(`/api/actors/${a.value.id}`, { method: 'DELETE' })
    banner(t('library.deleted', { name: a.value.name }), 'info')
    emit('deleted')
  } catch (e) { banner((e as Error).message) }
}
</script>

<template>
  <aside class="ac" :aria-label="`${t('actorwall.card')}: ${a.name}`">
    <div class="ac-top">
      <button type="button" class="ac-back" @click="emit('close')"><Icon name="back" :size="14" />{{ t('actorwall.back') }}</button>
      <button type="button" class="ac-x" :aria-label="t('actorwall.close')" :title="t('actorwall.close')" @click="emit('close')"><Icon name="close" :size="16" /></button>
    </div>
    <div class="ac-hd">
      <div class="ac-pic">
        <ZoomPic v-if="portrait" :src="portrait" :alt="`${t('library.photo')}: ${a.name}`" @open="open(a.images?.photo ? 'photo' : 'face')" />
        <span v-else class="lib-noface" aria-hidden="true"><Icon name="user" :size="32" /></span>
      </div>
      <div class="ac-who">
        <h2>{{ a.name }}</h2>
        <p class="ac-sub">{{ kindName }}<template v-if="since">, {{ t('actorwall.since', { date: since }) }}</template></p>
        <div class="ac-brings" role="list" :aria-label="t('actorwall.brings')">
          <span v-for="b in brings" :key="b.k" role="listitem" :class="{ no: !b.on }">{{ b.text }}</span>
        </div>
        <button type="button" class="ac-go" :disabled="!canPlay" :title="canPlay ? '' : t('actorwall.needFace')" @click="shoot"><Icon name="camera" :size="18" />{{ t('actorwall.shoot', { name: a.name }) }}</button>
        <p v-if="!canPlay" class="lib-note" style="margin-top: 6px">{{ t('actorwall.needFace') }}</p>
        <SendTo v-if="portrait" class="ac-send" only="lab" :src="portrait" />
      </div>
    </div>

    <div class="ac-sheet">
      <ZoomPic v-if="turn" class="lib-turn" :src="turn" :alt="`${t('library.sheet')}: ${a.name}`" @open="open('turn')" />
      <div v-else class="ac-nosheet"><span>{{ t('library.noSheetView') }} {{ t('actorwall.sheetAuto') }}</span>
        <button type="button" class="btn lib-btn-sm" @click="edit('sheet')"><Icon name="brush" :size="14" />{{ t('library.drawSheetCta') }}</button></div>
      <button v-if="turn" type="button" class="ac-link" @click="edit('sheet')"><Icon name="reset" :size="13" />{{ t('library.redrawSheet') }}</button>
    </div>

    <dl class="ac-dl">
      <template v-for="x in texts" :key="x.k">
        <dt>{{ x.title }}</dt>
        <dd>
          <template v-if="x.main"><span :lang="x.ru ? undefined : 'en'">{{ x.main }}</span>
            <details v-if="x.en" class="ac-en"><summary>{{ t('actorwall.enForModel') }}</summary><p lang="en">{{ x.en }}</p></details></template>
          <span v-else class="lib-note">{{ t('library.notSet') }}</span>
        </dd>
      </template>
    </dl>

    <div class="ac-used">
      <div class="lb">{{ used.length ? t('library.usedN', used.length) : t('library.never') }}</div>
      <div v-if="used.length" class="ac-was"><router-link v-for="u in used" :key="u.project" :to="projectRoute(u.project)">{{ u.name }}</router-link></div>
    </div>

    <div class="ac-acts">
      <button type="button" class="btn" @click="edit()"><Icon name="pen" :size="15" />{{ t('library.edit') }}</button>
      <button type="button" class="btn" @click="edit('tries')">{{ t('actorwall.tries') }}<template v-if="a.tries?.length"> · {{ a.tries.length }}</template></button>
      <span class="ac-sp" />
      <button type="button" class="btn danger" @click="remove"><Icon name="trash" :size="15" />{{ t('library.del') }}</button>
    </div>
  </aside>
</template>
