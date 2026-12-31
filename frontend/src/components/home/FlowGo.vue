<script setup lang="ts">
// The two ways to start, on the right of the composer's foot: «Собрать на холсте» - the
// same settings as the canvas's nodes (useHome openCanvas) - and «Сделать ролик» - the autopilot with every setting of
// the home (lib/useHome.ts make()). With nothing given yet «Сделать ролик» looks disabled and only brings the cursor to
// the field; the composer says why under its panel (HomeComposer.vue). «Спрашивать меня» is in the plan's detailed view
// (FlowSteps.vue), the time in the plan's line (PlanLine.vue).
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { live } from '../../lib/store'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()
const going = computed(() => !!h.job && live(h.job))
function go() {
  if (!h.what) { h.ideaEl?.focus(); return }
  h.make()
}
</script>

<template>
  <div class="h3-starts">
    <button type="button" class="h3-start two" :disabled="h.canvasBusy || !!h.loading" :title="t('homemodes.canvasTitle')" @click="h.openCanvas">
      <Icon name="canvas" :size="20" />{{ h.canvasBusy ? t('homemodes.canvasBusy') : t('homemodes.canvas') }}</button>
    <button type="button" class="h3-start one" :class="{ dim: !h.what }" :aria-disabled="!h.what || undefined" :aria-describedby="!h.what ? 'h3-why' : undefined"
      :disabled="h.busy || !!h.loading || going" :title="h.what ? t('homemodes.makeSub') : undefined" @click="go"><Icon name="play" :size="18" />{{ t('home.make') }}</button>
  </div>
</template>
