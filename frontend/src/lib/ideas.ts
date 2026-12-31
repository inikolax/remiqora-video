// The home's ideas for a video («С чего начать», components/home/IdeaWall.vue; GET /api/ideas): each one a kind, a
// format, a length, a look, what it needs given (a song, a photo), its name and words in both languages, and a poster
// and a video when the studio has them - the wall works with neither. Loaded once per page; the words are picked by the
// interface's language when they are shown. The composer's field shows the stories' words as its examples.
import { reactive } from 'vue'
import { api } from './api'
import { currentLocale } from '../i18n'

export type IdeaKind = 'story' | 'clip' | 'photo' | 'toon' | 'beat'
export const IDEA_KINDS: IdeaKind[] = ['story', 'clip', 'photo', 'toon', 'beat']
// the kind's mark: a story - its script, a clip - the song, from a photo - the photo, a cartoon - the look, a beat clip -
// the hits (lib/icons.ts)
export const KIND_ICON: Record<IdeaKind, string> = { story: 'step-script', clip: 'song', photo: 'photo', toon: 'look', beat: 'quality' }
export interface Idea {
  id: string; kind: IdeaKind; aspect: '16:9' | '9:16' | '1:1' | null; seconds: number; look: string | null; needs: 'song' | 'photo' | null
  name_ru: string; name_en: string; text_ru: string; text_en: string; poster: string | null; video: string | null; ratio: number
}

export const IDEAS = reactive({ list: [] as Idea[], state: '' as '' | 'loading' | 'ok' | 'error' })
export function loadIdeas(): Promise<void> {
  if (IDEAS.state === 'loading' || IDEAS.state === 'ok') return Promise.resolve()
  IDEAS.state = 'loading'
  return api<{ ideas: Idea[] }>('/api/ideas').then((r) => {
    const list = (r?.ideas || []).filter((x) => x && IDEA_KINDS.includes(x.kind))
    IDEAS.list = list
    IDEAS.state = list.length ? 'ok' : 'error'   // nothing to show is the same as no ideas at all: the canvases' tab
  }).catch(() => { IDEAS.state = 'error' })
}

const en = () => currentLocale() === 'en'
export const ideaName = (x: Idea) => (en() ? x.name_en || x.name_ru : x.name_ru || x.name_en) || ''
export const ideaText = (x: Idea) => (en() ? x.text_en || x.text_ru : x.text_ru || x.text_en) || ''
// the frame's proportions: the server's, else the format's, else wide
export const ideaRatio = (x: Idea) => (x.ratio > 0 ? x.ratio : x.aspect === '9:16' ? 9 / 16 : x.aspect === '1:1' ? 1 : 16 / 9)
