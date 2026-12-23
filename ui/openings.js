import { t } from './i18n.js'

/* How the ball arrives.

   The other list -- ui/forms.js -- says what the thing IS. This one says how
   it gets here, and they are deliberately separate menus because they are
   separate choices: any opening can deliver any shape, and pairing them into
   one list of forty entries would be a list nobody reads.

   An opening is four numbers and no code, which is the whole reason this file
   is short. The birth in ui/scene.js was already written as "grains wait
   somewhere, then travel to where they belong" -- every opening here is a
   different answer to WHERE THEY WAIT and WHETHER THEY CIRCLE while waiting.
   Nothing else had to be invented:

     wait how far out the grains hold, in ball radii. 0.06 is a point of
             light in the middle; 1.0 is a cloud the size of the ball; 3.0 is
             off the edge of the picture.
     orbit 0 they hold still and come straight in, 1 they circle while they
             wait -- the difference between a collapse and a swarm.
     drop how far under the sand the whole thing starts, in world units.
     whole the ball is complete from the first frame and only rises. For the
             one opening that is not an assembly at all.
     from where on its own clock this opening starts. The swarm is cut in
             half and keeps its back end, which is a property
             of that opening, not of the machinery.

             And every other one is cut too now, at 0.55, because they took
             too long at the start: the first half
             second of a run that begins at zero is a handful of grains on an
             empty screen, and the queue exponent in ui/scene.js was raised in
             the same pass for the same reason. Between the two, what plays is
             about three and a half seconds of arriving instead of five of
             waiting.
     riseFor how long the rise out of the sand takes, when an opening is one.
     riseAt when on its clock the rise starts (0.15 if left out).
     ease 'machine' rises at one speed between a short start and a brake;
             left out, it is the fifth-power settle. See ui/scene.js.
     land where the landing begins, as a fraction of the gathering (0.5 if
             left out). Before it the grains hold at `wait`. For the two that
             circle that hold is the show; for the two that do not it was a
             frozen second, so theirs starts on the first frame.

   Picking one plays it. That is not a courtesy: an opening runs for a second
   and a half, once, on load -- a menu of them that did not replay would be a
   menu of names. */

export const OPENINGS = [
  {
    id: 'swarm',
    label: t('openings.swarm'),
    /* The one that has been there. Grains arrive a few at a time, circle at
       about the size of the ball they are going to be, and land over the last
       half of it. Cut in two, keeping the back end. */
    wait: 1.0, orbit: 1, drop: 3.3, from: 1.125,
  },
  {
    id: 'bloom',
    label: t('openings.bloom'),
    /* Out of one point. Everything starts inside the middle and opens
       outwards, so the first frame is a single spark and the last is the
       whole ball -- the same trick a firework does, and it works for the same
       reason: the eye is given something to watch before there is anything
       to see. */
    /* It used to sit as a still spark for about a second before opening.
       Now there is no pause, straight from small to big. `land` is the gathering's
       value at `from` ((0.55 - 0.25) / 2), so it grows from the first frame.
       Not a later `from`: that would start with a third of the grains packed
       into one point, which is the white disc this file was built to avoid. */
    wait: 0.06, orbit: 0, drop: 0, from: 0.55, land: 0.15,
  },
  {
    id: 'fall',
    label: t('openings.collapse'),
    /* From outside the frame, inwards, all at once. Three radii out is past
       the edge of the picture at this camera, so the grains come from off
       screen rather than from a cloud you were already looking at. The one
       that reads as gravity. */
    /* It used to hold as a large still cloud for a second and a half before
       falling in. Now it is straight and quick. `from` 1.25 is the moment the
       gathering reaches 0.5, where the landing begins, so the first frame is
       already falling and the whole thing is about a second. A later start is
       safe here and not for bloom: these grains are spread over three radii,
       so a third of them at once is a cloud, not a white disc. */
    wait: 3.0, orbit: 0, drop: 0, from: 1.25,
  },
  {
    id: 'spiral',
    label: t('openings.spiral'),
    /* Wide and turning, then in. The swarm's circling at more than twice the
       radius, so what you see first is a ring of dust around an empty middle
       -- and then it closes. */
    wait: 2.2, orbit: 1, drop: 0, from: 0.55,
  },
  {
    id: 'rise',
    label: t('openings.rise'),
    /* No assembly at all: the ball is already whole, under the sand, and it
       comes up. The oldest of these and still the calmest -- and the only one
       that uses the ground, which is why it is worth keeping next to four
       that ignore it. */
    /* Twice the room, and a fifth-power ease rather than a cubic -- see the
       note in ui/scene.js. It was not flowing at all,
       very stiff: a short window with a cubic in it is a shove followed by
       a crawl. This is one long settle. */
    /* Halved, the settle became a quarter-second shove,
       quick and unnatural. Trying it mechanical: one speed up the middle,
       braking at the top, from the first frame (riseAt 0 -- the old 0.15 was a
       pause spent invisible under the sand). */
    wait: 1.0, orbit: 0, drop: 3.6, whole: true, from: 0, riseFor: 1.20,
    riseAt: 0, ease: 'machine',
  },
  {
    id: 'emerge',
    label: t('openings.dawn'),
    /* Another idea for the rise, beside it so the two can be compared:
       come up small, and be big by the top. The seed of bloom on the
       path of rise -- the grains arrive out of one point while the whole thing
       climbs, so it is growing and rising at once. Grown, not scaled: scaling
       a whole ball down packs every grain into a few pixels and the light
       adds up to a white disc. Same mechanical climb as rise, so the only
       difference between the two on screen is the growing. About two seconds:
       up in 1.2, whole by 2. */
    wait: 0.06, orbit: 0, drop: 3.6, from: 0.25, land: 0,
    riseAt: 0.25, riseFor: 1.20, ease: 'machine',
  },
  {
    id: 'none',
    label: t('openings.none'),
    /* Already there.

       A real option and not a joke: an opening is the most skippable thing in
       a program, this one runs on every launch of a panel that gets launched
       many times a day, and the person it runs for is the person who wrote it.
       Reduced motion has always taken this path; this is the same thing,
       chosen rather than detected. */
    wait: 1.0, orbit: 0, drop: 0, whole: true, from: 99,
  },
]

export function openingById(id) {
  return OPENINGS.find((opening) => opening.id === id) || OPENINGS[0]
}
