// First-run setup and the installed domains.
import { request } from './client.js'

/** { setupDone, hasUsers }. Works without a login: the setup screens need it before anyone exists. */
export const getSetupStatus = () => request('/setup/status')

/** Makes the chosen domain and tier active and marks the install as set up. */
export const finishSetup = (domainId, tier) =>
  request('/setup/finish', { method: 'POST', body: { domainId, tier } })

/** [{ id, name, description, version, installed, suggestions }] */
export const getDomains = () => request('/domains').then(d => d.domains)
