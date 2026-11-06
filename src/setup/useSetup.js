import { useContext } from 'react'
import { SetupContext } from './context.js'

export function useSetup() {
  const ctx = useContext(SetupContext)
  if (!ctx) throw new Error('useSetup must be used within a SetupProvider')
  return ctx
}
