// A clip's scene as the song sets it (stage 5 of the creation flow): its time in the song, its
// length (the song's, never picked), the words sung during it, and «поёт / без пения» - the scene's shot kind (`shot`:
// sing | perform | insert, app/llm/writer.py clip_shot is the server's twin). A kind picked by hand stays through
// rewrites (`shot_user`). «Поёт в кадре: везде · в припевах · нигде» sets every scene's flag at once - there is no
// rule of its own on the server, only the scenes' kinds.
import { scheduleSave, P } from './project'
import type { Plan, Scene } from './types'

// under this much voice in a scene «sing» is a mistake (writer.SING_MIN_VOICE): the lips would move over nothing
export const SING_MIN_VOICE = 0.2

export const sungText = (s: Scene): string => ((s.sung || []) as { text: string }[]).map((x) => x.text).join(' / ').trim()
// the scene's place in the song (the song's own time: the piece starts at clip.from)
export const songFrom = (p: Plan): number => Number(p.clip?.from) || 0
export const sceneAt = (p: Plan, s: Scene): number => songFrom(p) + (Number(s.start) || 0)
export const sceneEnd = (p: Plan, s: Scene): number => songFrom(p) + (Number(s.end) || (Number(s.start) || 0) + (Number(s.seconds) || 5))

export const isSinging = (s: Scene): boolean => s.shot === 'sing'
// a scene can sing when the video has people and there are words with enough voice in its seconds
export const canSing = (p: Plan, s: Scene): boolean => p.mode !== 'none' && !!sungText(s) && (s.voice == null || Number(s.voice) >= SING_MIN_VOICE)

/** «поёт» on or off: sing, or (off) perform - an insert stays an insert when it is switched off. As the server's
 *  clip_shot: the singing line is the words sung, a singing scene goes to the clip's singing model and starts from the
 *  singer's photo; one that stops singing leaves both. */
export function setSinging(p: Plan, s: Scene, on: boolean, save = true): void {
  if (on && !canSing(p, s)) return
  const shot = on ? 'sing' : s.shot === 'insert' ? 'insert' : 'perform'
  if (s.shot === shot) return
  s.shot = shot
  s.shot_user = true
  const words = ((s.sung || []) as { text: string }[]).map((x) => x.text).join(' ').trim()
  s.lines = (s.lines || []).filter((l: any) => l.how !== 'sing')
  if (on && words) s.lines = [{ who: 1, text: words, how: 'sing' }, ...s.lines.filter((l: any) => l.who !== 1)]
  if (on && p.mode === 'several' && !(s.who || [1]).includes(1)) s.who = [...new Set([1, ...(s.who || [])])].sort()
  const c = p.clip || {}
  const singModel = c.sing_model || P.proj?.settings.clip?.sing_model
  if (s.kind === 'new') {
    if (singModel) { if (on) s.model = singModel; else if (s.model === singModel) delete s.model }
    if (c.photo) {
      if (on && !s.start_photo) s.start_photo = c.photo
      else if (!on && s.start_photo === c.photo) { delete s.start_photo; delete s.start_en }
    }
  }
  if (save) scheduleSave()
}

// a scene in a chorus: its part says so (the clip planner names a chorus part «chorus»)
export const inChorus = (s: Scene): boolean => s.part === 'chorus'

export type SingRule = 'all' | 'chorus' | 'none'
export const SING_RULES: SingRule[] = ['all', 'chorus', 'none']
const want = (p: Plan, s: Scene, r: SingRule) => r === 'all' ? canSing(p, s) : r === 'chorus' ? canSing(p, s) && inChorus(s) : false

/** Which of the three the scenes are now ('' - set scene by scene). */
export function singRule(p: Plan): SingRule | '' {
  const sc = p.scenes.filter((s) => s.shot !== 'insert')
  if (!sc.length) return ''
  return SING_RULES.find((r) => sc.every((s) => isSinging(s) === want(p, s, r))) || ''
}
/** Every scene that can sing set by the rule (inserts stay inserts). */
export function setSingRule(p: Plan, r: SingRule): void {
  for (const s of p.scenes) if (s.shot !== 'insert') setSinging(p, s, want(p, s, r), false)
  scheduleSave()
}
// the clip has a chorus at all (else «в припевах» means nothing)
export const hasChorus = (p: Plan): boolean => p.scenes.some(inChorus)
