<script setup lang="ts">
// «Студия заметила»: advice counted over the plan (app/storyboard.py remarks), each with its scenes as links to them.
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { FRAMINGS } from '../../lib/consts'
import type { Remark } from '../../lib/storyboard'

defineProps<{ remarks: Remark[]; cur: number }>()
const emit = defineEmits<{ go: [i: number]; redraw: [scenes: number[]] }>()
const { t } = useI18n()
function say(r: Remark): string {
  const name = r.kind === 'framing' ? (FRAMINGS[r.framing || ''] || r.framing || '').toLowerCase() : r.place ? `: ${r.place}` : ''
  return t(`storyboard.remark.${r.kind}`, { n: r.scenes.length, all: r.all || 0, x: t('storyboard.inScenes', { n: r.scenes.length }, r.scenes.length), name })
}
</script>

<template>
  <section class="sb-remarks" aria-labelledby="sb-remarks-h">
    <h3 id="sb-remarks-h">{{ t('storyboard.remarks') }} <small>{{ t('storyboard.remarksSub') }}</small></h3>
    <ul>
      <li v-for="(r, k) in remarks" :key="k">
        <Icon :name="r.kind === 'unlike' || r.kind === 'stale' ? 'warn' : 'bulb'" :size="14" :class="{ warn: r.kind === 'unlike' || r.kind === 'stale' }" />
        <div><p>{{ say(r) }}</p>
          <p class="sb-jumps"><button v-for="i in r.scenes" :key="i" type="button" :class="{ on: i === cur }" :aria-label="t('storyboard.jump', { n: i + 1 })" @click="emit('go', i)">{{ i + 1 }}</button>
            <button v-if="r.kind === 'unlike' || r.kind === 'stale'" type="button" class="link-btn" @click="emit('redraw', r.scenes)">{{ t('storyboard.markAll') }}</button></p></div>
      </li>
    </ul>
  </section>
</template>
