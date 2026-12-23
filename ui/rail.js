/* Which pages an agent's side panel shows.

   An agent's panel is data on its card, not code per agent: the card names its pages (`rail`, from
   the starter it was made from -- ui/starters.js), and the panel draws them from the same pieces.
   Eleven agents with a program each would be eleven programs to keep up.

   Plugins, connectors and skills are the developer's pages. An agent for living and working does
   not need them, so they are not in its panel -- unless the developer mode in the settings is on,
   which brings them back for every agent. Off hides the pages only: what an agent was already given
   it keeps using. A programming agent has them in its own rail, so it sees
   them with the mode off too.

   The server keeps the same list of names (rail.py) and drops any it does not know; a test holds
   the two together. */

export const PAGES = ['plugins', 'connectors', 'skills', 'work', 'files', 'profile']
// No utility page is forced onto every agent; display follows its role.
export const ALWAYS = []
export const DEV_PAGES = ['plugins', 'connectors', 'skills']
// An unnamed role has no domain-specific utility pages.
export const PLAIN = ['profile']
// Named on cards, drawn in the settings instead of the panel.
export const SETTINGS_PAGES = ['profile']

/* The pages to show, in order. `rail`: the agent's own (empty for one made before rails, or from a
   description of the user's own). `developer`: the settings switch. */
export function railPages(rail, { developer = false } = {}) {
  const own = (Array.isArray(rail) ? rail : []).filter((p) => PAGES.includes(p))
  const out = [...new Set(own.length ? own : PLAIN)]
  if (developer) for (const p of DEV_PAGES) if (!out.includes(p)) out.push(p)
  // Existing cards are filtered too, so this applies without recreating an agent.
  const code = own.some((p) => DEV_PAGES.includes(p))
  if (code && !out.includes('files')) out.push('files')
  if (!code && out.includes('files')) out.splice(out.indexOf('files'), 1)
  if (out.includes('work')) out.splice(out.indexOf('work'), 1)
  if (code) out.splice(out.includes('files') ? out.indexOf('files') : out.length, 0, 'work')
  // What the agent keeps about them is in the settings now; the
  // name stays known, so the cards that list it are not wrong, it is only not drawn in the panel.
  return out.filter((p) => !SETTINGS_PAGES.includes(p))
}
