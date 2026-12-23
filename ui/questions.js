/* Choice cards from both new turns and saved conversations. */
const recommendation = /\s*\((?:recommended|\u0627\u0644\u0623\u0646\u0633\u0628|\u0645\u0642\u062a\u0631\u062d|\u0645\u0648\u0635\u0649 \u0628\u0647)\)\s*$/i
export const cleanOptionLabel = (label) => String(label || '').replace(recommendation, '').trim()
export function isOtherOption(label) {
  const text = cleanOptionLabel(label).normalize('NFKC').toLowerCase().replace(/[.\u2026!\u061f?]/g, '').trim()
  return /^(other(?: option)?|something else|another option|\u0634\u064a[\u0621\u0626]?(?:\u0627)? \u0622?\u062e\u0631|\u0634\u064a[\u0621\u0626]? \u062a\u0627\u0646\u064a|\u063a\u064a\u0631 \u0634\u064a[\u0621\u0626]?|\u062e\u064a\u0627\u0631 \u0622\u062e\u0631)$/.test(text)
}
// The marker never reaches the screen: a real choice keeps the recommendation as a flag the card draws
// (video: "(recommended)" showed in English on an Arabic panel), a personal fact loses it.
export function cleanQuestion(q) {
  return { ...q, options: (q.options || []).filter((o) => !isOtherOption(o.label)).map((o) => {
    const { recommended, ...rest } = o
    const label = cleanOptionLabel(o.label)
    const flagged = q.kind === 'choice' && (recommended === true || label !== String(o.label || '').trim())
    return flagged ? { ...rest, label, recommended: true } : { ...rest, label }
  }) }
}
