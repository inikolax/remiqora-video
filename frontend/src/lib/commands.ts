// The commands of the search sheet (Ctrl+K, components/SearchSheet.vue): go somewhere, create, a few harmless actions -
// found by Russian and English words whatever the interface's language, no LLM. Nothing that deletes or costs GPU
// minutes is offered: «scene 4» opens the scene, the shooting button with its price is there.
import type { Router } from 'vue-router'
import { post } from './api'
import { Q } from './queue'
import { openJournal } from './journal'
import { editKeys, graphKeys } from './content'
import { S, banner, defaultVideo, reloadWords } from './store'
import { currentLocale, setLocale, t } from '../i18n'
import type { Tpl } from './templates'

export interface Command {
  id: string; title: string; sub?: string; icon: string
  words: string              // what else it is found by, both languages
  to?: string                // a screen; else `run`
  run?: (router: Router) => unknown
  keys?: boolean             // shows the hotkeys inside the sheet
  quick?: boolean            // offered before anything is typed
}

const go = (id: string, title: string, icon: string, to: string, words: string): Command => ({ id, title, icon, to, words })

async function newCanvas(router: Router, tp: Tpl | null) {
  try {
    const aspect = ['16:9', '9:16', '1:1', '4:3', '3:4'].includes(S.form.aspect) ? S.form.aspect : '16:9'
    const r = await post('/api/graphs', { name: tp?.name || t('idea.graph'), aspect, template: tp?.id || null, video_model: S.form.video || defaultVideo() })
    router.push(`/g/${r.project}`)
  } catch (e) { banner((e as Error).message) }
}

export function commands(o: { path: string; templates: Tpl[] }): Command[] {
  const lib = (x: string) => t('journal.cmd.libSec', { x })
  const set = (x: string) => t('journal.cmd.settingsSec', { x })
  const out: Command[] = []
  const last = [...S.projects].sort((a, b) => (b.updated || 0) - (a.updated || 0))[0]
  out.push({ id: 'new', title: t('journal.cmd.newVideo'), icon: 'plus', to: '/', quick: true, words: 'создать новый ролик видео идея new create video idea' })
  if (last) out.push({ id: 'last', title: t('journal.cmd.last'), sub: last.name || t('header.untitled'), icon: 'forward', quick: true,
    to: last.type === 'graph' ? `/g/${last.id}` : `/p/${last.id}`, words: 'открыть последний ролик проект недавний продолжить open last recent project continue' })
  out.push(
    { id: 'journal', title: t('journal.cmd.journal'), icon: 'clock', quick: true, run: () => openJournal(), words: 'журнал история что было ночью сбои journal history log overnight' },
    { id: 'queue', title: t('journal.cmd.queue'), icon: 'list', quick: true, run: () => { Q.open = true }, words: 'очередь задачи что сейчас снимается queue jobs running' },
    { id: 'free', title: t('journal.cmd.free'), sub: t('journal.cmd.freeSub'), icon: 'chip', quick: true, words: 'освободить видеопамять память выгрузить модель free unload video memory vram gpu',
      run: async () => { try { await post('/api/engine/free'); banner(t('journal.cmd.freed'), 'info') } catch (e) { banner((e as Error).message) } } },
    { id: 'keys', title: t('journal.cmd.keys'), icon: 'help', quick: true, keys: true, words: 'горячие клавиши сочетания shortcuts keys hotkeys keyboard' },
    { id: 'canvas', title: t('journal.cmd.newCanvas'), icon: 'nodes', run: (r) => newCanvas(r, null), words: 'создать новый холст граф узлы create new canvas graph nodes' },
    go('actor-new', t('journal.cmd.newActor'), 'user', '/library/actors/new', 'создать нового актера героя create new actor hero'),
    go('item-new', t('journal.cmd.newItem'), 'box', '/library/items/new', 'создать новый предмет одежда create new item prop clothes'),
    go('home', t('journal.cmd.home'), 'back', '/', 'главная домой home start'),
    go('videos', lib(t('library.sec.videos')), 'film', '/library/videos', 'библиотека ролики проекты видео library videos projects'),
    go('fav', t('journal.cmd.fav'), 'star', '/library/videos?view=fav', 'избранное избранные любимые favourites favorites starred'),
    go('trash', t('journal.cmd.trash'), 'trash', '/library/videos?view=trash', 'корзина удаленные вернуть trash bin deleted restore'),
    go('actors', lib(t('library.sec.actors')), 'users', '/library/actors', 'библиотека актеры герои library actors heroes'),
    go('items', lib(t('library.sec.items')), 'box', '/library/items', 'библиотека предметы одежда реквизит library items props clothes'),
    go('loras', lib(t('library.sec.loras')), 'layers', '/library/loras', 'библиотека лора library lora'),
    go('songs', lib(t('library.sec.songs')), 'music', '/library/songs', 'библиотека песни музыка треки library songs music tracks'),
    go('looks', lib(t('library.sec.looks')), 'palette', '/library/looks', 'библиотека виды стили library looks styles'),
    go('lab', t('journal.cmd.lab'), 'flask', '/lab', 'лаборатория одна сцена lab laboratory'),
    go('make', t('journal.cmd.make'), 'nodes', '/make', 'собрать граф форма build graph make'),
    go('help', t('journal.cmd.help'), 'help', '/help', 'справка помощь инструкция help guide manual'),
  )
  const sections: [string, string, string][] = [
    ['general', t('journal.cmd.secGeneral'), 'общие язык папки по умолчанию general language folders defaults'],
    ['cloud', t('journal.cmd.secCloud'), 'облако сервер аренда где работают модели cloud server runpod vast'],
    ['h3', 'MiniMax H3', 'h3 minimax веса модель weights model'], ['ref', t('journal.cmd.secRef'), 'ref2va лица фото faces'],
    ['ltx25', 'LTX 2.5', 'ltx веса модель weights'], ['ltx23', 'LTX 2.3', 'ltx веса модель weights'], ['wan5b', 'WAN 2.2 5B', 'wan веса weights'],
    ['krea', 'Krea 2', 'krea картинки фото pictures'], ['moss', 'MOSS Image', 'moss картинки pictures'],
    ['flux2', 'FLUX.2 Klein', 'flux картинки pictures'], ['flux3', 'FLUX.3 Klein', 'flux картинки pictures'],
    ['llm', t('journal.cmd.secLlm'), 'сценарист llm нейросеть текст writer'],
  ]
  out.push(go('settings', t('header.settings'), 'gear', '/settings', 'настройки параметры settings preferences'))
  for (const [k, name, words] of sections) out.push(go(`set-${k}`, set(name), 'gear', `/settings/${k}`, `настройки settings ${words}`))
  const other = currentLocale() === 'en' ? 'ru' : 'en'
  out.push({ id: 'lang', title: t('journal.cmd.lang'), icon: 'wave', words: 'язык английский русский language english russian',
    run: () => { setLocale(other); reloadWords() } })
  // on a video's screen: its steps and its scenes
  const pid = o.path.match(/^\/p\/([^/?]+)/)?.[1]
  const proj = pid ? S.projects.find((p) => p.id === pid) : null
  if (pid) {
    const steps: [string, string][] = [['script', 'сценарий раскадровка script storyboard'], ['cast', 'состав герои cast heroes'], ['places', 'места локации places locations'],
      ['frames', 'кадры стартовые лист раскадровки frames sheet'], ['shoot', 'съемка снять shoot render'], ['edit', 'монтаж edit montage']]
    for (const [s, words] of steps) {
      out.push(go(`step-${s}`, t('journal.cmd.stepOf', { x: t(`journal.step.${s}`) }), `step-${s}`, `/p/${pid}?step=${s}`, `${words} этот ролик this video`))
    }
    for (let n = 1; n <= (proj?.scenes || 0); n++) {
      out.push({ id: `scene-${n}`, title: t('journal.cmd.scene', { n }), sub: t('journal.cmd.sceneSub'), icon: 'clapper', to: `/p/${pid}?step=script&scene=${n}`,
        words: `сцена ${n} снять scene shoot` })
    }
  }
  for (const tp of o.templates) {
    out.push({ id: `tpl-${tp.id}`, title: t('journal.cmd.fromTpl', { name: tp.name }), sub: t('journal.cmd.tplSub'), icon: 'nodes', run: (r) => newCanvas(r, tp),
      words: 'шаблон готовый граф холст template ready graph canvas' })
  }
  return out
}

// the hotkeys that exist, for the sheet; the montage's and the canvas's are their own sheets' (lib/content.ts)
export interface KeyGroup { title: string; rows: [string, string][] }
export function hotkeys(): KeyGroup[] {
  const space = t('journal.keys.space')
  return [
    { title: t('journal.keys.everywhere'), rows: [[t('journal.keys.search'), 'Ctrl + K'], [t('journal.keys.esc'), 'Esc']] },
    { title: t('journal.keys.board'), rows: [[t('journal.keys.prevNext'), '← / →'], [t('journal.keys.peek'), space], [t('journal.keys.openScene'), 'Enter'], [t('journal.keys.unpick'), 'Esc']] },
    { title: t('journal.keys.edit'), rows: editKeys().flatMap((g) => g.rows) as [string, string][] },
    { title: t('journal.keys.graph'), rows: graphKeys().flatMap((g) => g.rows) as [string, string][] },
  ]
}
