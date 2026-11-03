import { useState, useEffect, useCallback } from 'react'
import { getDevice } from '../api/models.js'

/**
 * This PC's hardware as the backend reads it: RAM, CPU threads, NVIDIA graphics memory,
 * free disk space, and the recommended tier. `device` is null until it loads.
 */
export default function useDeviceInfo() {
  const [device, setDevice] = useState(null)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    try {
      setDevice(await getDevice())
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  return { device, error, refresh }
}
