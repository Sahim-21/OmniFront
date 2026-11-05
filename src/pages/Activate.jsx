import { useNavigate } from 'react-router-dom'
import { Cpu } from 'lucide-react'
import { useSetup } from '../setup/useSetup.js'
import { useToast } from '../toast/useToast.js'
import LicenceActivation from '../components/LicenceActivation.jsx'

// Shown when an install that was set up has no valid licence any more, e.g. after Windows was
// reinstalled (new PC identity) or the activation file was removed.
export default function Activate() {
  const navigate = useNavigate()
  const toast = useToast()
  const { refresh } = useSetup()

  const activated = async () => {
    await refresh()
    toast.success('OmniRAG is activated on this PC.')
    navigate('/', { replace: true })
  }

  return (
    <div className="fixed inset-0 bg-[var(--bg)] overflow-y-auto overflow-x-hidden text-[var(--text)]">
      <div className="min-h-full flex items-center justify-center p-4 relative">
        <div className="fixed top-10 left-10 w-[250px] md:w-[450px] h-[250px] md:h-[450px] rounded-full blur-[80px] md:blur-[130px] pointer-events-none ambient-glow-1"></div>
        <div className="fixed bottom-10 right-10 w-[250px] md:w-[450px] h-[250px] md:h-[450px] rounded-full blur-[80px] md:blur-[130px] pointer-events-none ambient-glow-2"></div>
        <main className="relative z-10 w-full max-w-xl bg-[var(--surface-glass-45)] backdrop-blur-2xl border border-[var(--border-subtle)] shadow-2xl rounded-3xl p-5 sm:p-6 md:p-8">
          <div className="flex items-center gap-3 mb-6">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-[var(--logo-from)] to-[var(--logo-to)] flex items-center justify-center shadow-lg shadow-[var(--accent-glow-5)]">
              <Cpu className="w-4.5 h-4.5 text-[var(--text)]" />
            </div>
            <div>
              <span className="font-semibold text-sm tracking-wide">OmniRAG</span>
              <span className="block text-[10px] text-[var(--success-muted)] font-mono tracking-wider font-semibold">ACTIVATION</span>
            </div>
          </div>
          <LicenceActivation onActivated={activated} />
        </main>
      </div>
    </div>
  )
}
