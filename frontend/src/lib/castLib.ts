// «Состав» and the actor library (stage 3 of the creation flow, app/cast_lib.py): a hero replaced by a library actor or
// added from it (a COPY, never a live link), the copy made again when the actor changed since («Обновить из
// Библиотеки»), a hero saved as an actor («В Библиотеку»). A replace or an update asks what it costs first (the
// stage 2 dialog, POST /flow/cost) - the frames and the shots it makes old are marked on the ribbon.
import { ref } from 'vue'
import { P, flushSave, projectCall, reloadProject } from './project'
import { confirmCost } from './projectFlow'
import { post } from './api'
import { banner } from './store'
import { type Actor, listActors } from './library'
import { t } from '../i18n'

// «Профи» is the home's choice (lib/useHome.ts), read where the video's screen needs it
export const isPro = () => { try { return localStorage.getItem('rv.home.mode.v1') === 'pro' } catch { return false } }

// the library's actors that can play a hero: with a picture of any kind
export const ACTORS = ref<Actor[]>([])
export async function loadActors() {
  try { ACTORS.value = (await listActors()).filter((a) => a.images?.ref || a.images?.photo || a.images?.face) } catch { ACTORS.value = [] }
}

// where a hero comes from: a library actor's copy, a photo (their own or the project's), or drawn from words
export type HeroSource = 'library' | 'photo' | 'words'
export function sourceOf(c: Record<string, any>): HeroSource {
  if (c.from_actor) return 'library'
  if (c.from_photo || (c.photo && !c.drawn)) return 'photo'
  return 'words'
}

const heroName = (i: number) => {
  const c = P.proj?.plan?.cast?.[i] || {}
  return c.name || t('board.cast.heroN', { n: i + 1 })
}

// «Заменить актёра» (i a hero there) / «+ Герой из Библиотеки» (i the next one)
export async function putActor(i: number, a: Actor): Promise<boolean> {
  const cast = P.proj?.plan?.cast || []
  if (i < cast.length) {
    const ok = await confirmCost(t('cast.costReplace', { a: heroName(i), b: a.name }), { actor: { cast: i, id: a.id } })
    if (!ok) return false
  }
  return projectCall('POST', `/cast/${i}/actor`, { actor: a.id })
}
// «Обновить из Библиотеки»
export async function refreshActor(i: number): Promise<boolean> {
  const ok = await confirmCost(t('cast.costRefresh', { a: heroName(i) }), { refresh: i })
  return ok && projectCall('POST', `/cast/${i}/refresh`)
}
// «В Библиотеку»: the answer is the actor and the project
export async function heroToLibrary(i: number): Promise<boolean> {
  await flushSave()
  try {
    const r = await post<{ actor: Actor }>(`/api/projects/${P.proj!.id}/cast/${i}/library`, {})
    await reloadProject()
    banner(t('cast.savedToLib', { name: r.actor.name }), 'info')
    loadActors()
    return true
  } catch (e) { banner((e as Error).message); return false }
}
