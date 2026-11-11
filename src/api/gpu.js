// Optional NVIDIA GPU support (installer variant that downloads the GPU files only when needed).
import { request } from './client.js'

export const getGpu = () => request('/gpu')

export const installGpu = () => request('/gpu/install', { method: 'POST' })

/** Stops the download, or clears the error of one that failed. */
export const cancelGpuInstall = () => request('/gpu/install', { method: 'DELETE' })

export const removeGpu = () => request('/gpu', { method: 'DELETE' })
