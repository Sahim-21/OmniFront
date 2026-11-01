// Uploaded documents and index statistics.
import { request, upload } from './client.js'

export const listDocuments = () => request('/documents').then(d => d.documents)

export const deleteDocument = (id) => request(`/documents/${encodeURIComponent(id)}`, { method: 'DELETE' })

export const getIndexStats = () => request('/index/stats')

/** Uploads one file; onProgress(0..100) reports the upload itself. Resolves to the saved document. */
export const uploadDocument = (file, { onProgress, signal } = {}) =>
  upload('/documents', file, { onProgress, signal }).then(d => d.document)

export const ACCEPTED_TYPES = '.pdf,.txt,.md'
