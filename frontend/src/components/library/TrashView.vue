<script setup lang="ts">
// The studio's trash: «Вернуть», or away for good (into the Windows Recycle Bin), after a question.
import { onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { api } from '../../lib/api'
import { banner } from '../../lib/store'
import { SH, purge, restore } from '../../lib/shelf'
import { when } from '../../lib/format'

const { t } = useI18n()
const items = ref<Record<string, any>[] | null>(null)
const busy = ref(false)
async function load() {
  try { items.value = (await api('/api/shelf/trash')).projects } catch (e) { banner((e as Error).message) }
}
onMounted(load)
watch(() => SH.trashed.join(), load)

async function once(fn: () => Promise<unknown>) {
  busy.value = true
  try { await fn() } finally { busy.value = false; await load() }
}
const back = (id: string) => once(() => restore([id]))
function forGood(p: Record<string, any>) {
  if (confirm(t('organize.askPurge', { name: p.name }))) once(() => purge([p.id]))
}
function empty() {
  if (confirm(t('organize.askEmpty', (items.value || []).length))) once(() => purge(null))
}
</script>

<template>
  <section class="stack">
    <div class="ghead">
      <h3><Icon name="trash" />{{ t('organize.trash') }}</h3>
      <button type="button" class="btn lib-btn-sm danger" :disabled="busy || !items?.length" @click="empty">{{ t('organize.empty') }}</button>
    </div>
    <p class="lib-note">{{ t('organize.trashNote') }}</p>
    <p v-if="items && !items.length" class="lib-empty">{{ t('organize.trashEmpty') }}</p>
    <ul v-else class="vrows">
      <li v-for="p in items || []" :key="p.id" class="vrow plain">
        <span class="vrow-pic"><img v-if="p.poster || p.photo" :src="p.poster || p.photo" alt="" loading="lazy"><Icon v-else name="film" /></span>
        <span class="vrow-text">
          <router-link :to="p.type === 'graph' ? `/g/${p.id}` : `/p/${p.id}`">{{ p.name }}</router-link>
          <small>{{ t('organize.trashedAt', { when: when(p.trashed) }) }}</small></span>
        <span class="vrow-btns">
          <button type="button" class="btn lib-btn-sm" :disabled="busy" :aria-label="t('organize.restoreLabel', { name: p.name })" @click="back(p.id)"><Icon name="reset" />{{ t('organize.undo') }}</button>
          <button type="button" class="btn lib-btn-sm danger" :disabled="busy" :aria-label="t('organize.purgeLabel', { name: p.name })" @click="forGood(p)">{{ t('organize.forGood') }}</button>
        </span>
      </li>
    </ul>
  </section>
</template>
