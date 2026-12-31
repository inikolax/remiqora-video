// The texts name the picture model that really draws: every @:drawer.text / @:drawer.ref in frontend/src/locales resolves in
// both languages to the name put there (lib/drawers.ts), and no text says «Krea 2 draws» for the pictures by itself.
// Node 22.18+ (it reads TypeScript by itself), after `npm ci` in frontend; no browser.
//
//     node tools/test_drawer_names.mjs
import { readdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const { createI18n } = createRequire(new URL('../frontend/package.json', import.meta.url))('vue-i18n')
const dir = new URL('../frontend/src/locales/', import.meta.url)
let failed = 0
function ok(cond, what) {
  if (cond) console.log(`  ok  ${what}`)
  else { failed += 1; console.log(`FAIL  ${what}`) }
}

const messages = { ru: {}, en: {} }
for (const f of readdirSync(dir).filter((x) => x.endsWith('.ts'))) {
  const m = (await import(new URL(f, dir))).default
  for (const l of ['ru', 'en']) messages[l][f.slice(0, -3)] = m[l]
}
const flat = (o, at = '') => Object.entries(o || {}).flatMap(([k, v]) => (typeof v === 'string' ? [[at + k, v]] : v && typeof v === 'object' ? flat(v, `${at}${k}.`) : []))
const linked = { ru: flat(messages.ru), en: flat(messages.en) }
const i18n = createI18n({ legacy: false, locale: 'ru', messages, missingWarn: false, fallbackWarn: false })
for (const l of ['ru', 'en']) i18n.global.mergeLocaleMessage(l, { drawer: { text: 'WORDS', ref: 'REFS' } })

for (const l of ['ru', 'en']) {
  i18n.global.locale.value = l
  const withLinks = linked[l].filter(([, v]) => v.includes('drawer.'))
  const bad = withLinks.filter(([k, v]) => {
    const said = i18n.global.t(k, { done: 1, all: 2, n: 3, list: '4', t: '5' })
    const count = (s, w) => s.split(w).length - 1
    return said.includes('drawer.') || said.includes('@') || count(said, 'WORDS') !== count(v, 'drawer.text') || count(said, 'REFS') !== count(v, 'drawer.ref')
  })
  ok(withLinks.length > 20 && !bad.length, `${l}: ${withLinks.length} texts name the chosen model${bad.length ? `: not ${bad.map(([k]) => k).join(', ')}` : ''}`)
  // Krea 2 by name only where it is Krea 2 itself: its card, its LoRA, the face fix, a choice of the default
  const own = /^(models|settings|loraset|misc|drawer|lora\.)|facefix|faces|ffHow|kreaLora/
  const left = linked[l].filter(([k, v]) => /Krea 2/.test(v) && !own.test(k))
  ok(!left.length, `${l}: Krea 2 is not named for another model${left.length ? `: ${left.map(([k]) => k).join(', ')}` : ''}`)
}
ok(linked.ru.filter(([, v]) => v.includes('drawer.')).length === linked.en.filter(([, v]) => v.includes('drawer.')).length, 'as many in Russian as in English')
console.log(failed ? `${failed} failed` : 'all ok')
process.exit(failed ? 1 : 0)
