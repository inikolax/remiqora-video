<script setup lang="ts">
// All the scenes on one screen, wrapped, with the song's part over the first scene of each and the second it starts at. A
// continuation stands close to the scene it goes on from: that scene's frame, dimmed, with a link instead of a picture of its own.
import { nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { mmss } from '../../lib/format'
import { B, file, markOf, type Row } from '../../lib/storyboard'

const props = defineProps<{ rows: Row[]; parts: string[]; cur: number; tall: boolean; drawing: number | null }>()
const emit = defineEmits<{ pick: [i: number] }>()
const { t } = useI18n()
const box = ref<HTMLElement | null>(null)
watch(() => props.cur, async () => {
  await nextTick()
  const el = box.value?.children[props.cur] as HTMLElement | undefined
  // only inside the strip's own box: the page itself does not move
  if (el && box.value && box.value.scrollHeight > box.value.clientHeight + 4) box.value.scrollTo({ top: el.offsetTop - box.value.clientHeight / 2 + el.clientHeight / 2 })
}, { immediate: true })
const open = (r: Row) => !!B.offers[r.id] && !B.offers[r.id].done
const st = (r: Row) => markOf(r.id) || (open(r) ? 'offer' : 'none')
const icon: Record<string, string> = { keep: 'check', redraw: 'retake', words: 'pen', drop: 'close', offer: 'grid' }
</script>

<template>
  <div ref="box" class="sb-strip" :class="{ tall }" role="group" :aria-label="t('storyboard.strip')">
    <button v-for="(r, i) in rows" :key="r.id" type="button" class="sb-cell" :class="[`is-${st(r)}`, { cur: i === cur, cont: r.state === 'cont', run: i === drawing }]"
      :aria-current="i === cur" :aria-label="t('storyboard.stripItem', { n: i + 1, at: mmss(r.at), state: t(`storyboard.st.${st(r)}`) })" @click="emit('pick', i)">
      <span class="sb-part">{{ parts[i] }}</span>
      <span class="sb-pic">
        <img v-if="r.file" :src="file(r.file)" alt="" loading="lazy"><span v-else class="rv-noimg"><Icon :name="r.state === 'text' ? 'text' : 'image'" :size="18" /></span>
        <b>{{ i + 1 }}</b>
        <span v-if="r.state === 'cont'" class="sb-link"><Icon name="link" :size="14" /></span>
        <span v-if="r.stale || r.unlike" class="sb-warn"><Icon name="warn" :size="11" /></span>
        <span v-if="icon[st(r)]" class="rv-badge" aria-hidden="true"><Icon :name="icon[st(r)]" :size="12" /></span>
      </span>
      <span class="sb-at">{{ mmss(r.at) }}</span>
    </button>
  </div>
</template>
