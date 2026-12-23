/* Where the ball can reach on the canvas.

   Its own module, with nothing imported into it, for one reason: the scene it belongs to
   (glass.js) loads its shaders by an absolute path the server answers, so node cannot import it
   and the arithmetic here would go untested. Here it is checked in tests/test_glass_box.mjs.

   It is used to scissor the ball's pass: the picture is drawn twice -- the background
   into a small buffer and the ball, at the screen's own resolution, over it -- and outside this box
   every pixel of the second pass would pay for a ray that misses the ball. */

/* The box, in device pixels from the BOTTOM left (scissor's own corner, not the page's).

   `r` is the ball's reach in the scene's units. Its radius 0.55 is 0.418 of the window's height
   across (glass.js ballAt), so a reach of r is r/0.55 of that, halved for a radius: 0.209.

   A twelfth on top of the radius, and 16 px, carry the ball's soft edge, the slow bob of orbC, and
   the rounding. Generous on purpose: too small here CLIPS the ball -- a straight edge cut through
   it -- while the pixels a box too large costs are ones the ray misses in a line or two. */
/* The box around the panels' holes, in the same corner and pixels as above, or null when there are
   none to speak of.

   While the small ball is out (book-full), the big scene is only ever seen THROUGH those holes --
   the small one draws the whole picture over everything else -- so the big one is drawn just there.
   Union, not one box each: scissor takes one rectangle, and the two panels sit at the two sides of
   the window, so the union is most of its width but a fraction of its pixels all the same. Two
   pixels of margin, because a hole's edge that falls between pixels must be drawn, not dropped. */
export function holesBoxFor(holes, { W, H, cw, ch }) {
  const list = (holes || []).filter((r) => r && r.right > r.left && r.bottom > r.top)
  if (!list.length) return null
  const w = Math.max(1, W), h = Math.max(1, H)
  const kx = cw / w, ky = ch / h
  const left = Math.min(...list.map((r) => r.left)), right = Math.max(...list.map((r) => r.right))
  const top = Math.min(...list.map((r) => r.top)), bottom = Math.max(...list.map((r) => r.bottom))
  const x0 = Math.max(0, Math.floor(left * kx) - 2), x1 = Math.min(cw, Math.ceil(right * kx) + 2)
  const y0 = Math.max(0, Math.floor((h - bottom) * ky) - 2), y1 = Math.min(ch, Math.ceil((h - top) * ky) + 2)
  const box = { x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0) }
  return box.w > 0 && box.h > 0 ? box : null
}

export function ballBoxFor(r, { W, H, cw, ch, zoom = 1, view = 0, lift = 0, offset = [0, 0] }) {
  const w = Math.max(1, W), h = Math.max(1, H)
  const kx = cw / w, ky = ch / h
  const rad = (Math.max(0, r) / 0.55) * 0.209 * h * Math.max(0.02, zoom) * 1.08 + 16
  const cx = w / 2 + view + offset[0], cy = h / 2 - lift - offset[1]
  const x0 = Math.max(0, Math.floor((cx - rad) * kx)), x1 = Math.min(cw, Math.ceil((cx + rad) * kx))
  const y0 = Math.max(0, Math.floor((h - cy - rad) * ky)), y1 = Math.min(ch, Math.ceil((h - cy + rad) * ky))
  return { x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0) }
}
