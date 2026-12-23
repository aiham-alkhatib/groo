/* Import this FIRST in a test that checks the Arabic page's own grammar -- how it counts nouns, its
   digits -- so ui/i18n.js (which reads the page's <html lang> once, when it loads) sees an Arabic page.
   Without a page it is English (English is the product's first language, Arabic a switch),
   and a test about Arabic counting would be testing the English book. Each test file runs in its own
   process, so this never leaks into another file. */
globalThis.document ??= {}
globalThis.document.documentElement = { lang: 'ar', dir: 'rtl' }
