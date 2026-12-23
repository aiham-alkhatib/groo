import { t } from './i18n.js'

/* How the range is painted.

   The fourth list beside forms, openings and thinking, and the only one about
   the ground rather than the ball. The last two were tuned on a
   copy of the scene with every colour on a slider, and sit beside the two looks the panel had first.

   Two ways to paint, and a theme picks one:

     lab 0 the panel's own recipe: the minion's palette and its harmony
             neighbours, shade -> body -> crest. `split` 0 is the single hue it
             had first; 1 is the language tutor's blue everywhere with the minion's colour
             coming through in patches. `tone` scales the light and `chroma`
             pulls it towards grey, which darkens it.
     lab 1 a second recipe: two fixed colours laid out in noise
             regions, knots of a third, a crest colour, an air colour, and the
             light as factors of the local hue. Fixed colours: these do not
             follow the minion.

   `sky` and `bg` repaint the page behind the canvas; the
   first two leave the stylesheet's own. `keep` and `grain` are the share of
   the ground's grid drawn and the size of a grain (1 and GRAIN_SIZE if left
   out). `knotFromMinion` paints a lab theme's knots in the minion's colour,
   and `skyFromMinion` mixes the sky from it (see app.js paintSky). */

export const THEMES = [
  {
    id: 'first',
    label: t('themes.first'),
    lab: 0, split: 0, tone: 1, chroma: 1,
    // And the grain it had: a third of the tripled grid is the
    // old 520 x 720 count, at the old full size.
    keep: 1 / 3, grain: 1,
  },
  {
    id: 'current',
    label: t('themes.current'),
    lab: 0, split: 1, tone: 0.58, chroma: 0.78,
  },
  {
    id: 'nebula',
    label: t('themes.nebula'),
    lab: 1, tone: 0.7, chroma: 0.95,
    a: '#3a2a6e', b: '#1f5f6e', knot: '#c04a9a', crest: '#e6d6ff', air: '#1a1033',
    region: [0.18, 0.5, 0.25], knots: [0.25, 0.9, 0.7], jitter: 0.12, seed: 40,
    shadow: 0.10, body: 0.32, crestK: 0.45, thread: 0.7, lip: 1.1, airK: 0.75,
    sky: '#16102a', bg: '#07050f',
    // The knots and the sky follow the minion: the knots are
    // its colour, and the sky is that colour at `skyFromMinion` of the way
    // out of `bg`. The violet and teal body stays.
    knotFromMinion: true, skyFromMinion: 0.18,
  },
  {
    id: 'desert',
    label: t('themes.desert'),
    lab: 1, tone: 0.75, chroma: 0.9,
    a: '#2a3566', b: '#3d4f8a', knot: '#8fa8ff', crest: '#cfd8ff', air: '#10163a',
    region: [0.12, 0.5, 0.3], knots: [0.08, 0.6, 0.5], jitter: 0.05, seed: 12,
    shadow: 0.10, body: 0.35, crestK: 0.55, thread: 0.35, lip: 1.3, airK: 0.8,
    sky: '#121a33', bg: '#06080f',
  },
]

export function themeById(id) {
  return THEMES.find((theme) => theme.id === id) || THEMES[1]
}
