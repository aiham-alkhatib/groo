import { t } from './i18n.js'

/* What the ball does while the minion is thinking.

   This is the loading animation: not how the panel opens, but what happens in the seconds
   between asking something and being answered. That is the animation anybody
   using this actually watches -- an opening runs once on a launch, and this
   runs on every single turn.

   Each entry is a mode number the shader switches on, plus what the state
   should look like while it runs:

     mode which deformation the vertex shader applies
     scale how big the ball is while it thinks
     opacity how bright, and this is not decoration -- see below

   Opacity is per mode because these do very different things to DENSITY, and
   the material adds light rather than covering it. Threads take fourteen
   thousand grains and pack them into five ropes: the same brightness that is
   right for a ball blows out to white in a rope, which is why the threads run
   at 0.42 and the modes that keep the grains spread run near double that.
   The number is a consequence of the shape, not a taste.

   Nothing here is a new state. `thinking` already existed, already eased in
   and out through uSwirl, and the panel already knew when to ask for it. This
   only changes what the state looks like. */

export const THINKING = [
  {
    id: 'threads',
    label: t('thinking.threads'),
    mode: 0,
    scale: 0.94,
    opacity: 0.42,
    /* The one that was there. Each grain takes one of five ropes from its
       seed and a place along it, and the ropes twist.

       It exists because of a measurement: the first attempt at "thinking" just
       turned the ball faster, and between two frames the surface moved LESS
       than the idle breath does. An evenly spread ball of points has no
       features, so rotating it shows nothing -- every grain lands where
       another one just was. Rotation is only visible on structure. So the
       state makes structure, and then turns it. */
  },
  {
    id: 'pulse',
    label: t('thinking.pulse'),
    mode: 1,
    scale: 0.98,
    opacity: 0.80,
    /* A held breath, faster and deeper than the idle one. The quietest of
       these by a distance: nothing travels and nothing changes shape, the ball
       just breathes like something concentrating. */
  },
  {
    id: 'whirl',
    label: t('thinking.swirl'),
    mode: 2,
    scale: 0.96,
    opacity: 0.72,
    /* It spins up, and flattens as it does.

       Spin alone is invisible on an even ball -- see the note on threads. What
       makes this readable is that it also goes oblate: fast rotation flattens
       a fluid body at the poles, which is true of the Earth and true of every
       spinning drop, and it is a change of SHAPE, which is a thing the eye can
       track. */
  },
  {
    id: 'scatter',
    label: t('thinking.unravel'),
    mode: 3,
    scale: 1.0,
    opacity: 0.70,
    /* It comes apart and gathers again, each grain on its own clock.

       The most literal of them: something taken to pieces and put back
       together, over and over, which is what looking for an answer is. Per
       grain rather than as one wave, so it is a thing loosening rather than a
       thing pulsing. */
  },
  {
    id: 'ripple',
    label: t('thinking.wave'),
    mode: 4,
    scale: 1.0,
    opacity: 0.78,
    /* Waves crossing the surface, going nowhere.

       Deliberately the same machinery the speaking state uses, at a third of
       the amplitude and half the speed: while it thinks it is already forming
       what it is about to say, and the panel says that by using the same
       motion, quieter. The one entry here that means something rather than
       only looking like something. */
  },
]

export function thinkingById(id) {
  return THINKING.find((think) => think.id === id) || THINKING[0]
}
