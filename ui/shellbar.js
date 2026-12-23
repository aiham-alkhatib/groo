/* The window's top bar holds the keep-awake eye, the profile and the settings.


   The bar is a page of the window (desktop/bar.js) without the panel's token, so it does nothing itself:
   the window asks this page through `window.__grooShell`, and this page asks the server as it always
   does. The window loads the panel with `?shell=bar`; without it (the panel in a browser) nothing here
   runs and the menu keeps its own profile and settings buttons -- they are never left unreachable. */
import { t } from './i18n.js'

export const IN_SHELL = new URLSearchParams(location.search).get('shell') === 'bar'

export function offerShell({ api, openSettings }) {
  if (!IN_SHELL) return
  document.body.classList.add('in-shell')
  const words = () => ({
    on: t('shell.awake.on'), off: t('shell.awake.off'), refused: t('shell.awake.refused'),
    eyeOn: t('shell.eye.on'), eyeOff: t('shell.eye.off'),
    profile: t('layout.menu.profile'), settings: t('layout.menu.settings'),
  })
  const awake = async () => ({ ...(await api('/api/awake')), words: words() })
  window.__grooShell = Object.freeze({
    awake,
    async toggleAwake() {
      const now = await api('/api/awake')
      await api('/api/awake', { method: 'POST', body: JSON.stringify({ on: !now.on }) })
      return awake()
    },
    settings: () => openSettings(),
    profile: () => openSettings('accounts'),
  })
}
