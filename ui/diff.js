/* Which lines an edit kept, removed and added -- the comparison behind the notebook's diff card
   (views.js). Pure and import-free, so it is tested without a browser (tests/test_diff.mjs). */

/* Past this many cells the table is not worth it: every old line out, every new line in. */
const LCS_LIMIT = 250_000

/* Lines of `before` and `after` as a list of {op, text}: ' ' kept, '-' gone, '+' new. */
export function lineDiff(before, after) {
  const a = String(before ?? '').split('\n')
  const b = String(after ?? '').split('\n')
  if (before === '' || before == null) return b.map((text) => ({ op: '+', text }))
  if (after === '' || after == null) return a.map((text) => ({ op: '-', text }))
  // The same lines at both ends are kept, and only the middle is compared.
  let head = 0
  while (head < a.length && head < b.length && a[head] === b[head]) head += 1
  let tailA = a.length, tailB = b.length
  while (tailA > head && tailB > head && a[tailA - 1] === b[tailB - 1]) { tailA -= 1; tailB -= 1 }
  const midA = a.slice(head, tailA), midB = b.slice(head, tailB)
  const out = a.slice(0, head).map((text) => ({ op: ' ', text }))
  if (midA.length * midB.length > LCS_LIMIT) {
    out.push(...midA.map((text) => ({ op: '-', text })), ...midB.map((text) => ({ op: '+', text })))
  } else {
    // Longest common subsequence, walked from the end so the list comes out in order.
    const n = midA.length, m = midB.length
    const table = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1))
    for (let i = n - 1; i >= 0; i -= 1) {
      for (let j = m - 1; j >= 0; j -= 1) {
        table[i][j] = midA[i] === midB[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1])
      }
    }
    let i = 0, j = 0
    while (i < n && j < m) {
      if (midA[i] === midB[j]) { out.push({ op: ' ', text: midA[i] }); i += 1; j += 1 }
      else if (table[i + 1][j] >= table[i][j + 1]) { out.push({ op: '-', text: midA[i] }); i += 1 }
      else { out.push({ op: '+', text: midB[j] }); j += 1 }
    }
    while (i < n) { out.push({ op: '-', text: midA[i] }); i += 1 }
    while (j < m) { out.push({ op: '+', text: midB[j] }); j += 1 }
  }
  out.push(...a.slice(tailA).map((text) => ({ op: ' ', text })))
  return out
}

/* Kept lines far from any change are folded to a few on each side, as a diff reads. */
export function trimContext(lines, around = 2) {
  const near = lines.map(() => false)
  lines.forEach((line, at) => {
    if (line.op === ' ') return
    for (let k = Math.max(0, at - around); k <= Math.min(lines.length - 1, at + around); k += 1) near[k] = true
  })
  const out = []
  let skipped = 0
  lines.forEach((line, at) => {
    if (near[at]) {
      if (skipped) { out.push({ op: '…', text: '' }); skipped = 0 }
      out.push(line)
    } else skipped += 1
  })
  if (skipped && out.length) out.push({ op: '…', text: '' })
  return out
}
