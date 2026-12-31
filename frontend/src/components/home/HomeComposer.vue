<script setup lang="ts">
// The home's creation form, one panel for both modes (styles/home4.css): the headline «Что снимаем?» with «Справка» and
// «Просто | Профи»; then its sections in the order one makes a video, each a label on the left and its controls -
//   «Что получится»: the kind as understood or chosen (HomePills kind);
//   «О чём ролик» and «Кто и что в кадре»: the words and what is given (ComposerField; a clip's own piece, OwnPiece);
//   «Как это выглядит»: format, length, look, in «Профи» model and quality (HomePills);
//   «Что будет дальше»: the six steps with the time and the stops, «Настроить план» (PlanLine);
// and the foot: why «Сделать ролик» cannot go yet (or what the studio lacks) and the two ways to start (FlowGo).
// The panel takes dropped files. All of it reads and writes the one form of lib/useHome.ts.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import Icon from '../Icon.vue'
import GuideButton from '../help/GuideButton.vue'
import ModeSwitch from './ModeSwitch.vue'
import ComposerField from './ComposerField.vue'
import OwnPiece from './OwnPiece.vue'
import HomePills from './HomePills.vue'
import PlanLine from './PlanLine.vue'
import FlowGo from './FlowGo.vue'
import { S, live, videoModel } from '../../lib/store'
import { injectHome } from '../../lib/useHome'

const h = injectHome()
const { t } = useI18n()
// is the studio ready to shoot: the model this video uses is installed
const model = computed(() => videoModel(h.videoId))
const state = computed<'' | 'ok' | 'miss' | 'none'>(() => (!S.cfg ? '' : S.cfg.no_video_model ? 'none' : model.value && model.value.missing.length ? 'miss' : 'ok'))
const going = computed(() => !!h.job && live(h.job))
</script>

<template>
  <section class="hv-comp h3-comp f5" :class="{ over: h.over }" aria-labelledby="f5-h" @dragenter.prevent="h.dragIn" @dragover.prevent @dragleave="h.dragOut" @drop.prevent="h.onDrop">
    <header class="f5-top">
      <h1 id="f5-h">{{ t('home.title') }}</h1>
      <div class="h3-mode"><GuideButton guide="idea" /><ModeSwitch :model-value="h.mode" @update:model-value="h.setMode" /></div>
    </header>

    <div class="f5-row f5-kind">
      <h2 class="f5-l">{{ t('home4.kind') }}</h2>
      <div class="f5-c"><HomePills :only="['kind']" /><span class="f5-note">{{ t('home4.kindNote') }}</span></div>
    </div>
    <ComposerField />
    <OwnPiece />
    <div class="f5-row">
      <h2 class="f5-l">{{ t('home4.look') }}</h2>
      <div class="f5-c"><HomePills :only="['frame', 'len', 'look', 'model', 'quality']" /></div>
    </div>
    <div class="f5-row f5-next">
      <h2 class="f5-l">{{ t('home4.next') }}</h2>
      <div class="f5-c"><PlanLine /></div>
    </div>

    <div class="h3-foot f5-foot">
      <div class="f5-why">
        <p v-if="state === 'miss' || state === 'none'" class="h3-why warn">{{ state === 'none' ? t('homemodes.readyNone') : t('homemodes.readyNo', { name: model?.short || h.videoId }) }}
          <router-link class="link-btn" to="/settings/models">{{ t('homemodes.readyFix') }}</router-link></p>
        <p v-else-if="!h.what" id="h3-why" class="h3-why">{{ t('home3.why') }}</p>
        <p v-if="going" class="h3-why" role="status">{{ t('home.opens') }}</p>
      </div>
      <FlowGo />
    </div>
    <div v-if="h.runErr" class="hv-err h3-err" role="alert"><Icon name="warn" :size="16" /><span>{{ h.runErr }}</span><button type="button" class="link-btn" @click="h.runErr = ''">{{ t('home.got') }}</button></div>
    <div v-if="h.over" class="hv-drop" aria-hidden="true"><div><Icon name="drop" :size="18" /> {{ t('home.dropTitle') }}<small>{{ t('home.dropSub') }}</small></div></div>
  </section>
</template>
