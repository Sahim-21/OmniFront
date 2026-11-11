import { AlertTriangle, Check, Download, Loader2, X, Zap } from 'lucide-react'
import useGpu from '../hooks/useGpu.js'

const button = 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-[11px] font-semibold cursor-pointer transition-colors disabled:opacity-60 disabled:cursor-default'
const primary = `${button} bg-[var(--accent)] text-white hover:opacity-90`
const quiet = `${button} border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--chip-fill)]`

// Statuses where the card has nothing useful to say (no NVIDIA card, or this install doesn't manage GPU files).
const HIDDEN = new Set(['unsupported', 'no-nvidia'])

/** NVIDIA graphics-card support: offered only on PCs that can use it. */
export default function GpuCard() {
  const { gpu, error, busy, install, cancel, remove } = useGpu()
  if (!gpu || HIDDEN.has(gpu.status)) return null

  const { status } = gpu
  const attention = status === 'failed' || status === 'damaged' || status === 'needs-update'
  const good = status === 'installed' || status === 'bundled'

  return (
    <section
      aria-label="Graphics card support"
      className={`mt-3 px-3.5 py-3 rounded-2xl border text-[11px] ${
        attention ? 'border-[var(--danger)] bg-[var(--danger-soft)]' : 'border-[var(--border-subtle)] bg-[var(--chip-fill)]'
      }`}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="inline-flex items-center gap-1.5 font-bold tracking-wider uppercase text-[10px] text-[var(--text-subtle)]">
          <Zap className="w-3 h-3" aria-hidden="true" /> Graphics card
        </span>
        <span className="flex-1 min-w-[14rem] text-[var(--text-muted)]" role="status">
          {good && <Check className="inline w-3 h-3 mr-1 text-[var(--success)]" aria-hidden="true" />}
          {attention && <AlertTriangle className="inline w-3 h-3 mr-1 text-[var(--danger)]" aria-hidden="true" />}
          {gpu.message}
        </span>

        {(status === 'not-installed' || status === 'damaged' || status === 'needs-update' || status === 'failed') && (
          <button type="button" className={primary} onClick={install} disabled={busy}>
            {busy ? <Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" /> : <Download className="w-3 h-3" aria-hidden="true" />}
            {status === 'failed' ? 'Try again' : status === 'not-installed' ? `Download GPU files${gpu.downloadMB ? ` (${gpu.downloadMB} MB)` : ''}` : 'Install again'}
          </button>
        )}
        {status === 'failed' && (
          <button type="button" className={quiet} onClick={cancel} disabled={busy}>Dismiss</button>
        )}
        {status === 'downloading' && (
          <button type="button" className={quiet} onClick={cancel} disabled={busy}>
            <X className="w-3 h-3" aria-hidden="true" /> Cancel
          </button>
        )}
        {status === 'installed' && (
          <button type="button" className={quiet} onClick={remove} disabled={busy}>Remove GPU files</button>
        )}
      </div>

      {status === 'downloading' && (
        <div className="mt-2.5" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(gpu.progress)} aria-label="GPU files">
          <div className="h-1.5 rounded-full bg-[var(--border-subtle)] overflow-hidden">
            <div className="h-full bg-[var(--accent)] transition-[width] duration-500" style={{ width: `${gpu.progress}%` }} />
          </div>
        </div>
      )}
      {error && <p className="mt-2 text-[var(--danger)]" role="alert">{error}</p>}
    </section>
  )
}
