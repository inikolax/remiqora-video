<script setup lang="ts">
// The home: one creation form, the page's centrepiece (HomeComposer, styles/home4.css). Its sections in the order one
// makes a video: «Что получится» (the kind), «О чём ролик» (the words), «Кто и что в кадре» (actors, items, song,
// photo, video), «Как это выглядит» (format, length, look; «Профи» adds model and quality), «Что будет дальше» (the
// six steps with their time and stops, «Настроить план» - PlanLine / FlowSteps), then the two ways to start,
// «Собрать на холсте» and «Сделать ролик», every setting in one request (lib/useHome.ts). Under the form: the other
// ways in when opened (StartPanels: the clip's whole form, the beat clip's, own prompts), «Профи»'s «Ещё входы»
// (StudioTiles), the door to the canvas, the Lab and «Видео → видео» (DoorLine); in «Профи» the form docks on scroll.
// The pieces are in components/home/. The gallery of all the videos is the Library's «Ролики».
import AwayCard from '../components/home/AwayCard.vue'
import HomeComposer from '../components/home/HomeComposer.vue'
import StartPanels from '../components/home/StartPanels.vue'
import DoorLine from '../components/home/DoorLine.vue'
import StudioTiles from '../components/home/StudioTiles.vue'
import DockBar from '../components/home/DockBar.vue'
import { provideHome, useHome } from '../lib/useHome'

const home = useHome()
provideHome(home)
</script>

<template>
  <div class="home hv-home h3-home" :data-mode="home.mode">
    <main class="hv-main h3-main">
      <AwayCard />
      <HomeComposer />
      <StartPanels />
      <StudioTiles v-if="home.mode === 'pro'" />
      <DoorLine />
    </main>
    <DockBar />
  </div>
</template>
