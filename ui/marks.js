/* A face for each minion, made of the same dust as the landscape.

   Emoji are somebody else's drawings: they carry another vendor's style, they change shape between
   Windows versions, and they cannot take the minion's colour. So each mark is a field of points --
   the same idea as the scene behind them, at a scale you can read at twenty pixels.

   Reading the grids: `.` is nothing, `o` is a grain, `O` is a heavier one. The grid's size is taken
   from the rows themselves, so a mark can be drawn at whatever resolution it needs.

   No mark is written in this file: a minion carries its own (markGrid), or its emoji is drawn onto
   the same grid (markFrom). */

/* A mark handed over as text: a grid of `.`, `o` and `O` stored beside the minion. */
export function markGrid(text) {
  const rows = String(text || '').trim().split('\n')
    .map((row) => row.trim()).filter(Boolean)
  if (!rows.length || !rows.some((row) => /[oO]/.test(row))) return null
  return gridToSvg(rows)
}

/* A mark for a minion nobody has drawn one for.

   The first marks were drawn by hand, one minion at a time, which stopped being
   fine the moment a minion could be made from the panel: it arrived wearing a
   raw emoji in a row where everyone else is grains. So a new minion's emoji is drawn once, sampled
   onto the same grid, and comes out speaking the same language as the rest.

   A silhouette, not a picture: only coverage is read and never colour, so the
   result inherits `currentColor` and dims and lights with the row like every
   other mark. The denser cells take the heavy grain, which is what gives a
   drawn mark its weight.

   Null if there is no canvas to draw on, and the caller falls back to the
   emoji itself -- which is what it did before this existed. */
export function markFrom(emoji, size = 19) {
  if (!emoji) return null
  try {
    const cell = 8
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = size * cell
    const pen = canvas.getContext('2d', { willReadFrequently: true })
    if (!pen) return null
    pen.textAlign = 'center'
    pen.textBaseline = 'middle'
    // A shade under the full box: an emoji drawn edge to edge loses its
    // outline to the grid, and the outline is most of what still makes it
    // readable once it is only dots.
    // Bold for a letter or a symbol: `$` at a normal weight is a hairline on
    // this grid and comes back as a smudge. An emoji is already solid and is
    // unaffected by the weight.
    pen.font = `bold ${Math.round(size * cell * 0.82)}px "Segoe UI Emoji", `
      + `"Apple Color Emoji", "Noto Color Emoji", sans-serif`
    pen.fillText(emoji, canvas.width / 2, canvas.height / 2)
    const pixels = pen.getImageData(0, 0, canvas.width, canvas.height).data

    const covers = []
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        let sum = 0
        for (let dy = 0; dy < cell; dy++) {
          for (let dx = 0; dx < cell; dx++) {
            const at = (((y * cell + dy) * canvas.width) + (x * cell + dx)) * 4
            sum += pixels[at + 3]
          }
        }
        covers.push(sum / (cell * cell * 255))
      }
    }

    // Thresholds taken from the glyph rather than fixed. A dollar sign is a
    // fat S with a one-cell bar through it, and a fixed cut lost the bar --
    // and left an `s`. Measuring against the glyph's own densest cell keeps
    // a thin stroke in a heavy shape, and keeps a light emoji from vanishing.
    const peak = Math.max(...covers, 0.001)
    const rows = []
    for (let y = 0; y < size; y++) {
      let row = ''
      for (let x = 0; x < size; x++) {
        const cover = covers[y * size + x] / peak
        row += cover > 0.62 ? 'O' : cover > 0.22 ? 'o' : '.'
      }
      rows.push(row)
    }
    return rows.some((row) => /[oO]/.test(row)) ? gridToSvg(rows) : null
  } catch {
    return null
  }
}

function gridToSvg(rows) {
  // Square, and sized by the drawing rather than by a constant, so a mark that
  // needs more room can simply be written wider.
  const size = Math.max(rows.length, ...rows.map((row) => row.length))

  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', `0 0 ${size} ${size}`)
  svg.setAttribute('fill', 'currentColor')
  svg.setAttribute('aria-hidden', 'true')

  rows.forEach((row, y) => {
    [...row].forEach((cell, x) => {
      if (cell !== 'o' && cell !== 'O') return
      const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle')
      dot.setAttribute('cx', String(x + 0.5))
      dot.setAttribute('cy', String(y + 0.5))
      // Grains nearly touch at this density, which is what makes a line of
      // them read as a line instead of a dotted one.
      dot.setAttribute('r', cell === 'O' ? '0.48' : '0.34')
      svg.append(dot)
    })
  })
  return svg
}
