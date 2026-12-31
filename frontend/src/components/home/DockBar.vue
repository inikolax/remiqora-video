<script setup lang="ts">
// «Профи»: when the composer has scrolled out of sight it docks at the bottom as one line: the words so far (a click
// goes back to the field), and «Сделать ролик» - the same button, the same request.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import { live } from '../../lib/store'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()
const away = ref(false)
let io: IntersectionObserver | null = null
onMounted(() => {
  const el = document.querySelector('.hv-comp')
  if (!el || !('IntersectionObserver' in window)) return
  // the sticky header (61 px) covers the top of the page: a composer hidden under it is out of sight too
  const top = document.querySelector<HTMLElement>('.top')?.offsetHeight ?? 61
  io = new IntersectionObserver(([e]) => { away.value = !e.isIntersecting && e.boundingClientRect.bottom < top + 1 }, { threshold: 0, rootMargin: `-${top}px 0px 0px 0px` })
  io.observe(el)
})
onBeforeUnmount(() => io?.disconnect())
const show = computed(() => h.mode === 'pro' && away.value)
const text = computed(() => (h.f.idea || '').trim().replace(/\s+/g, ' ') || (h.song ? h.song.name : '') || h.cast.map((a) => a.name).join(', '))
function back() {
  document.querySelector('.hv-comp')?.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  h.ideaEl?.focus({ preventScroll: true })
}
</script>

<template>
  <div class="hv-dock" :class="{ off: !show }" :inert="!show || undefined">
    <button type="button" class="hv-dt" :class="{ has: text }" :title="t('homemodes.dockTitle')" @click="back">{{ text || t('homemodes.dockPh') }}</button>
    <button type="button" class="primary hv-dmake" :disabled="h.busy || !!h.loading || (!!h.job && live(h.job))" @click="h.make"><Icon name="play" :size="16" />{{ t('home.make') }}</button>
  </div>
</template>
