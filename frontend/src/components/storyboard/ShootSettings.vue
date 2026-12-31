<script setup lang="ts">
// What the shooting goes with, each choice with its time: the quality, the model, the retakes of a faulty scene; and how many
// pictures «Другой кадр» draws. Saved at once.
import { useI18n } from 'vue-i18n'
import { B, putShooting } from '../../lib/storyboard'
import { mins } from '../../lib/format'

defineProps<{ count: number; locked: boolean }>()
const emit = defineEmits<{ count: [n: number] }>()
const { t, tm, rt } = useI18n()
const budgets = () => (tm('storyboard.budgetN') as unknown[]).map((x) => rt(x as string))
</script>

<template>
  <section v-if="B.cost" class="sb-set" :aria-label="t('storyboard.settings')">
    <div class="sb-f"><span id="sb-q">{{ t('storyboard.quality') }}</span>
      <div class="sb-seg" role="group" aria-labelledby="sb-q">
        <button v-for="(s, q) in B.cost.qualities" :key="q" type="button" :class="{ on: q === B.cost.quality }" :aria-pressed="q === B.cost.quality" :disabled="locked" @click="putShooting({ quality: String(q) })">{{ t(`storyboard.q.${q}`) }} <small v-if="s !== null">{{ mins(s) }}</small></button>
      </div></div>
    <label class="sb-f"><span>{{ t('storyboard.model') }}</span>
      <select class="field-in" :value="B.cost.model" :disabled="locked || B.cost.models.length < 2" @change="putShooting({ video_model: ($event.target as HTMLSelectElement).value })">
        <option v-for="m in B.cost.models" :key="m.id" :value="m.id">{{ m.name }}{{ m.seconds === null ? '' : ` · ${mins(m.seconds)}` }}</option>
      </select></label>
    <div class="sb-f"><span id="sb-b">{{ t('storyboard.budget') }}</span>
      <div class="sb-seg" role="group" aria-labelledby="sb-b" aria-describedby="sb-bh">
        <button v-for="(w, n) in budgets()" :key="n" type="button" :class="{ on: n === B.budget }" :aria-pressed="n === B.budget" :disabled="locked" @click="putShooting({ budget: n })">{{ w }}</button>
      </div></div>
    <div class="sb-f"><span id="sb-c">{{ t('storyboard.count') }}</span>
      <div class="sb-seg" role="group" aria-labelledby="sb-c">
        <button v-for="n in 3" :key="n" type="button" :class="{ on: n === count }" :aria-pressed="n === count" @click="emit('count', n)">{{ n }}</button>
      </div></div>
    <p id="sb-bh" class="rv-small muted">{{ t('storyboard.budgetHint', { time: mins(B.cost.per_scene) }) }}</p>
  </section>
</template>
