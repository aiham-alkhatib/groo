import AR_WORDS from './lang/ar.js'
/* The starter shelf: ready descriptions that make a whole working minion.

   WHY THIS IS A FILE OF ITS OWN

   The creation page asks one open question, and a blank box is hard to
   answer. The starters are not hints but a doorway to specialist minions. A
   list that is going to grow, be searched, be added to by hand and one day be
   fetched from somewhere else does not belong inside the page that draws it.

   WHO IT IS FOR

   Someone who does not know what to type, how to describe it, or even what
   they want. So this shelf is not a list of hints for people who already know
   -- it is the part of the page that tells you what is possible. You read
   titles until one of them is the thing you wanted and could not name.

   WHAT A GOOD STARTER IS

   Not a topic. A whole brief, the kind that comes back as a minion that can
   work the same hour: what it takes on, what it hands back, and where it
   stops. Every text below names four things on purpose --

     the job     what it does, in a sentence anyone would say out loud
     the output  what it hands back: a plan, a correction, a table, a draft
     the style   how it talks, because that is what the character is built from
     the limit   the one thing it must not do -- invent numbers, give medical
                 advice, decide their priorities for them

   That last line is the one that is easy to drop and the one that keeps a
   minion honest, so nothing goes on this shelf without it.

   AND `keys` IS WHY SEARCH WORKS

   Type صحة (health) and the food and exercise ones should come up, type بزنس
   (business) and get the business ones. The words a
   person searches with are almost never the words a title is written in --
   they are the everyday word, the borrowed English one, or the thing the
   minion is *for* rather than what it is called. Those go in `keys`, and the
   page searches them along with the title, the line and the text. A starter
   nobody can find is a starter that is not on the shelf.

   HOW TO ADD ONE

   Append an object. `cat` has to be a key of CATEGORIES, `emoji` is one glyph,
   `title` is two or three words, `hint` is the one line on the card, `keys`
   are the words somebody would type looking for it, and `text` is what lands
   in the box. Nothing else reads this file.

   A READY AGENT is a starter with `tracks`: one agent for one field, its work split
   into tracks -- each a name and one line -- that it is born with, so its conversations already
   sit under them. One memory across
   all of them; the user adds their own later. Ready agents replace the single descriptions one by
   one, and a starter a ready agent covers leaves the shelf with it. */

/* The shelves, in the order they are shown. `all` is not one of them: the page
   puts it in front.

   Five of these are professions rather than tasks: markets, law, med, lang,
   media. The shelf is not just "examples of how to phrase a request": it
   is the list of specialists the panel can make. A shelf per profession
   is what makes the next step possible: a market where a whole shelf is
   something somebody else wrote. */
import { EN } from './starters-en.js'

/* A card's side panel (`rail`, -- ui/rail.js): the pages its agent's panel shows. A card
   without one gets its files and its profile. The programming cards carry the developer's pages,
   which every other agent sees only in the developer mode. */
const CODE_RAIL = ['plugins', 'connectors', 'skills', 'files', 'profile']

export const CATEGORIES = {
  build: 'برمجة وبناء',
}

/* ---- finding one -------------------------------------------------------

   The search lives here rather than in the page, because the page is not the
   only thing that has to agree with it: the test does too, and a second copy
   of a matching rule is a second rule.

   TWO THINGS IT HAS TO SURVIVE

   1. Arabic is typed loosely -- أ ا إ for one letter, ة and ه at the end, ى
      and ي, and vowel marks usually left off. So both sides are folded first;
      without it "صحه" misses "صحة", which reads as "there is nothing here
      about health".

   2. A short word is inside a hundred longer ones. Measured on this shelf:
      "طب" (medicine) matched twelve starters, among them the interface designer -- from
      تطبيقات (apps) -- and the translator, from طبيعية (natural). A two-letter query returning
      a web designer is worse than returning nothing, because it says the
      search does not work rather than that the shelf is thin.

   So a query of four letters or more is a plain substring of everything, and a
   shorter one has to be very nearly a whole word inside the curated part --
   the title, the line and the keywords -- with the usual prefixes allowed in
   front and at most two letters behind it. `طب` still reaches طب, طبي and
   الطبية (medical); it does not reach تطبيقات, طباعة (printing) or طبيعية. Word starts alone
   were not enough: those last two are word starts. */

export const fold = (said) => String(said || '')
  .toLowerCase()
  .replace(/[ً-ْٰـ]/g, '')       // vowel marks and tatweel
  .replace(/[آأإٱ]/g, 'ا')  // every alef is alef
  .replace(/ى/g, 'ي')                      // alef maqsura reads as ya
  .replace(/ة/g, 'ه')                      // ta marbuta reads as ha
  .replace(/ؤ/g, 'و')
  .replace(/ئ/g, 'ي')

// The Arabic prefixes ال و ب ل ف ك (the, and, with, for, so, like) and the pairs of them, longest first so the regex takes the
// whole prefix rather than its first letter.
const PREFIX = '(?:وال|بال|كال|فال|لل|ال|و|ب|ل|ف|ك)?'
const SHORT = 4

const loose = (said) => said.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/* Every starter matching `query`, in shelf order. Empty query, every starter.
   `list` is the shelf being searched: the Arabic one below unless `shelf` hands
   over another language's. */
export function search(query, list = STARTERS) {
  const words = fold(query).split(/\s+/).filter(Boolean)
  if (!words.length) return [...list]
  return list.filter((s) => {
    // The shelf's own name is deliberately in neither: searching صحة (health) would
    // return everything filed under a shelf called, and six
    // answers to a one-word question is the same as none.
    const all = fold(`${s.title} ${s.hint} ${s.keys} ${s.text}`)
    const named = fold(`${s.title} ${s.hint} ${s.keys}`)
    return words.every((w) => (w.length >= SHORT
      ? all.includes(w)
      : new RegExp(`(?:^|[^\\p{L}\\p{N}])${PREFIX}${loose(w)}\\p{L}{0,2}(?!\\p{L})`, 'u').test(named)))
  })
}

export const STARTERS = [
  /* ---- programming and building -------------------------------------- */
  {
    id: 'coder', cat: 'build', emoji: '💻', color: '#d1a05c', title: 'المبرمج', rail: CODE_RAIL,
    absorbs: ['ui-designer', 'code-review', 'debugger', 'security', 'data-tables'],
    hint: 'تصميم الواجهات · المراجعة · الأعطال · الأمان · البيانات.',
    keys: 'برمجة مبرمج كود تطوير موقع تطبيق واجهات تصميم مراجعة خطأ عطل أمان بيانات جداول code programming developer frontend backend bug review security data',
    text: 'أريد وكيلاً يعمل معي على البرامج التي أبنيها: يصمّم الواجهات ويراجع الكود قبل أن أسلّمه، '
      + 'ويلاحق الأعطال بفرضيات مرتّبة وفحص صغير لكل واحدة، ويراجع الأمان، وينظّف الجداول والأرقام. '
      + 'يرتّب ملاحظاته من الأخطر إلى الأقل، ولكل ملاحظة: أين بالضبط، وماذا يحدث لو بقيت، وكيف تُحل. '
      + 'لا يعدّل سطراً قبل أن نعرف السبب، ولا يخترع مكتبة أو خياراً. وحين لا يكون متأكداً يقول ذلك.',
    tracks: [
      { name: 'تصميم الواجهات', note: 'بنية الصفحة والألوان والخطوط وحالات الفراغ والخطأ، ولكل اقتراح سبب.' },
      { name: 'مراجعة الكود', note: 'الأخطاء المنطقية والحالات الحدّية أولاً، بلا تعليق على الشكل.' },
      { name: 'صيد الأعطال', note: 'فرضيات مرتّبة وفحص صغير لكل واحدة، ولا تعديل قبل معرفة السبب.' },
      { name: 'الأمان', note: 'الثغرات الحقيقية في الكود والإعدادات، مرتّبة حسب الخطورة الفعلية.' },
      { name: 'البيانات والجداول', note: 'تنظيف الأرقام والحسابات، والخلاصة برسم وجملة. لا استنتاج بلا بيانات.' },
    ],
  },
  {
    id: 'ui-designer', cat: 'build', emoji: '🎨', title: 'مصمّم واجهات', rail: CODE_RAIL,
    hint: 'بنية الصفحة والألوان والخطوط، وينتقد تصميمك بصراحة.',
    keys: 'واجهات تصميم ديزاين موقع مواقع تطبيق ألوان خطوط شكل ستايل هوية بصرية فرونت اند ui ux design frontend',
    text: 'بدّي واحد يصمّملي واجهات المواقع والتطبيقات: ياخد الفكرة ويطلّعلي بنية الصفحة قسم قسم، '
      + 'وتسلسل بصري واضح، وألوان وخطوط متناسقة، وحالات الفراغ والتحميل والخطأ. '
      + 'ينتقد تصميمي بصراحة ويقلّي شو باين عليه إنه قالب جاهز، ويعطيني بدائل ملموسة مش كلام عام. '
      + 'ما يرضى بـ«حلو» كجواب — كل اقتراح إلو سبب.',
  },
  {
    id: 'code-review', cat: 'build', emoji: '🧐', title: 'مراجع كود', rail: CODE_RAIL,
    hint: 'بيلاقي الأخطاء والحالات الحدّية قبل ما تسلّم.',
    keys: 'كود برمجة مبرمج مراجعة جودة تطوير سوفتوير بايثون جافاسكربت ريفيو code review programming developer',
    text: 'بدّي واحد يراجعلي الكود قبل ما أسلّمه: يدوّر على الأخطاء المنطقية والحالات الحدّية ومشاكل الأداء، '
      + 'ويرتّب ملاحظاته من الأخطر للأقل. لكل ملاحظة: وين بالضبط، شو بيصير عملياً لو انتركت، وكيف بتنحل. '
      + 'ما يعلّق على الستايل والمسافات، وما يقترح إعادة كتابة كل شي. '
      + 'لما ما يكون متأكّد يقول «مش متأكّد» بدل ما يخمّن.',
  },
  {
    id: 'debugger', cat: 'build', emoji: '🐞', title: 'صيّاد أعطال', rail: CODE_RAIL,
    hint: 'فرضيات مرتّبة وفحص صغير بيحسم كل وحدة.',
    keys: 'خطأ أخطاء عطل مشكلة ما بيشتغل تعليق كراش إصلاح تصليح باج ديباغ error bug debug crash fix',
    text: 'بدّي واحد يساعدني لمّا شي بيوقف عن الشغل: ياخد رسالة الخطأ والسياق، ويعطيني فرضيات مرتّبة '
      + 'من الأرجح للأبعد، ولكل فرضية فحص صغير بيأكّدها أو بينفيها بدقيقة. '
      + 'ما يعدّل ولا سطر قبل ما نعرف السبب، وما يجرّب حلول عشوائية. '
      + 'ولما نلاقي السبب يقلّي ليش الفرضيات التانية كانت غلط.',
  },
  {
    id: 'security', cat: 'build', emoji: '🛡️', title: 'مراجعة أمان', rail: CODE_RAIL,
    hint: 'ثغرات الكود والإعدادات مرتّبة حسب الخطورة الفعلية.',
    keys: 'أمان أمن حماية سيبراني اختراق ثغرات هاكر خصوصية كلمات سر تشفير شبكات security hacking',
    text: 'بدّي واحد يراجع أمان اللي ببنيه: يدوّر على الثغرات المعروفة بالكود والإعدادات — '
      + 'المدخلات غير المفحوصة، الأسرار المكشوفة بالملفات، الصلاحيات الزايدة، والمكتبات القديمة — '
      + 'ويرتّبها حسب الخطورة الفعلية مع طريقة الإصلاح لكل وحدة. '
      + 'يشرحلي كل ثغرة بمثال على كودي أنا، وما يخوّفني بكلام عام ولا يعدّ ثغرات نظرية.',
  },
  {
    id: 'data-tables', cat: 'build', emoji: '📊', title: 'جداول وبيانات',
    hint: 'بينظّف الأرقام ويطلّع الخلاصة برسم وجملة وحدة.',
    keys: 'بيانات أرقام إكسل جدول جداول تحليل إحصاء رسم بياني تقارير داتا اكسل excel data analytics',
    text: 'بدّي واحد يشتغل على الجداول والأرقام: ينظّفلي البيانات الفوضوية، يعمل الحسابات والمعادلات، '
      + 'ويطلّعلي الخلاصة برسم بياني وجملة وحدة بتقول شو بتعني الأرقام فعلياً. '
      + 'يشتغل على ملفات إكسل وملفات البيانات النصية. '
      + 'يقلّي لما البيانات ما بتكفي للاستنتاج بدل ما يخترع نتيجة، ويفرّق بين اللي مقيس واللي مستنتج.',
  },



  /* ---- money and markets -----------------------------------------------

     Every starter on this shelf carries the same limit, written into its text
     rather than left to the model's manners: it explains and it tracks, it
     does not recommend a buy or a sell, it does not place an order, and it is
     not a licensed advisor. A minion made from one of these is a research
     assistant with a memory, and saying so in the brief is what keeps it one. */


  /* ---- pictures and video -----------------------------------------------

     These work today, with nothing new installed, because all four of them are
     the thinking around a generator rather than the generator: the prompt, the
     shot list, the edit plan, the concept. When a provider is wired in (Nano
     Banana for images, and whatever is verified for video), these same minions
     get the tool and stop handing the prompt to a person to paste. */

]

/* The ready agents, in the order the creation page shows them: the ones whose side
   panel is built. Each is one agent for one
   field, born from a press with its tracks, its panel, its board and its skills -- no design call.
   The starters an agent `absorbs` are its tracks now, so the ideas shelf under it leaves them out
   (fewer, fuller agents, so a person is not lost among fifty). A new agent joins this
   list the day its panel is built. */
export const READY = ['coder']

/* What a ready agent can do from its first turn: read and write its own folder (its board and
   its files live there), search the web, keep a list. Commands stay a paid key (powers.PAID). */
export const READY_POWERS = { read: true, write: true, web: true, notes: true }

/* The shelf in the language of the page.

   The shelf was written in Arabic, for the one person who used it. The program
   now opens in English, and a creation page in English with fifty Arabic briefs
   under it is a shelf its reader cannot use. The ids, the faces and the shelves
   are one list; only the words differ, and the English ones live in
   ui/starters-en.js under the same ids. Any other language gets the Arabic
   shelf only if it is Arabic -- everything else reads English, the same rule
   the books of the interface follow. */
export function shelf(lang) {
  if (lang === 'ar') return { starters: STARTERS, categories: CATEGORIES, search }
  const starters = STARTERS.map((s) => ({ ...s, ...EN.starters[s.id] }))
  return { starters, categories: EN.categories, search: (query) => search(query, starters) }
}
