import { t } from './i18n.js'

/* The shapes the ball can be.

   One file, because this is a menu: the panel offers the user a list to pick from,
   so the list has to be a list somewhere. Everything here answers one question
   -- where do the fourteen thousand grains go -- and answers it in the same
   shape, so a new form is a new entry and nothing else moves.

   Two kinds of form live here, and the difference is not cosmetic:

     * where the grains ARE, which is `place` filling the position buffer once,
       on a switch. Rings, cage, cells, nebula, atom.
     * how the grains MOVE, which cannot be a buffer because it changes every
       frame. Those are numbers handed to the shader -- `spin`, `shear`,
       `kepler`, `tilt` -- where the work is per vertex per frame.

   A form can set both, and several do nothing but hand the shader a number.
   Nothing here draws, imports, or knows about three.js: it writes floats into
   an array it is given. That is what makes the set testable and what keeps
   ui/scene.js from growing a second personality.

   `place` gets the array and the count. Every one of them writes exactly
   `count * 3` floats to a unit-ish radius, and scene.js scales from there. */

/* The even sphere every form starts from, or deliberately does not.

   Fibonacci: even steps in y and the golden angle around. Random spherical
   angles bunch at the poles and leave two bald spots, which is why this is
   here rather than two calls to Math.random. */
function evenly(i, count) {
  const y = 1 - (i / (count - 1)) * 2
  return { y, radius: Math.sqrt(Math.max(0, 1 - y * y)), theta: i * 2.399963 }
}

export const FORMS = [
  {
    id: 'dust',
    label: t('forms.dust'),
    /* The lattice, broken on purpose.

       An even lattice is a pattern, and on screen the pattern beats against
       the pixels and comes out as woven cloth -- which reads as a flat
       surface. So the coverage stays and the alignment goes: about a cell of
       jitter in y, half a cell around, and a shell with a tenth of a radius of
       thickness so there is something behind the surface. */
    place(positions, count) {
      const cell = 2 / count
      for (let i = 0; i < count; i++) {
        const at = evenly(i, count)
        const y = Math.min(1, Math.max(-1, at.y + (Math.random() - 0.5) * cell * 2.0))
        const radius = Math.sqrt(Math.max(0, 1 - y * y))
        const theta = at.theta + (Math.random() - 0.5) * 1.2
        const shell = 1 - Math.random() * Math.random() * 0.10
        positions[i * 3] = Math.cos(theta) * radius * shell
        positions[i * 3 + 1] = y * shell
        positions[i * 3 + 2] = Math.sin(theta) * radius * shell
      }
    },
  },

  {
    id: 'lattice',
    label: t('forms.ordered'),
    /* The Fibonacci sphere, untouched. The shape this started as.

       Every grain exactly where the lattice puts it: even steps in y, the
       golden angle around, all of them at radius 1. No jitter, no thickness --
       which is the whole of the difference between this and `dust` above.

       It was replaced rather than kept, and the reason is worth having written
       down next to it, because it is a property of the lattice and not a bug
       that can be fixed: an even lattice is a PATTERN, and a pattern at about
       the spacing of a pixel beats against the pixel grid and comes out as
       moire -- woven cloth, which the eye reads as one flat surface. That is
       why the ball looked flat.

       So this is not the old ball restored. It is the old PLACEMENT, drawn by
       today's shader: the silhouette crowding is still corrected and the rim
       is still an outline rather than the brightest thing on the ball, because
       those were separate decisions and they were not the ones the user asked to
       undo. The weave is here; the coin is not.

       Kept in the menu because order is a language and not only a mistake --
       and because a thing you can switch back to is the only honest way to
       compare it with what replaced it. */
    place(positions, count) {
      for (let i = 0; i < count; i++) {
        const at = evenly(i, count)
        positions[i * 3] = Math.cos(at.theta) * at.radius
        positions[i * 3 + 1] = at.y
        positions[i * 3 + 2] = Math.sin(at.theta) * at.radius
      }
    },
  },

  {
    id: 'rings',
    label: t('forms.rings'),
    /* Latitude rings.

       The even y is kept and then snapped to one of the levels. Snapping
       rather than dealing out an equal number of grains per ring is what keeps
       the poles from packing: the count in each ring still follows the area
       that ring has, so the top and bottom stay sparse the way they should.

       Sixteen levels, not the forty the first draft had. At forty the rings
       are closer together than the grains are wide and the whole thing goes
       back to being a texture -- the number has to be small enough that the
       gaps between rings are part of the picture. */
    place(positions, count) {
      const LEVELS = 8                       // 17 rings, pole to pole
      for (let i = 0; i < count; i++) {
        const at = evenly(i, count)
        // Snapped, then given the ring a little thickness so it reads as a
        // drawn line rather than as a wire.
        const y = Math.round(at.y * LEVELS) / LEVELS + (Math.random() - 0.5) * 0.014
        const radius = Math.sqrt(Math.max(0, 1 - y * y))
        const theta = at.theta + (Math.random() - 0.5) * 1.2
        const shell = 1 - Math.random() * Math.random() * 0.06
        positions[i * 3] = Math.cos(theta) * radius * shell
        positions[i * 3 + 1] = y * shell
        positions[i * 3 + 2] = Math.sin(theta) * radius * shell
      }
    },
  },

  {
    id: 'cage',
    label: t('forms.cage'),
    /* Meridians and parallels.

       Three grains in five go on a meridian and two on a parallel: the up-down
       lines run pole to pole and the rings do not, so the longer lines need
       the larger share to come out drawn at the same weight. */
    place(positions, count) {
      const MERIDIANS = 14, PARALLELS = 9
      for (let i = 0; i < count; i++) {
        let x, y, z
        if (i % 5 < 3) {
          const lon = (Math.floor(i / 5) % MERIDIANS) * (Math.PI * 2 / MERIDIANS)
                    + (Math.random() - 0.5) * 0.03
          const down = Math.random() * Math.PI
          y = Math.cos(down)
          const r = Math.sin(down)
          x = Math.cos(lon) * r
          z = Math.sin(lon) * r
        } else {
          const k = Math.floor(i / 5) % PARALLELS
          y = -1 + 2 * (k + 1) / (PARALLELS + 1) + (Math.random() - 0.5) * 0.012
          const r = Math.sqrt(Math.max(0, 1 - y * y))
          const lon = Math.random() * Math.PI * 2
          x = Math.cos(lon) * r
          z = Math.sin(lon) * r
        }
        const shell = 1 - Math.random() * Math.random() * 0.05
        positions[i * 3] = x * shell
        positions[i * 3 + 1] = y * shell
        positions[i * 3 + 2] = z * shell
      }
    },
  },

  {
    id: 'cells',
    label: t('forms.cells'),
    /* Voronoi cells.

       Every grain is pulled most of the way towards the nearest of a hundred
       and fifty centres, so even coverage collapses into clumps with gaps
       between them. The centres are themselves scattered rather than laid out
       evenly: on a Fibonacci lattice the cells came out in tidy rows, which is
       a pattern of clumps and reads as printed. */
    place(positions, count) {
      const SEEDS = 150
      const centres = []
      for (let s = 0; s < SEEDS; s++) {
        const at = evenly(s, SEEDS)
        const y = Math.min(1, Math.max(-1, at.y + (Math.random() - 0.5) * 0.16))
        const radius = Math.sqrt(Math.max(0, 1 - y * y))
        const theta = at.theta + (Math.random() - 0.5) * 1.4
        centres.push([Math.cos(theta) * radius, y, Math.sin(theta) * radius])
      }
      const cell = 2 / count
      for (let i = 0; i < count; i++) {
        const at = evenly(i, count)
        const y = Math.min(1, Math.max(-1, at.y + (Math.random() - 0.5) * cell * 2.0))
        const radius = Math.sqrt(Math.max(0, 1 - y * y))
        const theta = at.theta + (Math.random() - 0.5) * 1.2
        let px = Math.cos(theta) * radius, py = y, pz = Math.sin(theta) * radius
        // Nearest centre by dot product: on a unit sphere the largest dot is
        // the shortest arc, and it costs no square roots.
        let best = 0, bestDot = -2
        for (let s = 0; s < SEEDS; s++) {
          const d = px * centres[s][0] + py * centres[s][1] + pz * centres[s][2]
          if (d > bestDot) { bestDot = d; best = s }
        }
        const pull = 0.62
        px += (centres[best][0] - px) * pull
        py += (centres[best][1] - py) * pull
        pz += (centres[best][2] - pz) * pull
        const len = Math.hypot(px, py, pz) || 1
        const shell = (1 - Math.random() * Math.random() * 0.08) / len
        positions[i * 3] = px * shell
        positions[i * 3 + 1] = py * shell
        positions[i * 3 + 2] = pz * shell
      }
    },
  },

  {
    id: 'atom',
    label: t('forms.atom'),
    // The assembly does not turn. Only the grains in the orbits move, and they
    // move ALONG their orbit -- see the aRing branch in ui/scene.js.
    spin: 0,
    crowd: 0.6,
    edge: 0.08,
    /* A nucleus, and four orbits with something running round each of them.

       The orbits should not go round it as one piece, which is what happens when
       the rings are points in a buffer and the whole
       object is spun, nucleus and all, like a wheel. Nothing orbits in
       that picture -- it is a model on a turntable.

       So the ring grains are marked, and the shader carries each one round its
       own tipped circle. The nucleus stays put, the four planes stay put, and
       what moves is what is supposed to move. The outer rings run slower than
       the inner ones, because everything bound to a centre does. */
    place(positions, count, rings) {
      const TAU = Math.PI * 2
      for (let i = 0; i < count; i++) {
        if (i % 20 < 9) {
          // The nucleus: a small dense ball, evenly through its volume.
          const ny = 1 - Math.random() * 2
          const nr = Math.sqrt(Math.max(0, 1 - ny * ny))
          const na = Math.random() * TAU
          const deep = Math.cbrt(Math.random()) * 0.32
          positions[i * 3] = Math.cos(na) * nr * deep
          positions[i * 3 + 1] = ny * deep
          positions[i * 3 + 2] = Math.sin(na) * nr * deep
        } else {
          /* On an orbit. The position written here is never drawn -- the
             shader replaces it from aRing, the seed and the clock -- but it is
             written anyway, and close to where the grain will be, because the
             birth reads the buffer to decide where each grain comes in from. */
          const which = i % 4
          rings[i] = which + 1
          const a = Math.random() * TAU
          const lean = 0.34 + which * 0.62
          const r = 0.86
          const cx = Math.cos(a) * r, cz = Math.sin(a) * r
          positions[i * 3] = cx
          positions[i * 3 + 1] = -cz * Math.sin(lean)
          positions[i * 3 + 2] = cz * Math.cos(lean)
        }
      }
    },
  },

  {
    id: 'nebula',
    label: t('forms.nebula'),
    /* No surface at all.

       Through the volume rather than on a shell -- cbrt spreads them evenly
       through the ball -- and the second draw pulls a tail of them out past
       where the old surface was, so there is no radius at which the thing
       stops. It is the one form with no silhouette, which is its whole point
       and also its cost: see `edge` in scene.js, which this switches off. */
    edge: 0,
    place(positions, count) {
      for (let i = 0; i < count; i++) {
        const at = evenly(i, count)
        const theta = at.theta + Math.random() * Math.PI * 2
        const shell = Math.cbrt(Math.random()) * (0.75 + Math.random() * 0.55)
        positions[i * 3] = Math.cos(theta) * at.radius * shell
        positions[i * 3 + 1] = at.y * shell
        positions[i * 3 + 2] = Math.sin(theta) * at.radius * shell
      }
    },
  },

  {
    id: 'vortex',
    label: t('forms.vortex'),
    /* Bands, and a shear that pulls them apart.

       Differential rotation is invisible on a featureless ball: every grain
       lands where another one just was, so nothing appears to move. The belts
       are therefore not decoration on this form, they are the half of it you
       can see -- which is why `shear` and `belt` are one entry and not two. */
    shear: 1,
    belt: 1,
  },

  /* ---- and five that are not balls ------------------------------------

     Everything above answers "what is the surface of the ball made of". These
     answer a different question, and they are in the same list because the ball
     is not meant to be the boundary of the idea: a thing in the
     middle of a valley of dust, made of the same dust, that you can switch to
     while looking at it.

     They lean on the four knobs the shader grew for them -- `spin`, `kepler`,
     `tilt` and `crowd` -- rather than on new code per form. A disc is a disc
     whether it is an accretion disc or a galaxy; what differs is where the
     grains go, which is what a form is for. */

  {
    id: 'blackhole',
    label: t('forms.black-hole'),
    // A disc is not a shell: lit flat, and with no silhouette to draw.
    crowd: 0,
    edge: 0,
    kepler: 1,
    // Nearly edge-on. The first version was at 0.34 and the
    // result looked like a cap -- see below; the tilt is half of why.
    tilt: 0.17,
    /* And the disc is lit by its own speed.

       This is the cue the first two attempts were missing, and it is the one
       that makes the picture unmistakable rather than merely correct: an
       accretion disc is not evenly bright. The side turning towards you is
       beamed -- brighter by a large factor, because the matter is moving at a
       serious fraction of the speed of light and its light is thrown forward.
       Every real image and every honest render of one is lopsided, and a
       symmetrical ring of dust is the thing that looks like a model of a black
       hole rather than a black hole. See uBeam in ui/scene.js. */
    beam: 1,
    spin: 0,
    plane: 1,
    /* An accretion disc, a photon ring, and nothing at all in the middle.

       The hole is the one part of this that cannot be drawn: it is where no
       grain is put. Everything that makes it read as a hole is around it --
       the sharp inner edge of the disc, the bright thin ring at the last orbit
       light can hold, and the arcs of the far side of the disc lifted clear of
       the shadow, which is the thing gravity does to light and the single most
       recognisable image in the whole of astrophysics.

       The arcs are drawn rather than derived. Bending the light properly means
       tracing null geodesics per grain per frame; the picture that comes out
       of doing it is the picture below, and one is a week of shader nobody can
       read while the other is two half-circles.

       WHY THE FIRST ONE WAS A CAP, AND WHAT ACTUALLY FIXES IT

       It looked like a hat sitting on the disc, and that was a fair reading of
       what was there. Three things made it:

         * the disc was tilted 0.34, so on screen it was a band nearly half a
           radius deep -- and the arch, which only reached 0.62 of a radius,
           barely cleared it. An arch that does not clear the thing it arches
           over is a bump on top of it.
         * there was only an upper arc. The real image is symmetrical: the far
           side of the disc appears BOTH above and below the shadow, because
           light from behind is bent round either way. One arc is a hat; two
           are a ring standing on edge, which is what it is.
         * the arch was thin in z but wide in x, so its ends buried themselves
           in the disc while its middle stuck out. It now stands clear along
           its whole length.

       So: flatter disc, taller arcs, and both of them. */
    place(positions, count) {
      const TAU = Math.PI * 2
      for (let i = 0; i < count; i++) {
        const roll = i % 100
        let x, y, z
        if (roll < 12) {
          // The photon ring: thin, tight, and the brightest thing here because
          // a twelfth of the grains are inside two hundredths of a radius.
          const a = Math.random() * TAU
          const r = 0.47 + (Math.random() - 0.5) * 0.022
          x = Math.cos(a) * r
          z = Math.sin(a) * r
          y = (Math.random() - 0.5) * 0.02
        } else if (roll < 34) {
          /* The far side of the disc, lensed clear of the shadow -- above it
             and below it.

             THIN. That is the whole correction from the second attempt, which
             spread these over half a radius of depth and came out as two
             columns standing on the disc rather than as arcs around a hole.
             The lensed image of the far side is not a slab of disc pasted
             above the middle: it is a narrow band that hugs the shadow, just
             outside the photon ring, because that is where light bent round
             the back can escape. Narrow is not a simplification of the physics
             here -- it IS the physics, and it is also the only thing that
             reads. */
          const up = roll % 2 ? 1 : -1
          const a = Math.random() * Math.PI
          // Starting AT the photon ring rather than clear of it: the dark
          // middle should be the shadow and nothing else, and a gap between
          // the ring and the arcs makes the hole look bigger than the ring
          // that is supposed to be its edge.
          const r = 0.49 + Math.pow(Math.random(), 0.7) * 0.15
          x = Math.cos(a) * r
          y = up * Math.sin(a) * r
          z = (Math.random() - 0.5) * 0.04
        } else {
          // The disc itself: a hard inner edge, thinning outwards, and a
          // little thicker the further out it gets.
          const a = Math.random() * TAU
          const r = 0.52 + Math.pow(Math.random(), 0.75) * 0.62
          x = Math.cos(a) * r
          z = Math.sin(a) * r
          y = (Math.random() - 0.5) * 0.035 * (0.6 + r)
        }
        positions[i * 3] = x
        positions[i * 3 + 1] = y
        positions[i * 3 + 2] = z
      }
    },
  },

  {
    id: 'galaxy',
    label: t('forms.galaxy'),
    crowd: 0,
    edge: 0,
    plane: 1,
    starfield: 1,
    /* Face on, and copied from a photograph rather than described.

       It follows a reference photograph closely: the colours, the
       brightness of the points, the middle, every detail. Four things in that
       picture do the work, and none of them is the spiral itself:

         * IT IS FACE ON. The two rounds before this leaned it over -- first
           because a diagram is drawn from above, then to match
           Saturn. The photograph settles it: you are looking straight down the
           axis, so the tilt is a quarter turn and the arms are circles, not
           ellipses.
         * THE MIDDLE IS BLOWN OUT. Not a bright dot -- a white core with no
           edge, where the individual stars stop being individual. That is what
           a crowded old bulge looks like through any lens, and it is the first
           thing the eye finds.
         * THE STARS ARE NOT ONE SIZE. Most are pinpoints. A few dozen are
           bright enough to carry a halo the size of a fingernail, and those
           are what make it read as depth rather than as a texture. The sizes
           written here are the picture; see uStars in ui/scene.js for how a
           big one is drawn.
         * BLUE-WHITE, WITH ORANGE SCATTERED THROUGH IT. Young hot stars line
           the arms; the older cooler ones are a minority everywhere. Get the
           ratio wrong in either direction and it stops being a galaxy: all
           blue is a snowstorm, half orange is a bonfire.

       And the black is not empty. The reference has faint stars all over the
       frame, well outside the disc -- foreground of our own galaxy. Without
       them the spiral floats on a flat card. */
    /* REDRAWN AND WHY.

       What was wrong with the version above: every point one colour, all of it too
       bright, so big the shape never fits in the window, and rings of stars
       around the outside. All four were true and all four had one cause each:

         * ONE COLOUR. A coin per grain picked blue or orange evenly all over,
           and then the hot middle -- a third of the disc wide -- and a heavy
           halo on every star summed the arms to white. A galaxy's colour is
           WHERE a star is: gold in the bulge (old stars), blue along the arms
           (young ones), pink knots on the arms (hydrogen lit by newborn
           stars), pale gold in the old disc between. So `place` writes each
           star's colour into `tints`, and the halo and the white core were cut
           down in ui/scene.js until those colours survive the adding.
         * TOO BRIGHT. Sizes up to seven with a strong halo. Now most stars are
           pinpoints and only a few blue giants carry any glow.
         * TOO BIG. The arms ran to 1.54 of the ball and the sky to 3.0. The
           disc now ends inside 0.95 -- the ball's own size, so it fits where
           the ball fits.
         * RINGS. The "sky" was an annulus from 1.5 to 3.0, which from above is
           exactly a ring. Gone; the few stars outside the arms are a faint
           disc that thins out, not a band.

       What the references agree on, and what this is built from: a
       logarithmic spiral at a pitch of about 14 degrees; stars scattered
       across each arm, tight on the backbone and loose away from it; dark dust
       lanes on the inner edge of the arms, drawn here as an absence because
       additive light cannot darken; star-forming knots strung along the arms;
       and an exponential disc, bright in the middle and fading out with no
       edge. */
    tilt: 1.48,
    spin: 1.5,
    palette: {
      // `light` young blue stars on the arms, `warm` the old gold of the bulge
      // and the disc, `cool` -- which a sky used to leave unused -- is the
      // pink of the star-forming knots.
      light: '#9dbcff',
      warm: '#ffc878',
      cool: '#ff6fa8',
    },
    place(positions, count, rings, sizes, tints) {
      const TAU = Math.PI * 2
      // Four, not two. At two the disc read as a
      // letter S; four is the common count for a grand-design spiral.
      const ARMS = 4
      const R0 = 0.16          // where the arms leave the bulge
      const EDGE = 0.95        // nothing past this: the ball's own size
      const PITCH = 3.0        // 1 / tan(18 degrees): 14 wound it into a coil at this size
      const wind = (r) => Math.log(Math.max(r, R0) / R0) * PITCH
      // Across the arm: a tent rather than a flat band, so the backbone is
      // dense and the sides fray.
      const across = () => (Math.random() + Math.random() - 1)
      // A fixed pseudo-random for the knots, so they sit in the same places
      // on every build rather than wherever Math.random falls.
      const hash = (n) => { const s = Math.sin(n * 12.9898) * 43758.5453; return s - Math.floor(s) }
      const KNOTS = 34

      for (let i = 0; i < count; i++) {
        const roll = i % 100
        let r, a, y, tint, size

        if (roll < 7) {
          // The bulge: old, gold, crowded towards the middle.
          r = Math.pow(Math.random(), 1.7) * 0.24
          a = Math.random() * TAU
          y = (Math.random() - 0.5) * 0.08 * (1 - r / 0.24)
          tint = 0.85 + Math.random() * 0.15
          size = 0.45 + Math.pow(Math.random(), 3) * 1.5
        } else if (roll < 10) {
          // Star-forming knots on the arms: small pink clumps.
          const k = Math.floor(Math.random() * KNOTS)
          const kr = 0.26 + hash(k + 1) * 0.62
          const ka = (k % ARMS) * (TAU / ARMS) + wind(kr) + (hash(k + 50) - 0.5) * 0.12
          const spread = 0.018 + kr * 0.012
          const kx = Math.cos(ka) * kr + across() * spread
          const kz = Math.sin(ka) * kr + across() * spread
          r = Math.hypot(kx, kz)
          a = Math.atan2(kz, kx)
          y = (Math.random() - 0.5) * 0.02
          tint = 2
          size = 0.55 + Math.pow(Math.random(), 3) * 1.6
        } else if (roll < 42) {
          // The arms: young and blue, a few brighter giants among them.
          r = R0 + Math.pow(Math.random(), 0.85) * (EDGE - R0)
          const arm = (i % ARMS) * (TAU / ARMS)
          // Pushed towards the outer edge of the arm: the inner edge is where
          // the dust lane is.
          // Wide and ragged: the first pass at 0.10 + r * 0.20 drew a wire.
          a = arm + wind(r) + across() * (0.15 + r * 0.21) + 0.06
          r *= 1 + across() * 0.07
          y = (Math.random() - 0.5) * 0.03
          tint = Math.random() < 0.12 ? 0.45 : Math.random() * 0.2
          size = 0.55 + Math.pow(Math.random(), 6) * 2.6
        } else {
          /* The old disc: an exponential fall-off, so it has a bright middle
             and no edge. Denser near the arms and thin in the dust lanes. */
          let tries = 0
          do {
            r = Math.min(EDGE, -Math.log(1 - Math.random() * 0.96) * 0.26)
            a = Math.random() * TAU
            if (r < R0) break
            // How far round from the nearest arm's backbone: 0 on it, up to
            // half the gap between arms either side.
            const period = TAU / ARMS
            let off = (((a - wind(r)) % period) + period) % period
            if (off > period / 2) off -= period
            // The lane hugs the side of the arm the stars were not pushed to.
            const lane = off > -0.26 && off < -0.09
            const keep = lane ? 0.15 : 0.4 + 0.6 * Math.exp(-off * off * 3)
            if (Math.random() < keep) break
          } while (++tries < 8)
          y = (Math.random() - 0.5) * 0.05 * (1 - r)
          // White: the scattered stars between the
          // arms were a gold haze that muddied the bulge's own gold.
          tint = 3
          size = 0.5 + Math.pow(Math.random(), 5) * 1.3
        }

        positions[i * 3] = Math.cos(a) * r
        positions[i * 3 + 1] = y
        positions[i * 3 + 2] = Math.sin(a) * r
        sizes[i] = size
        tints[i] = tint
      }
    },
  },

  {
    id: 'saturn',
    label: t('forms.saturn'),
    tilt: 0.40,
    plane: 1,
    // Half a shell: the planet wants the round shading and the rings do not,
    // and one number has to serve both. Half is the honest compromise and it
    // costs the rings very little -- they are thin enough that the dimming
    // reads as the far side passing behind the planet, which it is.
    crowd: 0.5,
    edge: 0.10,
    /* A planet with a ring system, and a gap in it.

       The gap is the point. A ring with an even spread of dust reads as a
       painted hoop; the moment there is a division in it, it reads as
       something orbiting -- because a gap in a ring is a thing only orbits can
       make, and everybody has seen this particular one. */
    place(positions, count) {
      const TAU = Math.PI * 2
      for (let i = 0; i < count; i++) {
        let x, y, z
        if (i % 5 < 2) {
          // The planet, a plain even shell.
          const uy = 1 - (((i * 5) % count) / count) * 2
          const ur = Math.sqrt(Math.max(0, 1 - uy * uy))
          const ua = i * 2.399963 + (Math.random() - 0.5) * 1.2
          const shell = 0.62 * (1 - Math.random() * Math.random() * 0.08)
          x = Math.cos(ua) * ur * shell
          y = uy * shell
          z = Math.sin(ua) * ur * shell
        } else {
          const a = Math.random() * TAU
          // Two bands with a division between them, and a thin outer one.
          const pick = Math.random()
          const r = pick < 0.45 ? 0.82 + Math.random() * 0.24
                  : pick < 0.92 ? 1.16 + Math.random() * 0.30
                                : 1.52 + Math.random() * 0.06
          x = Math.cos(a) * r
          z = Math.sin(a) * r
          y = (Math.random() - 0.5) * 0.015
        }
        positions[i * 3] = x
        positions[i * 3 + 1] = y
        positions[i * 3 + 2] = z
      }
    },
  },

  {
    id: 'pulsar',
    label: t('forms.pulsar'),
    crowd: 0,
    edge: 0,
    /* A small star, its field, and two beams.

       The field lines are the real dipole: r = L sin(theta) squared, the shape
       every iron filing round a magnet has ever drawn. Several shells of them
       at different L, so the field has depth rather than being one loop.

       The beams come out of the poles and not out of the field's axis by
       accident -- that is the whole of what a pulsar is. They are narrow, they
       thin as they go, and they stop short of the sand: below about a radius
       and a half the fragment shader cuts anything under the floor, and a beam
       sliced flat by the ground reads as a bug rather than as a beam. */
    place(positions, count) {
      const TAU = Math.PI * 2
      const SHELLS = [0.45, 0.72, 1.0, 1.25]
      for (let i = 0; i < count; i++) {
        let x, y, z
        if (i % 100 < 18) {
          // The star.
          const uy = 1 - Math.random() * 2
          const ur = Math.sqrt(Math.max(0, 1 - uy * uy))
          const ua = Math.random() * TAU
          const deep = Math.cbrt(Math.random()) * 0.22
          x = Math.cos(ua) * ur * deep
          y = uy * deep
          z = Math.sin(ua) * ur * deep
        } else if (i % 100 < 42) {
          // The beams, one up and one down, narrowing with distance.
          const up = i % 2 ? 1 : -1
          const along = Math.pow(Math.random(), 0.7) * 1.3
          const cone = (0.02 + along * 0.10) * Math.sqrt(Math.random())
          const a = Math.random() * TAU
          x = Math.cos(a) * cone
          z = Math.sin(a) * cone
          y = up * (0.18 + along)
        } else {
          // The field: a dipole line, on one of four shells.
          const L = SHELLS[i % SHELLS.length] * (1 + (Math.random() - 0.5) * 0.06)
          const theta = 0.18 + Math.random() * (Math.PI - 0.36)
          const r = L * Math.sin(theta) * Math.sin(theta) * 1.35
          const a = Math.random() * TAU
          const flat = r * Math.sin(theta)
          x = Math.cos(a) * flat
          z = Math.sin(a) * flat
          y = r * Math.cos(theta)
        }
        positions[i * 3] = x
        positions[i * 3 + 1] = y
        positions[i * 3 + 2] = z
      }
    },
  },
]

/* The form with this id, or the first one. Called with whatever was in
   localStorage, which is to say with anything at all. */
export function formById(id) {
  return FORMS.find((form) => form.id === id) || FORMS[0]
}
