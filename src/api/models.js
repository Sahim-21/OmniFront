// Hardware check and model management. Every model call returns the full models state.
import { request } from './client.js'

const path = (modelId, tier) => `/models/${encodeURIComponent(modelId)}/${encodeURIComponent(tier)}`

export const getDevice = () => request('/device').then(d => d.device)

export const getModels = () => request('/models')

export const startDownload = (modelId, tier) => request(`${path(modelId, tier)}/download`, { method: 'POST' })

/** Stops a download, or clears the error of one that failed. */
export const cancelDownload = (modelId, tier) => request(`${path(modelId, tier)}/download`, { method: 'DELETE' })

export const deleteModel = (modelId, tier) => request(path(modelId, tier), { method: 'DELETE' })

export const setActiveModel = (modelId, tier) =>
  request('/models/active', { method: 'PUT', body: { modelId, tier } })
