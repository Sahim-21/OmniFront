import { useState, useEffect, useCallback, useMemo } from 'react'
import { Navigate } from 'react-router-dom'
import { Cpu } from 'lucide-react'
import { getSetupStatus } from '../api/setup.js'
import { SetupContext } from './context.js'
import { useSetup } from './useSetup.js'

// Whether this install has been set up, checked once when the app opens.
export function SetupProvider({ children }) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    try {
      const next = await getSetupStatus()
      setStatus(next)
      setError('')
      return next
    } catch (err) {
      setError(err.message)
      return null
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  const value = useMemo(() => ({ status, error, refresh }), [status, error, refresh])
  return <SetupContext.Provider value={value}>{children}</SetupContext.Provider>
}

function Waiting({ error, onRetry }) {
  return (
    <div className="w-screen h-screen bg-[var(--bg)] flex flex-col items-center justify-center gap-4 p-4 text-center" role="status">
      <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-[var(--logo-from)] to-[var(--logo-to)] flex items-center justify-center animate-pulse">
        <Cpu className="w-5 h-5 text-[var(--text)]" />
      </div>
      {error && (
        <>
          <p className="text-xs text-[var(--danger)] max-w-sm">{error}</p>
          <button
            type="button"
            onClick={onRetry}
            className="min-h-11 px-5 rounded-2xl bg-[var(--accent)] hover:bg-[var(--accent-hover)] text-[var(--text)] text-xs font-semibold cursor-pointer"
          >
            Try again
          </button>
        </>
      )}
    </div>
  )
}

// The normal screens: sent to /setup until the install has been set up, and to /activate when
// it has no valid licence (e.g. after Windows was reinstalled).
export function RequireSetup({ children }) {
  const { status, error, refresh } = useSetup()
  if (!status) return <Waiting error={error} onRetry={refresh} />
  if (!status.setupDone) return <Navigate to="/setup" replace />
  if (!status.licensed) return <Navigate to="/activate" replace />
  return children
}

// The activation screen: only while a set-up install has no valid licence.
export function ActivateOnlyRoute({ children }) {
  const { status, error, refresh } = useSetup()
  if (!status) return <Waiting error={error} onRetry={refresh} />
  if (!status.setupDone) return <Navigate to="/setup" replace />
  if (status.licensed) return <Navigate to="/" replace />
  return children
}

// The setup screens: once set up, go to the app.
export function SetupOnlyRoute({ children }) {
  const { status, error, refresh } = useSetup()
  if (!status) return <Waiting error={error} onRetry={refresh} />
  if (status.setupDone) return <Navigate to="/" replace />
  return children
}
