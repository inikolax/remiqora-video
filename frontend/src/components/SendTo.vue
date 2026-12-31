<script setup lang="ts">
// «В идею» / «В лабораторию»: this picture (or the frame the player stands on) becomes the input of another tool
// (lib/sendTo.ts). Two quiet buttons; `only` keeps one of them, `bare` drops the words on a narrow place.
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import Icon from './Icon.vue'
import { HANDOFF, sendTo, videoFrame, type Target } from '../lib/sendTo'
import { banner } from '../lib/store'

const props = defineProps<{ src?: string | null; video?: () => HTMLVideoElement | null; only?: Target; bare?: boolean }>()
const emit = defineEmits<{ sent: [Target] }>()
const { t } = useI18n()
const router = useRouter()

async function send(to: Target) {
  try {
    const v = props.video?.()
    // a player: the frame it shows now (paused or playing); else the picture itself
    const src = v && v.readyState >= 2 ? await videoFrame(v) : props.src
    if (!src) { banner(t('sendto.noFrame')); return }
    v?.pause()
    emit('sent', to)
    await sendTo(to, src, (p) => router.push(p))
  } catch (e) { banner(t('sendto.failed', { msg: (e as Error).message })) }
}
const TO: Target[] = ['idea', 'lab']
</script>

<template>
  <span class="sendto" role="group" :aria-label="t('sendto.group')">
    <button v-for="to in TO.filter((x) => !only || x === only)" :key="to" type="button" class="sendto-b" :disabled="HANDOFF.busy"
      :title="t(`sendto.${to}Title`)" :aria-label="t(`sendto.${to}Title`)" @click.stop="send(to)">
      <Icon :name="to === 'idea' ? 'spark' : 'flask'" :size="14" /><span v-if="!bare">{{ t(`sendto.${to}`) }}</span>
    </button>
  </span>
</template>
