/* The page's words, by key (English first, Arabic a switch).

   The language is the page's own <html lang>, which the server writes when it serves the page
   (i18n.py), so nothing here asks for it and nothing flips after the first frame.

   Every new sentence on screen goes through t() -- the ratchet test (tests/test_i18n_ratchet.py)
   fails a file that gains an Arabic literal. Old ones move here file by file. A key names what the words are for, not the words:
   'composer.send', not 'send'. */

// Relative, not '/lang/…': the node tests load this file from disk, where '/' is the drive's root.
import en from './lang/en.js'

/* Any language there is a book for: English always,
   and the page's own book fetched once, before any module that asks for words runs -- a new language
   is a new file in ui/lang/, nothing here changes. A code that is not a code, or a book that will
   not load, is English. No page (a node test importing a module that imports this): English. */
const root = globalThis.document?.documentElement
const asked = /^[a-z]{2,3}(-[a-z0-9]{2,8})?$/.test(root?.lang || '') ? root.lang : 'en'
let book = en
if (asked !== 'en') {
  try { book = (await import(`./lang/${asked}.js`)).default } catch { book = en }
}
export const lang = book === en ? 'en' : asked
export const rtl = root?.dir === 'rtl'

/* The words for `key`, with {name} filled from `values`. English when this language lacks the
   key, and the key itself when both do: a missing string shows as its name, never as nothing. */
export function t(key, values) {
  const text = book[key] ?? en[key] ?? key
  return values ? text.replace(/\{(\w+)\}/g, (all, name) => (name in values ? String(values[name]) : all)) : text
}

/* `key` for a count of `n`: the book's own form for that count when it has one ('learn.pages.few'),
   the plain key when it does not. Arabic counts in six forms (2 pages, 3 to 10, 11 and up are three
   different words), English in two; Intl knows which form a number takes in each language. */
const plural = new Intl.PluralRules(lang)
export function tn(key, n, values) {
  const form = `${key}.${plural.select(n)}`
  return t(form in book ? form : key, { n: number(n), ...values })
}

/* A number written the page's way. One place for it, so ٤٣٪ and 21:10 cannot end up on the same
   screen. Which digits the Arabic page uses is an open call; today 'ar' gives the Latin ones in the
   panel's browser (measured with 43). */
export function number(value, options) {
  return Number(value).toLocaleString(lang === 'ar' ? 'ar' : 'en', options)
}

/* The digits inside a string, as the Arabic page has always written them by hand: Arabic-Indic
   there (activity.js, statusline.js, transcript.js each had their own copy), plain
   on every other page. Whether the Arabic page keeps them is the same open call as number() above. */
export function digits(value) {
  const text = String(value)
  return lang === 'ar' ? text.replace(/\d/g, (d) => String.fromCharCode(0x660 + Number(d))) : text
}

/* A percentage the page's way: 43% here, ٤٣٪ on the Arabic page. layout.js had its own copy that
   wrote ٤٣٪ on every page, so the English panel showed the plan's share in Arabic digits.
   tests/test_i18n_numbers.mjs keeps any page-wide Arabic digit from coming back. */
export function percent(value) {
  const whole = Math.round(Number(value))
  return lang === 'ar' ? `${digits(whole)}\u066A` : `${whole}%`
}
