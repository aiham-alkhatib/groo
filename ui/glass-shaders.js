import { t } from './i18n.js'

/* The liquid glass ball and its six backgrounds, ported from the backgrounds lab (final3.html).

   Generated once from the lab page and then owned here. The ball's code was identical in all six lab
   scenes, so it lives once (ORB); each background keeps only its own prelude and main. One change
   from the lab: the ray bound follows the ball's state (uBound) instead of its largest possible size.
   Shaders stay as the lab left them -- the look was chosen from that page -- except for what cut the cold
   compile on Intel/D3D from 35 s to about 2 s (measured): one variant per inside (INSIDE_KIND),
   the ball shaded once per pixel (a hit and its soft edge are one call with a weight), and a four-sample
   normal. The browser caches a compiled variant, so only a first use waits. */

export const COMMON = `#version 300 es
precision highp float;
uniform vec2 uRes; uniform float uTime; uniform vec3 uTint; uniform float uLevel;
uniform vec2 uNudge;   // panel: the ball leaning after the mouse, in world units -- the ball only, not the room
uniform float uAlone;  // panel: 1 draws the ball alone, on nothing -- the small one on the mic
uniform float uHalo;   // panel: alone, 1 draws the whole scene too wherever no panel is (uHoleA/B)
uniform vec4 uHoleA; uniform vec4 uHoleB;  // the panels, canvas px (x0, y0, x1, y1, y up): only the ball there
/* 1 leaves the ball ITSELF undrawn while keeping everything the room owes it -- its shadow, the
   light it spills, and its reflection in the floor. The small pass is drawn with this
   on, because the sharp pass draws the ball over it at the screen's own resolution anyway: marching
   it twice bought a low-resolution ball underneath one nobody ever sees. The shadow, the spill and
   the reflection are NOT this march -- the first two are arithmetic on the ball's centre, and the
   reflection is its own shorter march -- so all three survive and the room still knows the ball is
   in it. Measured on an Intel UHD laptop GPU: the ball was 17 ms of a 50 ms draw and the background only
   2.6, yet the resolution steering was walking the BACKGROUND down to 52% to pay for it. */
uniform float uOrbOff;
out vec4 fragColor;
#define PI 3.14159265
float hash1(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float hash3(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float noise3(vec3 x) {
  vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash3(i), hash3(i + vec3(1,0,0)), f.x), mix(hash3(i + vec3(0,1,0)), hash3(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(hash3(i + vec3(0,0,1)), hash3(i + vec3(1,0,1)), f.x), mix(hash3(i + vec3(0,1,1)), hash3(i + vec3(1,1,1)), f.x), f.y), f.z);
}
float fbm3(vec3 p) { float s = 0.0, a = 0.5; for (int i = 0; i < 5; i++) { s += a * noise3(p); p = p * 2.03 + 1.7; a *= 0.5; } return s; }
float noise2(vec2 p) { vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f);
  return mix(mix(hash1(i), hash1(i+vec2(1,0)), f.x), mix(hash1(i+vec2(0,1)), hash1(i+vec2(1,1)), f.x), f.y); }
float fbm2(vec2 p) { float s = 0.0, a = 0.5; for (int i = 0; i < 5; i++) { s += a * noise2(p); p = p * 2.02 + 3.1; a *= 0.5; } return s; }
float fbm3l(vec3 p) { float s = 0.0, a = 0.5; for (int i = 0; i < 3; i++) { s += a * noise3(p); p = p * 2.03 + 1.7; a *= 0.5; } return s / 0.875; }
float fbm2l(vec2 p) { float s = 0.0, a = 0.5; for (int i = 0; i < 3; i++) { s += a * noise2(p); p = p * 2.02 + 3.1; a *= 0.5; } return s / 0.875; }
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
vec3 camRay(vec2 uv, vec3 ro, vec3 ta, float zoom) {
  vec3 f = normalize(ta - ro), r = normalize(cross(vec3(0,1,0), f)), u = cross(f, r);
  return normalize(uv.x * r + uv.y * u + zoom * f);
}
float sphereHit(vec3 ro, vec3 rd, vec3 c, float r) {
  vec3 oc = ro - c; float b = dot(oc, rd), q = dot(oc, oc) - r * r, h = b * b - q;
  return h < 0.0 ? -1.0 : -b - sqrt(h);
}
vec3 stars(vec3 rd, float density) {
  vec3 p = rd * 180.0; vec3 i = floor(p); float h = hash3(i);
  float s = step(1.0 - density, h) * smoothstep(0.55, 0.0, length(fract(p) - 0.5));
  return vec3(s) * (0.4 + 0.6 * hash3(i + 7.0));
}
// the orb: plasma inside, a hot face, a coloured rim -- emissive, not lit
vec3 orbColour(vec3 n, vec3 rd, float t) {
  float facing = max(0.0, dot(n, -rd));
  float fres = pow(1.0 - facing, 3.0);
  vec3 q = n * 2.4 + vec3(0.0, t * 0.22, t * 0.05);
  float plasma = fbm3(q + 1.5 * fbm3(q * 1.6 - vec3(t * 0.15)));
  vec3 deep = uTint * 0.35;
  vec3 hot = mix(uTint * 3.0, vec3(2.6), 0.35);
  vec3 c = mix(deep, hot, smoothstep(0.38, 0.78, plasma)) * (0.45 + 0.9 * pow(facing, 1.4));
  c += mix(uTint * 2.4, vec3(1.8), 0.25) * fres * 1.2;
  return c * (1.0 + uLevel * 0.9);
}
// the halo around the orb, from how close a ray passes to its centre
vec3 orbHalo(vec3 ro, vec3 rd, vec3 c, float r) {
  vec3 oc = c - ro; float along = dot(oc, rd);
  if (along < 0.0) return vec3(0.0);
  float d = max(0.0, length(oc - rd * along) - r);
  return uTint * (0.8 + uLevel) * exp(-d * 3.6) * 0.32 + vec3(1.0) * 0.16 * exp(-d * 11.0);
}
vec3 tonemap(vec3 c) {
  c = (c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14);
  return pow(clamp(c, 0.0, 1.0), vec3(1.0 / 1.15));
}
/* The way out of every scene: the lines of banding that were still visible on the ball.

   The background stopped banding earlier -- ten bits in its own buffer, and half a level of noise
   in BLIT_FS when that buffer is blown up onto the canvas. The BALL went through neither: it is
   marched in the sharp pass, which writes straight to an 8-bit canvas. So the one place left where
   a smooth gradient is rounded off with nothing to break the step was the ball's own shading --
   its terminator and its halo are exactly the slow gradients that show it.

   Half a level of interleaved-gradient noise, added AFTER the tonemap, at the size the picture is
   shown: below that and the rounding still has a hard edge, above it and the picture is grainy.
   ograin further down is a different thing and does not replace this -- it is temporal, it is
   added BEFORE the tonemap, and the curve compresses it towards white exactly where the banding is. */
float ign8(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }
vec4 out8(vec3 col) { return vec4(tonemap(col) + (ign8(gl_FragCoord.xy) - 0.5) / 255.0, 1.0); }
// a studio to reflect: soft boxes tinted by the minion, a cool fill, a horizon line
vec3 studio(vec3 rd, float t) {
  vec3 c = vec3(0.004, 0.005, 0.009);
  vec3 k1 = normalize(vec3(-0.6, 0.62, 0.5)); vec3 k2 = normalize(vec3(0.85, 0.15, 0.35)); vec3 k3 = normalize(vec3(0.0, -0.75, 0.6));
  c += mix(uTint, vec3(1.0), 0.45) * 2.4 * smoothstep(0.80, 0.97, dot(rd, k1));
  c += uTint * 1.5 * smoothstep(0.88, 0.985, dot(rd, k2));
  c += vec3(0.45, 0.55, 1.0) * 0.45 * smoothstep(0.90, 0.99, dot(rd, k3));
  c += uTint * 0.12 * exp(-abs(rd.y + 0.05) * 10.0);
  c += stars(rd, 0.006);
  return c;
}
// out-of-focus lights behind the object
vec3 bokeh(vec2 uv, float t) {
  vec3 c = vec3(0.003, 0.004, 0.008);
  for (int i = 0; i < 14; i++) {
    float fi = float(i);
    vec2 pos = vec2(hash1(vec2(fi, 1.7)) * 2.4 - 1.2, hash1(vec2(fi, 5.3)) * 1.4 - 0.7);
    pos += 0.03 * vec2(sin(t * 0.2 + fi), cos(t * 0.17 + fi * 1.3));
    float r = 0.05 + 0.09 * hash1(vec2(fi, 8.1));
    float d = length(uv - pos);
    float disc = smoothstep(r, r * 0.85, d) * (0.6 + 0.4 * smoothstep(r * 0.6, r, d));
    vec3 tone = mix(uTint, vec3(0.5, 0.4, 1.0), hash1(vec2(fi, 2.2)) * 0.6);
    c += tone * disc * 0.05;
  }
  return c;
}
vec3 room(vec3 rd, float t) {
  vec3 c = mix(vec3(0.006, 0.007, 0.012), uTint * 0.22, smoothstep(-0.05, 0.25, rd.y) * smoothstep(0.9, 0.2, rd.y));
  c += mix(vec3(0.9), uTint * 1.5 + 0.3, 0.4) * smoothstep(0.55, 0.9, rd.y) * 0.9;
  c += vec3(0.02) * smoothstep(0.0, -0.4, rd.y);
  c += uTint * 0.9 * exp(-abs(rd.y) * 22.0);
  float strips = smoothstep(0.92, 1.0, abs(sin(atan(rd.z, rd.x) * 3.0))) * smoothstep(0.2, 0.5, rd.y);
  c += vec3(1.0) * strips * 1.2;
  return c;
}
vec3 thinFilm(float thickness) { return 0.5 + 0.5 * cos(6.2832 * (thickness * 2.2 + vec3(0.0, 0.33, 0.67))); }
// shared: the glass look that was liked, as one function
vec3 nightSky(vec3 rd, float t) {
  vec3 c = vec3(0.003, 0.004, 0.008);
  c += uTint * 0.10 * exp(-abs(rd.y) * 12.0);
  c += uTint * 0.025 * smoothstep(0.1, 0.6, rd.y) * fbm2(rd.xz * 2.5 + vec2(t * 0.01, 0.0));
  c += stars(rd, 0.012) * smoothstep(0.0, 0.25, rd.y);
  return c;
}
vec3 glassShade(vec3 rd, vec3 n, vec3 p, float t, vec3 inside) {
  float facing = max(0.0, dot(n, -rd));
  float fres = pow(1.0 - facing, 3.0);
  vec3 film = 0.5 + 0.5 * cos(6.2832 * (fres * 1.3 + vec3(0.0, 0.33, 0.67)));
  float swirl = fbm3l(p * 3.0 + vec3(0.0, t * 0.4, 0.0));
  vec3 core = mix(uTint * 0.2, uTint * 2.2 + 0.4, smoothstep(0.45, 0.8, swirl)) * pow(facing, 2.0) * (0.55 + uLevel);
  vec3 rr = reflect(rd, n);
  vec3 spec = vec3(1.0) * pow(max(0.0, dot(rr, normalize(vec3(-0.5, 0.7, 0.6)))), 60.0) * 2.5
            + vec3(1.0) * pow(max(0.0, dot(rr, normalize(vec3(0.7, -0.2, 0.7)))), 30.0) * 0.6;
  vec3 rim = mix(uTint * 1.8, film, 0.35) * fres;
  return inside + core + rim + spec + nightSky(rr, t) * fres * 2.5;
}
vec3 thinGlass(vec3 rd, vec3 n, float t) {
  float facing = abs(dot(n, rd));
  float fres = 0.04 + 0.96 * pow(1.0 - facing, 5.0);
  vec3 rr = reflect(rd, n);
  vec3 through = nightSky(refract(rd, n, 0.9), t) * 1.1;
  vec3 spec = vec3(1.0) * pow(max(0.0, dot(rr, normalize(vec3(-0.5, 0.7, 0.6)))), 80.0) * 3.0;
  return through * (1.0 - fres) + (nightSky(rr, t) * 3.0 + mix(uTint, vec3(1.0), 0.5) * 0.25) * fres + spec + uTint * 0.02;
}
float smin(float a, float b, float k) { float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0); return mix(b, a, h) - k * h * (1.0 - h); }
`

export const ORB = `uniform float uFlow;    // declared early: the surface's rings ride on it
uniform float uWait;    // 0..1: waiting on the person -- three drops let go of the top and fall back
uniform float uKind;    // 0..1: what the minion is doing, when it is one of six (uKindMode) -- instead of thinking's drops
uniform float uKindMode; // 0 find · 1 read · 2 edit · 3 run · 4 the web · 5 a helper in the background
uniform vec3 uSpikes[7]; // the talking spikes' seven places, turned (glass.js spikesAt) -- never two close together
uniform float uShot;    // 0..1: the eye taking a picture of the screen -- a lens, a ring, a blink
uniform float uEnd;     // 0..1: how a turn ended (the eye), one short motion: uEndKind 1 cancelled · 2 failed · 3 window gone
uniform float uEndAge;  // seconds since it ended
uniform float uEndKind;
uniform float uEndThink; // failed: how far out thinking's drops were when it failed (0..1)
uniform float uShift;   // panel: the whole view moved sideways, in canvas pixels, to sit between open side panels
uniform float uLift;    // panel: and up, in canvas pixels -- the small ball flying to the mic and back
uniform float uBound;   // panel: how far out the surface can reach right now (idle, thinking drops, spikes)
uniform float uZoom;    // panel: the ball's size for the free space it has -- 1 is the size it always had
// Alone, the whole scene -- room, glow, shadow -- wherever no panel is, and the ball alone over the panels.
// Off the panels it is the same picture as the big scene under it, so the two are one: the hand-over has
// nothing to change, and nothing is drawn over the notebook but the ball (otherwise two balls show, or
// the ball is cut away around the panel).
float inHole(vec4 r) { vec2 p = gl_FragCoord.xy; return step(r.x, p.x) * step(p.x, r.z) * step(r.y, p.y) * step(p.y, r.w); }
float aloneRing(vec2 uv) { return uHalo * (1.0 - max(inHole(uHoleA), inHole(uHoleB))); }
uniform vec2 uSquash;   // panel: stretched along its motion (+) or squashed (-) per axis, from springs: it jiggles
// The flat backgrounds stay where the window is; only the ball moves and changes size with the panels
// (otherwise the background stretches: it slid along with every panel edge pulled).
// The two rooms the ball stands in (studio, panels) still move with it: its shadow is on their floor.
vec2 uvRoom() { return (gl_FragCoord.xy - 0.5 * uRes) / uRes.y; }
// ---------------------------------------------------------------- the orb
// grain that survives a page left open: the shared hash loses float precision once the time grows large,
// and its patterns turn into horizontal streaks
float ograin(vec2 fc, float t) {
  vec3 p3 = fract(vec3(fc.xyx + mod(floor(t * 24.0), 61.0) * 7.13) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z) - 0.5;
}
// the orb's own noise. two old faults lived here: the shared hash is symmetric in x, y and z (a mirrored swirl),
// and value-noise lattice planes ran exactly through the orb's centre (the vertical line down the middle).
// now: a hash with no symmetry, a rotated and shifted domain, and quintic blending so no plane shows.
// A third: after the panel is open a long time, lines of the ball's pieces show and
// the shape folds. The surface rides the clock (t * 0.5), so an hour in its lattice points sit near
// 1500, and this hash multiplies a rounding error there by thousands: the same point came out different
// in the march and in the normal, and the surface folded over itself. Measured:
// folded at ages 2000-3350, clean at 0; with the points wrapped to 64 all eight clean. Whole lattice
// points only, so the noise stays continuous -- it repeats every few minutes, which does not show.
float ohash(vec3 p) { p = fract(mod(p, 64.0) * vec3(0.1031, 0.1030, 0.0973)); p += dot(p, p.yxz + 33.33); return fract((p.x + p.y) * p.z); }
float onoise(vec3 x) {
  vec3 i = floor(x), f = fract(x); f = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  return mix(mix(mix(ohash(i), ohash(i + vec3(1,0,0)), f.x), mix(ohash(i + vec3(0,1,0)), ohash(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(ohash(i + vec3(0,0,1)), ohash(i + vec3(1,0,1)), f.x), mix(ohash(i + vec3(0,1,1)), ohash(i + vec3(1,1,1)), f.x), f.y), f.z);
}
const mat3 OROT = mat3(0.80, -0.36, 0.48, 0.60, 0.48, -0.64, 0.0, 0.80, 0.60);
float ofbm(vec3 p) { p = OROT * p + vec3(0.37, 0.71, 0.13); return onoise(p) * 0.57 + onoise(p * 2.03 + 1.7) * 0.29 + onoise(p * 4.1 + 3.4) * 0.14; }
float otalk() { return smoothstep(0.05, 0.6, uLevel); }
// up over rise seconds, down over fall after it; 0 before the start (no backticks: this is inside a template)
float oPulse(float a, float rise, float fall) { return smoothstep(0.0, rise, a) * (1.0 - smoothstep(rise, rise + fall, a)); }
float orbSDF(vec3 p, float t) {
  float sx = max(0.5, 1.0 + uSquash.x), sy = max(0.5, 1.0 + uSquash.y), sz = inversesqrt(sx * sy);
  vec3 q = (p - orbC(t)) / vec3(sx, sy, sz);
  float r = length(q); vec3 n = q / max(r, 1e-4);
  float talk = otalk();
  float d = r - 0.55;
  // idle: the liquid look of before -- noise, now without the lattice planes -- plus a slow wave
  // one octave, like the original: more octaves wrinkle the glass into jelly
  d += (onoise(OROT * (q * 2.4) + vec3(0.37, 0.71 + t * 0.5, 0.13 + t * 0.25)) - 0.5) * (0.07 + uThink * 0.04);
  d -= sin(dot(q, vec3(0.8, 0.5, 0.3)) * 3.0 + t * 0.9) * 0.012;
  // speaking: rings running out from three points on the surface, no seam and no grid
  float ring = 0.0;
  /* Measured: this loop and the spikes' below ran for every step of every ray of every
     ball pixel even at rest -- and both are multiplied by a zero (uLevel, talk) a few lines on. The
     picture while quiet is the same one to the bit; it cost 29.6 ms a draw and now costs 22.0. */
  if (uLevel > 0.001) for (int k = 0; k < 3; k++) {
    float fk = float(k);
    vec3 e = normalize(vec3(sin(fk * 2.1 + t * 0.13), cos(fk * 1.3) * 0.7, cos(fk * 2.1 + t * 0.13) * 0.6));
    float g = dot(n, e);
    ring += sin(g * 12.0 - uFlow * 4.0 + fk * 2.1) * (0.35 + 0.65 * g * g);
  }
  // the rings travel on the integrated flow, so they run faster only while the voice is loud
  d -= ring * 0.016 * uLevel;
  // and the whole body swells with each syllable: the part of the motion that is plainly the voice
  d -= uLevel * 0.05;
  // the spikes of before (soft, rounded), but each one lives its own life: it rises, sinks, and comes back somewhere else
  // -- and only while it talks: the length below carries talk, so at rest this loop added zero.
  /* Never two side by side, and never stuck together. Each used to pick any direction every cycle, so two were within 25 degrees of each other
     72% of the time. Now each has a place of its own: seven points spread round the edge of the ball as seen
     (glass.js SPIKE_HOMES, off the view axis), the whole set turning slowly round the view, and a spike wanders
     at most ~8 degrees from its point each time it comes back. The closest two places are 60 degrees apart, so
     two spikes are never nearer than ~45 -- and a spike is ~15 either side. Measured offline before writing it.
     The places come in turned, once a frame (uSpikes, glass.js spikesAt): worked out here, for every step of
     every ray, the shader took twice as long to build. */
  if (talk > 0.001) for (int i = 0; i < 7; i++) {
    float fi = float(i);
    float cyc = t * (0.05 + fi * 0.009) + fi * 0.37;
    float k = floor(cyc), f = fract(cyc);
    float grow = smoothstep(0.0, 0.1, f) * smoothstep(1.0, 0.9, f);
    vec3 h = fract(sin(vec3(k * 12.9898 + fi * 78.233, k * 39.346 + fi * 11.135, k * 73.156 + fi * 52.235)) * vec3(43758.5453, 24634.6345, 12345.6789));
    vec3 dir = normalize(uSpikes[i] + (h - 0.5) * 0.16);
    float len = (0.10 + 0.30 * fract(h.x + h.y)) * talk * grow;
    d -= len * pow(max(dot(n, dir), 0.0), 70.0 + fi * 10.0);
  }
  // thinking: drops of glass circle it and merge back in.
  // The smooth union pulls the surface even towards a drop of no size, so the drops' whole effect is
  // faded by uThink too: before, it was cut at uThink 0.01 and the bulge vanished in one frame.
  if (uThink > 0.001) {
    float withDrops = d;
    for (int i = 0; i < 3; i++) {
      float fi = float(i);
      float a = t * (0.9 + fi * 0.25) + fi * 2.1;
      vec3 c = vec3(cos(a), sin(a * 0.7) * 0.35, sin(a)) * (0.55 + 0.3 * uThink);
      withDrops = smin(withDrops, length(q - c) - (0.16 - fi * 0.03) * uThink, 0.28);
    }
    d = mix(d, withDrops, smoothstep(0.0, 0.25, uThink));
  }
  /* waiting on the person (or on something the minion asked for): three drops on top let go of the
     ball in turn, float a moment and fall back in -- the beat of the three dots under the box, slowed. */
  if (uWait > 0.001) {
    float wd = d;
    for (int i = 0; i < 3; i++) {
      float fi = float(i);
      float ph = fract(t / 2.2 - fi * 0.15);
      float up = smoothstep(0.0, 0.25, ph) * (1.0 - smoothstep(0.45, 0.62, ph));
      vec3 c = vec3((fi - 1.0) * 0.22, 0.47 + 0.30 * up, 0.0);
      wd = smin(wd, length(q - c) - 0.075 * uWait, 0.08);
    }
    d = mix(d, wd, smoothstep(0.0, 0.3, uWait));
  }
  /* taking a picture of the screen (the eye): its face is a lens, a ring draws in over it, and when the
     ring is in, the ball blinks and the lens pushes out in the same moment -- the shutter. Every 1.6 s
     while the picture is taken. */
  if (uShot > 0.001) {
    float lens = smoothstep(0.72, 0.95, n.z);
    float ph = fract(t / 1.6);
    d += uShot * 0.05 * lens;
    float rp = mix(0.55, 0.88, smoothstep(0.0, 0.6, ph));
    d -= uShot * 0.035 * exp(-pow((n.z - rp) / 0.045, 2.0)) * (1.0 - smoothstep(0.58, 0.66, ph));
    float blink = smoothstep(0.62, 0.67, ph) * (1.0 - smoothstep(0.67, 0.78, ph));
    d += uShot * blink * 0.20 * n.y * n.y;
    d -= uShot * 0.07 * lens * oPulse(ph - 0.62, 0.05, 0.2);
  }
  /* how a turn ended (the eye), one short motion and back to rest -- uEndAge seconds since it ended.
     Cancelled, a sigh: a quick small gather and it lets go;
     failed, freeze and fall with a shiver: thinking's own three drops stop where they were, shiver a moment
     and fall together (glass.js turns the colour ember and back, and drops thinking at once, so the
     drops on screen are these and only these); window gone, it looks around: a bump on its face looks left
     and right for the window, and gives up. */
  if (uEnd > 0.001) {
    float a = uEndAge;
    if (uEndKind < 1.5) {
      d += uEnd * 0.06 * oPulse(a, 0.12, 0.6);
    } else if (uEndKind < 2.5) {
      float hold = 0.3;
      float t0 = t - a;
      float fd = d;
      for (int i = 0; i < 3; i++) {
        float fi = float(i);
        float ang = t0 * (0.9 + fi * 0.25) + fi * 2.1;   // thinking's drops (above), where they were at t0
        vec3 c = vec3(cos(ang), sin(ang * 0.7) * 0.35, sin(ang)) * (0.55 + 0.3 * uEndThink);
        c.x += sin(a * 70.0 + fi * 2.0) * 0.006 * (1.0 - step(hold, a));
        float f = max(0.0, a - hold);
        c.y -= 2.2 * f * f;
        float rad = (0.16 - fi * 0.03) * uEndThink * (1.0 - smoothstep(0.35, 0.75, f));
        fd = smin(fd, length(q - c) - rad, mix(0.28, 0.02, smoothstep(0.0, 0.12, f)));
      }
      // like thinking's: a smooth union pulls even towards a drop of no size, so no drops, no pull
      d = mix(d, fd, uEnd * smoothstep(0.0, 0.25, uEndThink));
    } else {
      float ang = sin(a * 4.2) * 0.9 * (1.0 - smoothstep(0.9, 1.4, a));
      vec3 e = normalize(vec3(sin(ang), 0.1, cos(ang)));
      float on = smoothstep(0.0, 0.15, a) * (1.0 - smoothstep(1.0, 1.4, a));
      d -= uEnd * on * 0.06 * pow(max(dot(n, e), 0.0), 18.0);
    }
  }
  /* What it is doing, on the ball itself: the status mark's six kinds that thinking and waiting do not cover, one motion
     each, in the same glass. q is the point in the ball's frame (radius 0.55), n its direction, +y up, +z to you. */
  if (uKind > 0.001) {
    float w = uKind;
    float m = uKindMode;
    float kd = d;
    float front = smoothstep(0.15, 0.6, n.z);
    if (m < 0.5) {
      // find, a lens going round: a drop goes round its waist and opens into a ring and closes again
      float a = t * 1.1;
      vec3 e = normalize(vec3(cos(a), 0.12, sin(a)));
      float op = 0.5 + 0.5 * sin(t * 2.2);
      vec3 p = q - e * 0.74;
      float h = dot(p, e);
      float rr = length(p - e * h);
      kd = smin(d, length(vec2(rr - 0.13 * op, h)) - mix(0.10, 0.032, op) * w, 0.10);
    } else if (m < 1.5) {
      // read, a line: one thin line runs down its face, top to bottom
      float y = mix(0.5, -0.5, fract(t / 1.8));
      kd = d - 0.035 * exp(-pow((q.y - y) / 0.03, 2.0)) * front * smoothstep(0.55, 0.35, abs(y));
    } else if (m < 2.5) {
      // edit, a console: ridges of different lengths climb its face a row at a time; a cursor blinks under them
      float ph = fract(t / 0.7);
      float y0 = 0.11 * (floor(t / 0.7) + smoothstep(0.0, 0.18, ph));
      float yy = q.y + y0;
      float row = floor(yy / 0.11 + 0.5);
      float len = 0.14 + 0.24 * fract(sin(row * 12.9898) * 43758.5453);
      float ridge = pow(0.5 + 0.5 * cos(yy * 6.2831853 / 0.11), 10.0);
      float span = smoothstep(-0.30, -0.27, q.x) * smoothstep(-0.27 + len, -0.30 + len, q.x);
      float fade = smoothstep(0.36, 0.18, abs(q.y + 0.03)) * step(-0.25, q.y);
      float blink = step(0.5, fract(t / 0.9));
      float cur = blink * exp(-pow(length(q.xy - vec2(-0.24, -0.33)) / 0.035, 2.0));
      kd = d - front * (0.03 * ridge * span * fade + 0.04 * cur);
    } else if (m < 3.5) {
      // run, a cube: it squares into a rounded box that turns, tilted like the mark's cube
      float a = t * 1.2;
      vec3 p = q;
      p.xz = mat2(cos(a), -sin(a), sin(a), cos(a)) * p.xz;
      p.yz = mat2(cos(0.42), -sin(0.42), sin(0.42), cos(0.42)) * p.yz;
      vec3 b = abs(p) - vec3(0.34);
      kd = mix(d, length(max(b, 0.0)) + min(max(b.x, max(b.y, b.z)), 0.0) - 0.12, 0.85);
    } else if (m < 4.5) {
      // the web, waves: two rings leave a point at its upper side and run over the ball
      vec3 e = normalize(vec3(0.55, 0.65, 0.5));
      float g = acos(clamp(dot(n, e), -1.0, 1.0));
      float wv = 0.0;
      for (int k = 0; k < 2; k++) {
        float ph = fract(t / 2.2 - float(k) * 0.5);
        wv += exp(-pow((g - ph * 2.6) / 0.09, 2.0)) * (1.0 - ph);
      }
      kd = d - 0.055 * wv;
    } else {
      // a helper in the background, a twin: a smaller ball behind it and to the side, breathing
      vec3 c = vec3(0.55, 0.15 + 0.04 * sin(t * 2.0), -0.5);
      kd = min(d, length(q - c) - (0.22 + 0.015 * sin(t * 2.0)) * w);
    }
    d = mix(d, kd, smoothstep(0.0, 0.3, w));
  }
  // spikes are steep: shorter steps while they are out, so no ray slips through the surface
  return d * mix(0.72, 0.42, talk) * min(min(sx, sy), sz);
}
vec3 orbNormal(vec3 p, float t) {
  // four samples, not six: the compiler inlines the whole surface per sample
  const vec2 k = vec2(1.0, -1.0); float e = 0.0015;
  return normalize(k.xyy * orbSDF(p + k.xyy * e, t) + k.yyx * orbSDF(p + k.yyx * e, t) +
                   k.yxy * orbSDF(p + k.yxy * e, t) + k.xxx * orbSDF(p + k.xxx * e, t));
}
// the closest miss of the last march, for a soft one-pixel edge instead of stair steps
float gNearT = -1.0; float gNearA = 0.0;
float marchOrb(vec3 ro, vec3 rd, float t, int steps) {
  gNearT = -1.0; gNearA = 0.0;
  float tb = sphereHit(ro, rd, orbC(t), uBound);
  if (tb < 0.0 && length(ro - orbC(t)) > uBound) return -1.0;
  float tt = max(tb, 0.0);
  float pix = 1.5 / (uRes.y * 1.9 * uZoom);   // a pixel at the ball, at the size it is drawn
  float best = 1e5, bestT = tt;
  int n = int(float(steps) * mix(1.0, 1.6, otalk()));
  for (int i = 0; i < 200; i++) {
    if (i >= n) break;
    float d = orbSDF(ro + rd * tt, t);
    if (d < 0.0008) return tt;
    float ratio = d / (pix * tt);
    if (ratio < best) { best = ratio; bestT = tt; }
    tt += d; if (tt > max(tb, 0.0) + 2.3) break;
  }
  gNearT = bestT; gNearA = clamp(1.0 - best, 0.0, 1.0);
  return -1.0;
}
vec3 orbHaloLight(vec3 ro, vec3 rd, float t) {
  vec3 oc = orbC(t) - ro; float along = dot(oc, rd);
  if (along < 0.0) return vec3(0.0);
  float d = max(0.0, length(oc - rd * along) - 0.55);
  return uTint * (0.12 + uLevel * 0.3) * exp(-d * 3.5) + vec3(1.0) * 0.03 * exp(-d * 12.0);
}
// what the glass reflects. behind the camera there is no background, only a dim room --
// the flat backgrounds are read by x and y alone, so without this every reflection was a mirror copy
vec3 envB(vec3 rd, float t) {
  float back = smoothstep(-0.3, 0.35, rd.z);
  vec3 e = back < 0.999 ? env(rd, t) : vec3(0.0);
  vec3 room = back > 0.001 ? env(normalize(vec3(0.0, rd.y, -1.0)), t) * 0.3 : vec3(0.0);
  return mix(e, room, back);
}
vec3 softCap(vec3 c, float k) { return c / (1.0 + c * k); }
// what lives inside the glass, chosen in the page (uInside): 0 smoke · 1 small nebula · 2 ink · 3 light threads · 4 lava lamp · 5 core of light · 6 the background, as before
uniform float uInside;
// how far the inside has flowed: integrated in the page, frame by frame. speed times the whole clock (t * sp) made
// every change of voice or thinking jump the smoke by speed-change x seconds-since-load -- a lurch that grew the longer the page ran
// (uFlow itself is declared at the top of the ball's code)
vec3 ohue(vec3 c, float a) { const vec3 k = vec3(0.57735); float ca = cos(a); return c * ca + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - ca); }
vec3 orbInterior(vec3 p, vec3 rd, float t) {
  vec3 c = orbC(t);
  vec3 oc = p - c;
  float tFar = max(-2.0 * dot(oc, rd), 0.05);
  const int N = 16;
  float stepLen = tFar / float(N);
  const int kind = INSIDE_KIND;   // one variant per inside: seven kinds in one loop cost 35 s to compile cold
  float fl = uFlow * 0.22;
  vec3 light = normalize(vec3(-0.5, 0.8, 0.4));
  vec3 acc = vec3(0.0); float trans = 1.0;
  float jitter = 0.35 + 0.3 * (ograin(gl_FragCoord.xy, t) + 0.5);
  vec3 glow = mix(uTint, vec3(1.0), 0.35);
  // a near-grey minion (sample8db59f) has no hue to set the inside apart from the glass, and turning grey round the colour
  // wheel stays grey. so the contrast moves to brightness: darker glass, brighter white inside
  float mx = max(uTint.r, max(uTint.g, uTint.b)), mn = min(uTint.r, min(uTint.g, uTint.b));
  float grey = 1.0 - smoothstep(0.25, 0.5, (mx - mn) / max(mx, 1e-3));
  for (int i = 0; i < N; i++) {
    vec3 x = oc + rd * stepLen * (float(i) + jitter);
    float r = length(x);
    if (r > 0.56) continue;
    float mask = smoothstep(0.55, 0.3, r);
    float emit = 0.0, absorb = 0.0; vec3 col = glow;
    if (kind == 0) {
      // smoke: thin ridges of warped noise, curling upward
      vec3 w = x * 2.4 + vec3(0.0, -fl, 0.0);
      w += 0.6 * vec3(sin(w.y * 1.7 + t * 0.3), sin(w.z * 1.9 - t * 0.25), sin(w.x * 1.5 + t * 0.2));
      float ridge = 1.0 - abs(ofbm(w) * 2.0 - 1.0);
      float dens = pow(ridge, 11.0) * mask;
      float lit = 0.35 + 0.65 * clamp(dot(normalize(x + 1e-4), light) * 0.5 + 0.5, 0.0, 1.0);
      col = mix(uTint * 0.6, glow * 1.4, lit);
      emit = dens * 6.0 * (0.85 + uLevel * 0.2); absorb = dens * 4.0;
    } else if (kind == 1) {
      // a small nebula: two gases in neighbouring hues, and a few stars
      vec3 w = x * 2.0 + vec3(t * 0.04, -fl * 0.4, 0.0);
      float g1 = smoothstep(0.5, 0.85, ofbm(w)), g2 = smoothstep(0.55, 0.9, ofbm(w * 1.3 + 4.1));
      col = ohue(uTint, -0.5) * g1 + ohue(uTint, 0.6) * g2 * mix(0.9, 0.3, grey);
      float star = step(0.992, ohash(floor(x * 26.0) + 3.0)) * smoothstep(0.35, 0.0, length(fract(x * 26.0) - 0.5));
      col += vec3(1.0) * star * 6.0 * (0.6 + 0.4 * sin(t * 3.0 + ohash(floor(x * 26.0)) * 20.0));
      emit = (g1 + g2 + star) * mask * 3.0 * (0.8 + uLevel * 0.5); absorb = (g1 + g2) * mask * 0.8;
      col /= max(g1 + g2 + star, 1e-3);
    } else if (kind == 2) {
      // ink: ribbons folding through clear water
      vec3 w = x * 1.6 + vec3(0.0, t * 0.06, 0.0);
      float fold = ofbm(w + vec3(0.0, 0.0, fl * 0.5)) * 7.0;
      float sheet = sin(x.y * 7.0 + x.x * 3.0 + fold + t * 0.4);
      float dens = exp(-abs(sheet) * 6.0) * smoothstep(0.3, 0.6, ofbm(w * 2.1 + 1.3)) * mask;
      col = mix(ohue(uTint, 0.4) * 0.5, glow * 1.3, smoothstep(-0.2, 0.3, x.y + sheet * 0.1));
      emit = dens * 9.0 * (0.8 + uLevel * 0.5); absorb = dens * 7.0;
    } else if (kind == 3) {
      // threads of light: where the noise crosses its middle, a thin bright line
      vec3 w = x * 2.2 + vec3(t * 0.05, -fl * 0.6, t * 0.03);
      float g = abs(ofbm(w) - 0.5);
      float dens = exp(-g * (32.0 - uLevel * 10.0)) * mask;
      col = mix(uTint * 1.2, vec3(1.3), 0.35);
      emit = dens * 6.0 * (0.8 + uLevel * 0.7);
    } else if (kind == 4) {
      // lava lamp: a few soft blobs rising and sinking, merging as they pass
      float f = 0.0;
      for (int k = 0; k < 5; k++) {
        float fk = float(k);
        vec3 bc = vec3(sin(fk * 2.3 + t * 0.21) * 0.22, sin(uFlow * (0.23 + fk * 0.05) + fk * 1.9) * 0.3, cos(fk * 1.7 + t * 0.17) * 0.18);
        float br = 0.1 + 0.03 * sin(fk * 3.1) + uLevel * 0.04;
        f += br * br / (dot(x - bc, x - bc) + 1e-3);
      }
      float dens = smoothstep(0.85, 1.0, f) * mask;
      float top = clamp(x.y * 2.0 + 0.5, 0.0, 1.0);
      col = mix(ohue(uTint, -0.4) * 0.7, mix(uTint, vec3(1.0), 0.4) * 1.5, top);
      emit = dens * 16.0 * (0.8 + uLevel * 0.4); absorb = dens * 18.0;
    } else {
      // a core of light: a bright heart and soft rays that stretch with the voice
      float rays = pow(max(0.0, ofbm(normalize(x + 1e-4) * 3.0 + vec3(0.0, t * 0.2, 0.0))), 3.0);
      float heart = exp(-r * (10.0 - uLevel * 3.0));
      float beam = rays * exp(-r * (4.0 - uLevel * 1.5)) * 6.0;
      col = mix(uTint * 1.3, vec3(1.4), heart);
      emit = (heart * 7.0 + beam) * (0.8 + uLevel * 0.6) * smoothstep(0.56, 0.4, r);
    }
    // white inside: the airy kinds (smoke, threads) fill the glass and wash it out, so they get dimmer; the solid ones brighter
    col = mix(col, vec3(0.94, 0.97, 1.0) * max(col.r, max(col.g, col.b)) * 1.15, grey);
    float greyGain = (kind == 0 || kind == 3) ? 0.45 : 1.2;
    acc += col * emit * mix(1.0, greyGain, grey) * stepLen * trans;
    trans *= exp(-absorb * stepLen);
    if (trans < 0.03) break;
  }
  // the glass itself is dark and tinted; what lives inside glows through it
  return acc + mix(vec3(0.012, 0.014, 0.022) + uTint * 0.05, vec3(0.005, 0.007, 0.012), grey) * trans;
}
vec3 shadeOrb(vec3 rd, vec3 n, vec3 p, float t) {
  vec3 oc = p - orbC(t);
  float facing = max(0.0, dot(n, -rd));
  float fres = pow(1.0 - facing, 3.0);
  vec3 rr = reflect(rd, n);
  vec3 film = 0.5 + 0.5 * cos(6.2832 * (fres * 1.3 + vec3(0.0, 0.33, 0.67)));
  // no picture of the background inside any more: smoke, marched through the glass along the bent ray
  vec3 inside, core = vec3(0.0);
  if (INSIDE_KIND == 6) {
    // the reflection of before: the background through one gentle bend, upright, bright thin lines capped, and the swirl
    inside = softCap(envB(refract(rd, n, 0.7), t), 0.8) * 2.9;
    float swirl = ofbm(oc * 3.0 + vec3(0.0, t * 0.4, 0.0));
    core = mix(uTint * 0.2, uTint * 2.2 + 0.4, smoothstep(0.45, 0.8, swirl)) * pow(facing, 2.0) * (0.55 + uLevel);
  } else {
    inside = orbInterior(p, refract(rd, n, 0.75), t);
  }
  vec3 spec = vec3(1.0) * pow(max(0.0, dot(rr, normalize(vec3(-0.5, 0.7, 0.6)))), 70.0) * 2.5
            + vec3(1.0) * pow(max(0.0, dot(rr, normalize(vec3(0.7, -0.2, 0.7)))), 30.0) * 0.5;
  vec3 rim = mix(uTint * 1.8, film, 0.35) * fres;
  vec3 shell = softCap(envB(rr, t), 0.5) * fres * 3.0;
  if (INSIDE_KIND != 6) {
    // a pale minion's bright rim and reflections lay a milky veil over the dark glass: thinner for them
    float mx = max(uTint.r, max(uTint.g, uTint.b)), mn = min(uTint.r, min(uTint.g, uTint.b));
    float grey = 1.0 - smoothstep(0.25, 0.5, (mx - mn) / max(mx, 1e-3));
    float veil = mix(1.0, 0.55, grey);
    rim *= veil; shell *= veil;
  }
  return inside + core + rim + spec + shell;
}

`

/* `soft`: may the background be drawn small and blown up under the ball (glass.js,
   two passes), or must it be drawn at the screen's own size?

   Not a judgement -- measured. Each background was drawn at full size and at 60%, blown up, and
   compared pixel by pixel with the ball's own box left out (the ball is drawn sharp over it):

     live gradient 7 · studio 27 · glass layers 31 | curved layers 32 · petals 87 · light slabs 147
     (the worst single pixel, out of 255)

   The line falls where the eye puts it: curved layers and light slabs visibly break,
   and those two are the ones built out of thin bright edges -- the kind no resampling saves. The
   soft three are gradients, where blowing up costs nothing anyone can see. */
export const BACKGROUNDS = [
  { id: 'layers', label: t('glass.layers'), soft: true,
    prelude: `
uniform float uThink;
const vec3 ORB0 = vec3(0.0, 0.82, 0.0);
vec3 orbC(float t) { return ORB0 + vec3(uNudge.x, uNudge.y + 0.05 * sin(t * 0.7), 0.0); }
// a colour turned round the grey axis: neighbours of the minion's hue that cannot clash
vec3 hueShift(vec3 c, float a) { const vec3 k = vec3(0.57735); float ca = cos(a); return c * ca + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - ca); }
float grain(vec2 fc, float t) { return hash1(fc + floor(t * 24.0) * 1.37) - 0.5; }

vec3 blobs(vec2 p, float t) {
  vec3 c = vec3(0.004, 0.004, 0.008);
  for (int i = 0; i < 4; i++) {
    float fi = float(i);
    vec2 q = vec2(sin(t * (0.06 + fi * 0.01) + fi * 1.9) * 0.7, cos(t * (0.05 + fi * 0.012) + fi * 2.7) * 0.4 + 0.1);
    c += hueShift(uTint, fi * 0.9 - 1.2) * exp(-dot(p - q, p - q) * 3.0) * 0.4;
  }
  return c;
}
vec3 bg(vec2 p, float t) {
  vec3 col = blobs(p, t);
  for (int i = 0; i < 6; i++) {
    float fi = float(i), depth = fi / 5.0;
    float y = 0.35 - fi * 0.14 + sin(p.x * (1.1 + fi * 0.13) + fi * 1.7 + t * 0.07) * 0.15 + sin(p.x * 2.6 - t * 0.04 + fi) * 0.03;
    float inside = smoothstep(0.004, -0.004, p.y - y);
    // what is behind, seen through frosted glass: bent, softened, tinted
    vec2 bend = vec2(0.0, (y - p.y) * 0.25);
    vec3 through = blobs(p + bend, t) * 0.7 + hueShift(uTint, 0.4 - fi * 0.2) * 0.05 * (1.0 + depth);
    through *= 0.55 + 0.45 * exp(-max(0.0, y - p.y) * 2.5);
    col = mix(col, mix(col * 0.55, through, 0.75), inside);
    col += vec3(1.0) * exp(-abs(p.y - y) * 420.0) * 0.28;
    col += mix(uTint, vec3(1.0), 0.5) * exp(-max(0.0, y - p.y) * 30.0) * inside * 0.06;
  }
  return col;
}
vec3 env(vec3 rd, float t) { return bg(rd.xy * 1.3, t) * 1.25; }
`,
    main: `void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes - vec2(uShift, uLift)) / uRes.y;
  float t = uTime;
  vec3 ro = vec3(0.0, 0.82, 5.0), rd = camRay(uv, ro, vec3(0.0, 0.82, 0.0), 1.9 * uZoom);
  vec3 col = bg(uvRoom(), t);
  col *= 1.0 - 0.38 * exp(-(uv.x * uv.x * 10.0 / (uZoom * uZoom) + pow(uv.y / uZoom + 0.33, 2.0) * 110.0));
  float to = uOrbOff > 0.5 ? -1.0 : marchOrb(ro, rd, t, 110);
  float eT = uOrbOff > 0.5 ? -1.0 : gNearT, eA = uOrbOff > 0.5 ? 0.0 : gNearA;
  float wO = to > 0.0 ? 1.0 : eA;
  if (wO > 0.0) { vec3 p = ro + rd * (to > 0.0 ? to : eT); col = mix(col, shadeOrb(rd, orbNormal(p, t), p, t), wO); }
  col += orbHaloLight(ro, rd, t) * 0.35;
  col += ograin(gl_FragCoord.xy, t) * 0.01;
  fragColor = out8(col);
  if (uAlone > 0.5) { float a = max(to > 0.0 ? 1.0 : eA, aloneRing(uv)); fragColor = vec4(fragColor.rgb * a, a); }
}` },
  { id: 'studio', label: t('glass.studio'), soft: true,
    prelude: `
uniform float uThink;
const vec3 ORB0 = vec3(0.0, 0.82, 0.0);
vec3 orbC(float t) { return ORB0 + vec3(uNudge.x, uNudge.y + 0.05 * sin(t * 0.7), 0.0); }
// a colour turned round the grey axis: neighbours of the minion's hue that cannot clash
vec3 hueShift(vec3 c, float a) { const vec3 k = vec3(0.57735); float ca = cos(a); return c * ca + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - ca); }
float grain(vec2 fc, float t) { return hash1(fc + floor(t * 24.0) * 1.37) - 0.5; }
vec3 env(vec3 rd, float t) {
  vec3 c = mix(vec3(0.05, 0.052, 0.058), vec3(0.16, 0.165, 0.175), smoothstep(-0.3, 0.9, rd.y));
  c += vec3(1.0) * 0.7 * smoothstep(0.7, 0.98, rd.y);
  return c + uTint * 0.02;
}
float cyc(vec3 p) { return smin(p.y, p.z + 2.4, 1.4); }
// how much of the sky a sphere hides from a point: a soft, true contact shadow (Quilez)
float sphOcclusion(vec3 pos, vec3 nor, vec4 sph) {
  vec3 di = sph.xyz - pos; float l = length(di); float nl = dot(nor, di / l); float h = l / sph.w; float h2 = h * h; float k2 = 1.0 - h2 * nl * nl;
  float res = max(0.0, nl) / h2;
  if (k2 > 0.001) { res = nl * acos(-nl * sqrt((h2 - 1.0) / (1.0 - nl * nl))) - sqrt(k2 * (h2 - 1.0)); res = res / h2 + atan(sqrt(k2 / (h2 - 1.0))); res /= 3.141593; }
  return clamp(res, 0.0, 1.0);
}
`,
    main: `void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes - vec2(uShift, uLift)) / uRes.y;
  float t = uTime;
  vec3 ro = vec3(0.0, 1.05, 5.6), rd = camRay(uv, ro, vec3(0.0, 0.72, 0.0), 1.9 * uZoom);
  vec3 col = vec3(0.02);
  float to = uOrbOff > 0.5 ? -1.0 : marchOrb(ro, rd, t, 110);
  float eT = uOrbOff > 0.5 ? -1.0 : gNearT, eA = uOrbOff > 0.5 ? 0.0 : gNearA;
  float tt = 0.0; bool hit = false;
  for (int i = 0; i < 90; i++) { float d = cyc(ro + rd * tt); if (d < 0.002) { hit = true; break; } tt += d; if (tt > 40.0) break; }
  bool front = to > 0.0 && (!hit || to < tt);
  if (!front && hit) {
    vec3 p = ro + rd * tt; float e = 0.003;
    vec3 n = normalize(vec3(cyc(p + vec3(e,0,0)) - cyc(p - vec3(e,0,0)), cyc(p + vec3(0,e,0)) - cyc(p - vec3(0,e,0)), cyc(p + vec3(0,0,e)) - cyc(p - vec3(0,0,e))));
    // lit by the whole bright ceiling, so the orb's shadow is its occlusion of that ceiling:
    // soft, straight under it, and darker the closer it comes
    float occ = sphOcclusion(p, n, vec4(orbC(t), 0.58));
    float sky = 0.55 + 0.45 * n.y;
    vec3 base = vec3(0.16, 0.165, 0.175) + uTint * 0.02;
    col = base * sky * (1.0 - occ * 0.92) * (0.72 + 0.28 * smoothstep(-2.4, 0.5, p.z));
    // the orb's own coloured light, falling where the shadow is
    col += uTint * (0.05 + uLevel * 0.12) * exp(-length(p - orbC(t)) * 2.2) * max(0.0, n.y);
    if (n.y > 0.9) { vec3 rr = reflect(rd, n); float tr = marchOrb(p + n * 0.01, rr, t, 40); if (tr > 0.0) { vec3 q = p + rr * tr; col += shadeOrb(rr, orbNormal(q, t), q, t) * 0.06; } }
    col *= mix(1.0, 0.6, smoothstep(4.0, 16.0, tt));
  }
  float wO = front ? 1.0 : (to < 0.0 ? eA : 0.0);
  if (wO > 0.0) { vec3 p = ro + rd * (front ? to : eT); col = mix(col, shadeOrb(rd, orbNormal(p, t), p, t), wO); }
  col += orbHaloLight(ro, rd, t) * 0.35;
  col *= 1.0 - 0.3 * dot(uv, uv);
  col += ograin(gl_FragCoord.xy, t) * 0.004;
  fragColor = out8(col);
  if (uAlone > 0.5) { float a = max(to > 0.0 ? 1.0 : eA, aloneRing(uv)); fragColor = vec4(fragColor.rgb * a, a); }
}` },
  { id: 'petals', label: t('glass.petals'),
    prelude: `
uniform float uThink;
const vec3 ORB0 = vec3(0.0, 0.82, 0.0);
vec3 orbC(float t) { return ORB0 + vec3(uNudge.x, uNudge.y + 0.05 * sin(t * 0.7), 0.0); }
// a colour turned round the grey axis: neighbours of the minion's hue that cannot clash
vec3 hueShift(vec3 c, float a) { const vec3 k = vec3(0.57735); float ca = cos(a); return c * ca + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - ca); }
float grain(vec2 fc, float t) { return hash1(fc + floor(t * 24.0) * 1.37) - 0.5; }

vec3 bg(vec2 p, float t) {
  vec3 col = mix(vec3(0.004, 0.004, 0.008), hueShift(uTint, -0.5) * 0.04, smoothstep(0.6, -0.8, p.y));
  vec2 c0 = vec2(0.0, -0.55);
  for (int i = 0; i < 11; i++) {
    float fi = float(i);
    float a = -1.15 + fi * 0.23 + 0.04 * sin(t * 0.3 + fi) + (fi - 5.0) * 0.02 * uLevel;
    vec2 q = p - c0;
    q *= rot(a);
    float L = 1.05 + 0.12 * sin(fi * 1.7) + uLevel * 0.08;
    q.x += sin(q.y * 2.2 + fi) * 0.08;
    float W = 0.16 + 0.05 * sin(fi * 2.3);
    float along = clamp(q.y / L, 0.0, 1.0);
    float width = W * sin(along * 3.14159) + 0.001;
    float d = abs(q.x) - width;
    float inside = smoothstep(0.004, -0.004, d) * step(0.0, q.y) * step(q.y, L);
    vec3 tone = hueShift(uTint, 0.9 - fi * 0.16) * (0.10 + 0.30 * pow(along, 1.2));
    vec3 fill = tone * (0.5 + 0.5 * (1.0 - abs(q.x) / (width + 0.001)));
    fill += mix(tone * 2.0, vec3(1.0), 0.4) * exp(-abs(d) * 90.0) * 0.35;
    col = mix(col, mix(col, fill, 0.88), inside);
  }
  return col;
}
vec3 env(vec3 rd, float t) { return bg(rd.xy * 1.3, t) * 1.25; }
`,
    main: `void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes - vec2(uShift, uLift)) / uRes.y;
  float t = uTime;
  vec3 ro = vec3(0.0, 0.82, 5.0), rd = camRay(uv, ro, vec3(0.0, 0.82, 0.0), 1.9 * uZoom);
  vec3 col = bg(uvRoom(), t);
  
  float to = uOrbOff > 0.5 ? -1.0 : marchOrb(ro, rd, t, 110);
  float eT = uOrbOff > 0.5 ? -1.0 : gNearT, eA = uOrbOff > 0.5 ? 0.0 : gNearA;
  float wO = to > 0.0 ? 1.0 : eA;
  if (wO > 0.0) { vec3 p = ro + rd * (to > 0.0 ? to : eT); col = mix(col, shadeOrb(rd, orbNormal(p, t), p, t), wO); }
  col += orbHaloLight(ro, rd, t) * 0.35;
  col += ograin(gl_FragCoord.xy, t) * 0.008;
  fragColor = out8(col);
  if (uAlone > 0.5) { float a = max(to > 0.0 ? 1.0 : eA, aloneRing(uv)); fragColor = vec4(fragColor.rgb * a, a); }
}` },
  { id: 'live', label: t('glass.live'), soft: true,
    prelude: `
uniform float uThink;
const vec3 ORB0 = vec3(0.0, 0.82, 0.0);
vec3 orbC(float t) { return ORB0 + vec3(uNudge.x, uNudge.y + 0.05 * sin(t * 0.7), 0.0); }
float sphSoftShadow(vec3 ro, vec3 rd, vec4 sph, float k) {
  vec3 oc = ro - sph.xyz; float b = dot(oc, rd); float c = dot(oc, oc) - sph.w * sph.w; float h = b * b - c;
  float d = -sph.w + sqrt(max(0.0, sph.w * sph.w - h));
  float tt = -b - sqrt(max(h, 0.0));
  return (tt < 0.0) ? 1.0 : smoothstep(0.0, 1.0, 2.5 * k * d / tt);
}
vec3 orbPool(vec3 p, float t) { return uTint * (0.10 + uLevel * 0.25) * exp(-length(p.xz - orbC(t).xz) * 2.2); }
vec3 mesh(vec2 p, float t) {
  vec3 col = vec3(0.006, 0.006, 0.012);
  for (int i = 0; i < 5; i++) {
    float fi = float(i);
    vec2 c = vec2(sin(t * (0.07 + fi * 0.013) + fi * 1.7) * 0.75, cos(t * (0.05 + fi * 0.011) + fi * 2.3) * 0.42);
    float w = exp(-dot(p - c, p - c) * (2.2 + fi * 0.4));
    vec3 tone = fi < 0.5 ? uTint : fi < 1.5 ? uTint.gbr * 0.8 : fi < 2.5 ? vec3(0.25, 0.1, 0.5) : fi < 3.5 ? mix(uTint, vec3(1.0, 0.35, 0.55), 0.55) : vec3(0.05, 0.2, 0.35);
    col += tone * w * 0.32;
  }
  return col / (1.0 + col * 0.8);
}
vec3 env(vec3 rd, float t) { return mesh(rd.xy * 1.4, t) * 1.3; }
`,
    main: `void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes - vec2(uShift, uLift)) / uRes.y;
  float t = uTime;
  vec3 ro = vec3(0.0, 0.82, 5.0), rd = camRay(uv, ro, vec3(0.0, 0.82, 0.0), 1.9 * uZoom);
  vec3 col = mesh(uvRoom(), t);
  float to = uOrbOff > 0.5 ? -1.0 : marchOrb(ro, rd, t, 110);
  float eT = uOrbOff > 0.5 ? -1.0 : gNearT, eA = uOrbOff > 0.5 ? 0.0 : gNearA;
  // a soft contact shadow under it, like an object on a page
  col *= 1.0 - 0.45 * exp(-(uv.x * uv.x * 9.0 / (uZoom * uZoom) + pow(uv.y / uZoom + 0.33, 2.0) * 90.0));
  float wO = to > 0.0 ? 1.0 : eA;
  if (wO > 0.0) { vec3 p = ro + rd * (to > 0.0 ? to : eT); col = mix(col, shadeOrb(rd, orbNormal(p, t), p, t), wO); }
  col += orbHaloLight(ro, rd, t) * 0.4;
  col += ograin(gl_FragCoord.xy, t) * 0.012;
  fragColor = out8(col);
  if (uAlone > 0.5) { float a = max(to > 0.0 ? 1.0 : eA, aloneRing(uv)); fragColor = vec4(fragColor.rgb * a, a); }
}` },
  { id: 'panels', label: t('glass.panels'),
    prelude: `
uniform float uThink;
const vec3 ORB0 = vec3(0.0, 0.82, 0.0);
vec3 orbC(float t) { return ORB0 + vec3(uNudge.x, uNudge.y + 0.05 * sin(t * 0.7), 0.0); }
float sphSoftShadow(vec3 ro, vec3 rd, vec4 sph, float k) {
  vec3 oc = ro - sph.xyz; float b = dot(oc, rd); float c = dot(oc, oc) - sph.w * sph.w; float h = b * b - c;
  float d = -sph.w + sqrt(max(0.0, sph.w * sph.w - h));
  float tt = -b - sqrt(max(h, 0.0));
  return (tt < 0.0) ? 1.0 : smoothstep(0.0, 1.0, 2.5 * k * d / tt);
}
vec3 orbPool(vec3 p, float t) { return uTint * (0.10 + uLevel * 0.25) * exp(-length(p.xz - orbC(t).xz) * 2.2); }
float bars(vec3 rd, float t) {
  float a = atan(rd.x, -rd.z);
  if (abs(a) > 1.25 || rd.y < -0.02 || rd.y > 0.42) return 0.0;
  float k = a * 7.0 / 1.25;
  float bar = smoothstep(0.16, 0.10, abs(fract(k) - 0.5));
  float top = smoothstep(0.42, 0.36, rd.y) * smoothstep(-0.02, 0.02, rd.y);
  float id = floor(k);
  return bar * top * (0.55 + 0.45 * sin(t * 0.6 + id * 1.3)) * (0.7 + uLevel * 0.8) * (1.0 - abs(a) / 1.6);
}
vec3 env(vec3 rd, float t) {
  float b = bars(rd, t);
  return vec3(0.004, 0.004, 0.006) + mix(vec3(1.0), uTint * 1.4, 0.55) * b * 0.75 + uTint * 0.02 * exp(-abs(rd.y) * 8.0);
}
`,
    main: `void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes - vec2(uShift, uLift)) / uRes.y;
  float t = uTime;
  vec3 ro = vec3(0.0, 0.9, 5.8), rd = camRay(uv, ro, vec3(0.0, 0.66, 0.0), 1.9 * uZoom);
  vec3 col;
  float to = uOrbOff > 0.5 ? -1.0 : marchOrb(ro, rd, t, 110);
  float eT = uOrbOff > 0.5 ? -1.0 : gNearT, eA = uOrbOff > 0.5 ? 0.0 : gNearA;
  float tw = rd.y < 0.0 ? -ro.y / rd.y : -1.0;
  bool front = to > 0.0 && (tw < 0.0 || to < tw);
  if (!front && tw > 0.0) {
    vec3 p = ro + rd * tw;
    // the panels a little blurred in the floor, and the orb once -- three offset copies read as a triple image
    vec3 refl = vec3(0.0);
    for (int k = 0; k < 3; k++) {
      float j = (float(k) - 1.0) * 0.5;
      refl += env(reflect(rd, normalize(vec3(j * 0.004, 1.0, j * 0.025))), t) / 3.0;
    }
    vec3 rr = reflect(rd, vec3(0.0, 1.0, 0.0));
    float tr = marchOrb(p + vec3(0.0, 0.01, 0.0), rr, t, 50);
    if (tr > 0.0) { vec3 q = p + rr * tr; refl = mix(refl, shadeOrb(rr, orbNormal(q, t), q, t), 0.9); }
    col = refl * 0.5 + vec3(0.003) + orbPool(p, t) * 0.6;
    col *= exp(-tw * 0.05);
  } else {
    col = env(rd, t);
  }
  float wO = front ? 1.0 : (to < 0.0 ? eA : 0.0);
  if (wO > 0.0) { vec3 p = ro + rd * (front ? to : eT); col = mix(col, shadeOrb(rd, orbNormal(p, t), p, t), wO); }
  col += orbHaloLight(ro, rd, t) * 0.4;
  col += ograin(gl_FragCoord.xy, t) * 0.004;
  fragColor = out8(col);
  if (uAlone > 0.5) { float a = max(to > 0.0 ? 1.0 : eA, aloneRing(uv)); fragColor = vec4(fragColor.rgb * a, a); }
}` },
  { id: 'curved', label: t('glass.curved'),
    prelude: `
uniform float uThink;
const vec3 ORB0 = vec3(0.0, 0.82, 0.0);
vec3 orbC(float t) { return ORB0 + vec3(uNudge.x, uNudge.y + 0.05 * sin(t * 0.7), 0.0); }
float sphSoftShadow(vec3 ro, vec3 rd, vec4 sph, float k) {
  vec3 oc = ro - sph.xyz; float b = dot(oc, rd); float c = dot(oc, oc) - sph.w * sph.w; float h = b * b - c;
  float d = -sph.w + sqrt(max(0.0, sph.w * sph.w - h));
  float tt = -b - sqrt(max(h, 0.0));
  return (tt < 0.0) ? 1.0 : smoothstep(0.0, 1.0, 2.5 * k * d / tt);
}
vec3 orbPool(vec3 p, float t) { return uTint * (0.10 + uLevel * 0.25) * exp(-length(p.xz - orbC(t).xz) * 2.2); }
vec3 layers(vec2 p, float t) {
  vec3 col = vec3(0.004, 0.004, 0.008);
  for (int i = 0; i < 7; i++) {
    float fi = float(i);
    // the living layers' speaking motion: the waves rise with the voice
    float y = 0.30 - fi * 0.13 + sin(p.x * (1.1 + fi * 0.12) + t * (0.08 + fi * 0.015) + fi * 1.3) * (0.16 + uLevel * 0.06) + sin(p.x * 2.6 - t * 0.05 + fi * 2.0) * 0.04;
    float inside = smoothstep(0.003, -0.003, p.y - y);
    vec3 tone = mix(uTint * (0.35 - fi * 0.03), mix(uTint.gbr, vec3(0.45, 0.15, 0.7), 0.5) * 0.28, fi / 6.0);
    vec3 fill = tone * mix(0.35, 1.0, smoothstep(y - 0.35, y, p.y));
    col = mix(col, fill, inside);
    col += mix(uTint, vec3(1.0), 0.5) * exp(-abs(p.y - y) * 160.0) * 0.10 * inside;
    col *= 1.0 - 0.35 * exp(-(p.y - y) * 30.0) * step(y, p.y) * step(p.y, y + 0.2);
  }
  return col;
}
vec3 env(vec3 rd, float t) { return layers(rd.xy * 1.3, t) * 1.2; }
`,
    main: `void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes - vec2(uShift, uLift)) / uRes.y;
  float t = uTime;
  vec3 ro = vec3(0.0, 0.82, 5.0), rd = camRay(uv, ro, vec3(0.0, 0.82, 0.0), 1.9 * uZoom);
  vec3 col = layers(uvRoom(), t);
  float to = uOrbOff > 0.5 ? -1.0 : marchOrb(ro, rd, t, 110);
  float eT = uOrbOff > 0.5 ? -1.0 : gNearT, eA = uOrbOff > 0.5 ? 0.0 : gNearA;
  float wO = to > 0.0 ? 1.0 : eA;
  if (wO > 0.0) { vec3 p = ro + rd * (to > 0.0 ? to : eT); col = mix(col, shadeOrb(rd, orbNormal(p, t), p, t), wO); }
  col += orbHaloLight(ro, rd, t) * 0.4;
  col += ograin(gl_FragCoord.xy, t) * 0.006;
  fragColor = out8(col);
  if (uAlone > 0.5) { float a = max(to > 0.0 ? 1.0 : eA, aloneRing(uv)); fragColor = vec4(fragColor.rgb * a, a); }
}` },
]

/* What lives inside the glass, as the lab numbered it (uInside). */
export const INSIDES = [
  { id: 'smoke', label: t('glass.smoke'), index: 0 },
  { id: 'nebula', label: t('glass.small-nebula'), index: 1 },
  { id: 'ink', label: t('glass.ink'), index: 2 },
  { id: 'threads', label: t('glass.light-threads'), index: 3 },
  { id: 'lava', label: t('glass.lava'), index: 4 },
  { id: 'core', label: t('glass.core'), index: 5 },
  { id: 'mirror', label: t('glass.mirror'), index: 6 },
]
