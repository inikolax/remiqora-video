<script setup lang="ts">
// «Виды» in the Library: «Мои виды» - a ready look as the base, own words and maybe
// a style LoRA that comes into the video with the look; «Все» - the ready looks, each a base for a look of one's own.
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import LookDialog from './LookDialog.vue'
import { L, loadLooks, lookName, previewUrl, removeMine, tileStyle, type MyLook } from '../../lib/looks'
import { attachedRows, fmt, loadCatalog } from '../../lib/loraCatalog'
import { S, banner, keep } from '../../lib/store'

const { t } = useI18n()
const router = useRouter()
const tab = ref<'mine' | 'all'>('mine')
const dlg = ref<{ look: MyLook | null; base?: string } | null>(null)
const noPic = ref(new Set<string>())
onMounted(() => { loadLooks(); loadCatalog() })
const ready = computed(() => L.looks.filter((x) => x.id !== 'auto'))
const tile = (base: string) => {
  const b = L.looks.find((x) => x.id === base)
  return tileStyle(b)
}
function shoot(id: string) {
  S.form.lookId = id
  keep()
  router.push('/')
}
async function del(m: MyLook) {
  if (!confirm(t('lora.looks.delAsk', { x: m.name }))) return
  try { await removeMine(m.id); loadCatalog(true) } catch (err) { banner((err as Error).message) }
}
function saved() { dlg.value = null; loadCatalog(true) }
</script>

<template>
  <section class="lx-sec">
    <div class="lx-tools">
      <span class="lx-seg" role="radiogroup" :aria-label="t('lora.looks.mine')">
        <button type="button" role="radio" :aria-checked="tab === 'mine'" @click="tab = 'mine'">{{ t('lora.looks.mine') }} · {{ L.mine.length }}</button>
        <button type="button" role="radio" :aria-checked="tab === 'all'" @click="tab = 'all'">{{ t('lora.looks.all', { n: ready.length }) }}</button></span>
      <span class="lx-sp" />
      <button type="button" class="btn lx-sm acc" @click="dlg = { look: null }">+ {{ t('lora.looks.add') }}</button>
    </div>
    <template v-if="tab === 'mine'">
      <p v-if="!L.mine.length" class="lib-note">{{ t('lora.looks.mineEmpty') }}</p>
      <div class="lx-lgrid">
        <div v-for="m in L.mine" :key="m.id" class="lx-look">
          <img v-if="m.preview && !noPic.has(m.id)" class="lx-tile" :src="previewUrl(m.id)" alt="" loading="lazy" @error="noPic.add(m.id)">
          <i v-else class="lx-tile" :style="tile(m.base)" aria-hidden="true" />
          <div class="lx-body">
            <h3>{{ m.name }}</h3>
            <p class="lx-mut">{{ t('lora.looks.base', { x: lookName(m.base) }) }}<template v-if="m.own"> · {{ t('lora.looks.own', { x: m.own }) }}</template></p>
            <p v-for="r in attachedRows(m.loras)" :key="r.model + r.id" class="lx-to hi">{{ t('lora.looks.withLora', { x: r.name, s: fmt(r.strength) }) }} <small class="lx-mut">· {{ r.model_name }}</small></p>
            <p v-if="!m.loras?.length" class="lx-to lx-mut">{{ t('lora.looks.noLora') }}</p>
            <div class="lx-acts">
              <button type="button" class="btn lx-sm" @click="shoot(m.id)">{{ t('lora.looks.shoot') }}</button>
              <button type="button" class="btn lx-sm" @click="dlg = { look: m }">{{ m.loras?.length ? t('lora.looks.edit') : t('lora.looks.attach') }}</button>
              <button type="button" class="btn lx-sm danger" @click="del(m)">{{ t('lora.looks.del') }}</button>
            </div>
          </div>
        </div>
      </div>
    </template>
    <div v-else class="lx-lgrid">
      <div v-for="x in ready" :key="x.id" class="lx-look">
        <img v-if="x.preview && !noPic.has(x.id)" class="lx-tile" :src="previewUrl(x.id)" alt="" loading="lazy" @error="noPic.add(x.id)">
        <i v-else class="lx-tile" :style="tileStyle(x)" aria-hidden="true" />
        <div class="lx-body"><h3>{{ x.name }}</h3><p class="lx-mut">{{ x.hint }}<template v-if="x.needs_frame"> · {{ t('lora.looks.drawn') }}</template></p>
          <div class="lx-acts"><button type="button" class="btn lx-sm" @click="shoot(x.id)">{{ t('lora.looks.shoot') }}</button>
            <button type="button" class="btn lx-sm" @click="dlg = { look: null, base: x.id }">{{ t('lora.looks.fromThis') }}</button></div></div>
      </div>
    </div>
    <LookDialog v-if="dlg" :look="dlg.look" :base="dlg.base" @close="dlg = null" @saved="saved" />
  </section>
</template>
