import { useState, useEffect, useCallback, useRef } from 'react'
import { getModels, startDownload, cancelDownload, deleteModel, setActiveModel } from '../api/models.js'
import { TIER_LABELS } from '../models/catalog.js'

// Model state lives in the backend (Ollama does the downloading), so downloads keep going
// across page refreshes. This hook polls GET /models while anything is downloading.
const POLL_MS = 1000

export const STATUS = {
  NOT_INSTALLED: 'not-installed',
  DOWNLOADING: 'downloading',
  INSTALLED: 'installed',
  ACTIVE: 'active',
}

const keyOf = (modelId, tier) => `${modelId}:${tier}`
const EMPTY_VERSION = { status: STATUS.NOT_INSTALLED, progress: 0 }

function versionsByKey(state) {
  const out = {}
  for (const model of state?.models ?? []) {
    for (const v of model.versions) out[keyOf(model.id, v.tier)] = { ...v, model }
  }
  return out
}

const labelOf = (model, tier) => `${model.name} (${TIER_LABELS[tier] ?? tier})`

export default function useModelManager({ onError, onSuccess } = {}) {
  const [state, setState] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const previous = useRef({})
  const onErrorRef = useRef(onError)
  const onSuccessRef = useRef(onSuccess)

  useEffect(() => {
    onErrorRef.current = onError
    onSuccessRef.current = onSuccess
  }, [onError, onSuccess])

  // Announce downloads that finished or failed since the last update.
  const apply = useCallback((next) => {
    const before = previous.current
    const after = versionsByKey(next)
    for (const [key, v] of Object.entries(after)) {
      if (before[key]?.status !== STATUS.DOWNLOADING || v.status === STATUS.DOWNLOADING) continue
      const label = labelOf(v.model, v.tier)
      if (v.status === STATUS.ACTIVE) onSuccessRef.current?.(`${label} is ready. You can start chatting.`)
      else if (v.status === STATUS.INSTALLED) onSuccessRef.current?.(`${label} downloaded. Set it active to use it.`)
      else if (v.error) onErrorRef.current?.(`Download failed for ${label}: ${v.error}`)
    }
    previous.current = after
    setState(next)
  }, [])

  const refresh = useCallback(async () => {
    try {
      apply(await getModels())
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [apply])

  useEffect(() => {
    refresh()
  }, [refresh])

  const downloading = Object.values(versionsByKey(state)).some(v => v.status === STATUS.DOWNLOADING)
  useEffect(() => {
    if (!downloading) return
    const timer = setInterval(refresh, POLL_MS)
    return () => clearInterval(timer)
  }, [downloading, refresh])

  // Runs a model action; the backend answers with the new full state.
  const act = useCallback(async (call) => {
    try {
      apply(await call())
    } catch (err) {
      onErrorRef.current?.(err.message)
      refresh()
    }
  }, [apply, refresh])

  const download = useCallback((modelId, tier) => act(() => startDownload(modelId, tier)), [act])
  const cancel = useCallback((modelId, tier) => act(() => cancelDownload(modelId, tier)), [act])
  const remove = useCallback((modelId, tier) => act(() => deleteModel(modelId, tier)), [act])
  const setActive = useCallback((modelId, tier) => act(() => setActiveModel(modelId, tier)), [act])

  const byKey = versionsByKey(state)
  const getVersionState = (modelId, tier) => byKey[keyOf(modelId, tier)] ?? EMPTY_VERSION

  const active = state?.active
  const activeModel = active
    ? { modelId: active.modelId, tier: active.tier, model: state.models.find(m => m.id === active.modelId) }
    : null

  return {
    models: state?.models ?? [],
    ollamaRunning: state?.ollamaRunning ?? true,
    embedding: state?.embedding ?? null,
    loading,
    error,
    refresh,
    hasInstalled: Object.values(byKey).some(v => v.status === STATUS.INSTALLED || v.status === STATUS.ACTIVE),
    getVersionState,
    download,
    cancel,
    remove,
    setActive,
    activeModel,
  }
}
