import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import * as authApi from './authApi.js'
import { UNAUTHORIZED_EVENT } from '../api/client.js'
import { AuthContext } from './context.js'
import { useToast } from '../toast/useToast.js'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const toast = useToast()
  const userRef = useRef(user)

  useEffect(() => {
    userRef.current = user
  }, [user])

  // Restore the saved session on app start
  useEffect(() => {
    let cancelled = false
    authApi.getSession()
      .then(session => { if (!cancelled) setUser(session?.user ?? null) })
      .catch(() => { if (!cancelled) setUser(null) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  // Any request that gets a 401 mid-session lands here. Clearing the user makes
  // ProtectedRoute redirect to /login.
  useEffect(() => {
    const onUnauthorized = () => {
      if (userRef.current) toast.error('Your session has expired. Please log in again.')
      setUser(null)
    }
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [toast])

  const login = useCallback(async (email, password) => {
    const session = await authApi.login(email, password)
    setUser(session.user)
  }, [])

  const signup = useCallback(async (email, password) => {
    const session = await authApi.signup(email, password)
    setUser(session.user)
  }, [])

  const logout = useCallback(async () => {
    await authApi.logout()
    setUser(null)
  }, [])

  const value = useMemo(
    () => ({ user, login, signup, logout, loading }),
    [user, login, signup, logout, loading]
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
