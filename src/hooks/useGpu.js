import { useState, useEffect, useCallback } from 'react'
import { getGpu, installGpu, cancelGpuInstall, removeGpu } from '../api/gpu.js'

// GPU state lives in the backend, so a download keeps going if the window is closed.
// This hook polls GET /gpu while the files are downloading.
const POLL_MS = 1000

export default function useGpu() {
  const [gpu, setGpu] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setGpu(await getGpu())
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  const downloading = gpu?.status === 'downloading'
  useEffect(() => {
    if (!downloading) return
    const timer = setInterval(refresh, POLL_MS)
    return () => clearInterval(timer)
  }, [downloading, refresh])

  // Runs an action; the backend answers with the new GPU state.
  const act = useCallback(async (call) => {
    setBusy(true)
    try {
      setGpu(await call())
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }, [])

  return {
    gpu,
    error,
    busy,
    refresh,
    install: () => act(installGpu),
    cancel: () => act(cancelGpuInstall),
    remove: () => act(removeGpu),
  }
}
