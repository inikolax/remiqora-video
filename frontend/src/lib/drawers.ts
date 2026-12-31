// Who draws the pictures by «Настройки» (S.cfg.drawers): from words and by reference, and their names. The texts name them
// as @:drawer.text and @:drawer.ref (locales/drawer.ts): the names there follow the choice.
import { watch } from 'vue'
import { i18n } from '../i18n'
import { S } from './store'

export const PIC_NAMES = { krea2: 'Krea 2', moss: 'MOSS Image', flux2: 'FLUX.2 Klein', flux3: 'FLUX.3 Klein' }
export const textModel = () => S.cfg?.drawers?.text || 'krea2'
export const refModel = () => S.cfg?.drawers?.ref || 'flux2'
export const textName = () => PIC_NAMES[textModel()]
export const refName = () => PIC_NAMES[refModel()]

watch(() => ({ text: textName(), ref: refName() }), (drawer) => {
  for (const l of ['ru', 'en'] as const) (i18n.global.mergeLocaleMessage as (l: string, m: object) => void)(l, { drawer })
}, { immediate: true, flush: 'sync' })
