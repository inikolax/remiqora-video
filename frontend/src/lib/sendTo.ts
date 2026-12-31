// «Отправить в другой инструмент»: a picture of the studio (a scene's frame, a hero's portrait, a place, a picture
// node, an actor's photo) or the frame a player stands on goes to another tool as its input:
//   «В идею» - the home's photo («Что снимаем?» → Фото: the hero, or the first frame of a story);
//   «В лабораторию» - the lab's start frame.
// Both tools take a picture the same way: an upload to POST /api/frames gives {name, url} (the home keeps it as
// S.form.autoPhoto, the lab as its frame). So the picture is fetched here, uploaded as a new frame, handed over in
// HANDOFF and the tool's screen opened; the tool takes it on its start (useHome, LabView) and clears it.
import { reactive } from 'vue'
import { api } from './api'

export type Target = 'idea' | 'lab'
export interface Frame { name: string; url: string }
export const HANDOFF = reactive<{ idea: Frame | null; lab: Frame | null; busy: boolean }>({ idea: null, lab: null, busy: false })

// the frame a <video> shows now, as a PNG (same-origin videos only - the studio's own files)
export function videoFrame(v: HTMLVideoElement): Promise<Blob> {
  return new Promise((ok, fail) => {
    if (!v.videoWidth) { fail(new Error('no frame')); return }
    const c = document.createElement('canvas')
    c.width = v.videoWidth
    c.height = v.videoHeight
    c.getContext('2d')!.drawImage(v, 0, 0)
    c.toBlob((b) => (b ? ok(b) : fail(new Error('no frame'))), 'image/png')
  })
}

async function upload(src: string | Blob): Promise<Frame> {
  let blob = src as Blob
  if (typeof src === 'string') {
    const r = await fetch(src)
    if (!r.ok) throw new Error(`${r.status} ${src}`)
    blob = await r.blob()
  }
  // the server takes png / jpg / webp by the name's extension
  const ext = blob.type === 'image/jpeg' ? '.jpg' : blob.type === 'image/webp' ? '.webp' : '.png'
  const fd = new FormData()
  fd.append('file', new File([blob], `frame${ext}`, { type: blob.type || 'image/png' }))
  return api<Frame>('/api/frames', { method: 'POST', body: fd })
}

// send a picture (its URL, or a frame already taken) to a tool and open it (`go` - the router's push: this module is
// imported by the home, which the router imports)
export async function sendTo(to: Target, src: string | Blob, go: (path: string) => unknown) {
  if (HANDOFF.busy) return
  HANDOFF.busy = true
  try {
    HANDOFF[to] = await upload(src)
    await go(to === 'idea' ? '/' : '/lab')
  } finally { HANDOFF.busy = false }
}

// the tool's side: the picture handed to it, once
export function takeHandoff(to: Target): Frame | null {
  const f = HANDOFF[to]
  HANDOFF[to] = null
  return f
}
