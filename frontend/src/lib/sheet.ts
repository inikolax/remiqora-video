// The storyboard sheet (app/sheet.py) as a download: fetched, so that the button can show it is being made and a
// refusal is said in the server's words.
import { currentLocale } from '../i18n'

export async function downloadSheet(pid: string, kind: 'png' | 'pdf') {
  const r = await fetch(`/api/projects/${pid}/sheet.${kind}`, { headers: { 'X-Lang': currentLocale() } })
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail || r.statusText)
  const name = /filename\*=UTF-8''([^;]+)/.exec(r.headers.get('content-disposition') || '')?.[1]
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await r.blob())
  a.download = name ? decodeURIComponent(name) : `sheet.${kind}`
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
}
