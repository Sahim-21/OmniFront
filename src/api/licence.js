// This PC's OmniRAG licence. Activating works without a login while the PC isn't activated.
import { request } from './client.js'

/** { required, licensed, problem, pcName, licence: { id, customer, domains, issued } | null } */
export const getLicence = () => request('/licence')

/** Online activation: the licence portal checks the key and the licence's free PCs. */
export const activateOnline = (key) => request('/licence/activate', { method: 'POST', body: { key } })

/** Offline activation, step 1: the request file to take to the portal on another device. */
export const createRequestFile = (key) => request('/licence/request', { method: 'POST', body: { key } })

/** Offline activation, step 2: the activation file the portal gave back. */
export const installActivationFile = (certificate) =>
  request('/licence/activation-file', { method: 'POST', body: { certificate } })
