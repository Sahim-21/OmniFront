import { useEffect, useRef } from 'react'
import { Check, Download, Trash2, X, AlertTriangle, Sparkles, Cpu, RefreshCw, Clock, Mic, Loader2 } from 'lucide-react'
import { TIER_LABELS } from '../models/catalog.js'
import { STATUS } from '../hooks/useModelManager.js'
import useDialogA11y from '../hooks/useDialogA11y.js'
import GpuCard from './GpuCard.jsx'

const fmtGB = (gb) => (gb >= 10 ? Math.round(gb) : gb.toFixed(1))

export function DeviceSummary({ info }) {
  const { device, error } = info
  if (!device) {
    return (
      <div className="mt-4 px-3.5 py-2.5 rounded-2xl bg-[var(--chip-fill)] border border-[var(--border-subtle)] text-[10px] text-[var(--text-muted)]" role="status">
        {error ? `Couldn't read this PC's hardware: ${error}` : 'Checking this PC...'}
      </div>
    )
  }

  const gpu = device.gpu ? `${device.gpu.name} (${fmtGB(device.gpu.vramGB)} GB)` : 'No NVIDIA graphics card found'
  const parts = [
    `${fmtGB(device.ramGB)} GB RAM`,
    device.cores ? `${device.cores} CPU threads` : null,
    gpu,
    device.diskFreeGB == null ? null : `${fmtGB(device.diskFreeGB)} GB free disk`,
  ]

  return (
    <div className="mt-4 px-3.5 py-2.5 rounded-2xl bg-[var(--chip-fill)] border border-[var(--border-subtle)] text-[10px] text-[var(--text-muted)] flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className="font-bold tracking-wider uppercase text-[var(--text-subtle)]">Your PC</span>
      <span className="font-mono text-[var(--text)]">{parts.filter(Boolean).join(' · ')}</span>
      {device.belowMinimum ? (
        <span className="basis-full flex items-start gap-1.5 text-[var(--warning)] leading-snug">
          <AlertTriangle className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
          This PC has {fmtGB(device.ramGB)} GB of RAM. OmniRAG models need at least {device.minimumRamGB} GB, so even
          the Low version may run very slowly or fail.
        </span>
      ) : (
        <span className="basis-full text-[var(--text-subtle)]">
          Recommendations use your RAM and graphics card memory. Only NVIDIA cards are detected so far.
        </span>
      )}
    </div>
  )
}

function Banner({ tone, children }) {
  return (
    <div
      className="mt-3 px-3.5 py-2.5 rounded-2xl border text-[10px] leading-snug flex items-start gap-2"
      style={{
        color: `var(--${tone})`,
        background: `color-mix(in srgb, var(--${tone}) 10%, transparent)`,
        borderColor: `color-mix(in srgb, var(--${tone}) 25%, transparent)`,
      }}
    >
      {children}
    </div>
  )
}

function VersionCard({ model, version, device, recommended, state, manager, offline }) {
  const { status, progress, phase, error } = state
  const isActive = status === STATUS.ACTIVE
  const label = `${model.name} ${TIER_LABELS[version.tier]}`
  const tooBig = !version.fits

  const remove = () => {
    if (window.confirm(`Delete ${label} (${version.size}) from this PC? You can download it again later.`)) {
      manager.remove(model.id, version.tier)
    }
  }

  return (
    <div className={`flex flex-col rounded-2xl border p-3.5 transition-colors ${
      isActive
        ? 'bg-[var(--accent-soft)] border-[var(--accent-border-30)]'
        : 'bg-[var(--chip-fill)] border-[var(--border-subtle)]'
    }`}>
      <div className="flex items-center justify-between gap-2 mb-2.5">
        <span className="text-xs font-semibold text-[var(--text)]">{TIER_LABELS[version.tier]}</span>
        {recommended && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-center bg-[color-mix(in_srgb,var(--success)_14%,transparent)] border border-[color-mix(in_srgb,var(--success)_25%,transparent)] text-[9px] font-semibold text-[var(--success)] whitespace-nowrap">
            <Sparkles className="w-2.5 h-2.5" aria-hidden="true" />
            Recommended for your PC
          </span>
        )}
      </div>

      <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[10px] mb-3">
        <div><dt className="text-[var(--text-subtle)]">Size</dt><dd className="font-mono text-[var(--text)]">{version.size}</dd></div>
        <div><dt className="text-[var(--text-subtle)]">RAM needed</dt><dd className="font-mono text-[var(--text)]">{version.minRam} GB</dd></div>
        <div><dt className="text-[var(--text-subtle)]">Speed</dt><dd className="text-[var(--text)]">{version.speed}</dd></div>
        <div><dt className="text-[var(--text-subtle)]">Quality</dt><dd className="text-[var(--text)]">{version.quality}</dd></div>
        {version.minVram > 0 && (
          <div className="col-span-2"><dt className="text-[var(--text-subtle)]">Or a graphics card with</dt><dd className="font-mono text-[var(--text)]">{version.minVram} GB memory</dd></div>
        )}
      </dl>

      {tooBig && device && (
        <p className="flex items-start gap-1.5 mb-3 text-[10px] leading-snug text-[var(--warning)]">
          <AlertTriangle className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
          Needs {version.minRam} GB RAM{version.minVram > 0 ? ` or a ${version.minVram} GB graphics card` : ''}; this PC
          has {fmtGB(device.ramGB)} GB. It may run slowly or fail.
        </p>
      )}

      {error && status !== STATUS.DOWNLOADING && (
        <p className="flex items-start gap-1.5 mb-3 text-[10px] leading-snug text-[var(--danger)]" role="alert">
          <AlertTriangle className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
          {error}
        </p>
      )}

      <div className="mt-auto">
        {status === STATUS.NOT_INSTALLED && (
          <button
            type="button"
            onClick={() => manager.download(model.id, version.tier)}
            disabled={offline}
            className="w-full min-h-11 lg:min-h-0 py-2 rounded-xl bg-[var(--accent)] hover:bg-[var(--accent-hover)] disabled:bg-[var(--accent-soft)] disabled:text-[var(--text-disabled)] disabled:cursor-not-allowed text-[var(--text)] text-[11px] font-semibold flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            {error ? 'Try again' : tooBig ? 'Download anyway' : 'Download'}
          </button>
        )}

        {status === STATUS.DOWNLOADING && (
          <div>
            <div
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(progress)}
              aria-label={`Downloading ${label}`}
              className="h-1.5 rounded-full bg-[var(--border-subtle)] overflow-hidden"
            >
              <div className="h-full bg-[var(--accent)] transition-[width] duration-500" style={{ width: `${progress}%` }}></div>
            </div>
            <div className="flex items-center justify-between mt-2">
              <span className="text-[10px] font-mono text-[var(--text-muted)]">
                {phase && phase !== 'Downloading' ? phase : `${Math.round(progress)}% of ${version.size}`}
              </span>
              <button
                type="button"
                onClick={() => manager.cancel(model.id, version.tier)}
                className="min-h-11 lg:min-h-0 px-3 py-1 rounded-lg text-[10px] font-semibold text-[var(--text-muted)] hover:text-[var(--danger)] hover:bg-[var(--chip-fill)] transition-colors cursor-pointer"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {(status === STATUS.INSTALLED || isActive) && error && (
          <button
            type="button"
            onClick={() => manager.download(model.id, version.tier)}
            disabled={offline}
            className="w-full mb-2 min-h-11 lg:min-h-0 py-2 rounded-xl border border-[var(--accent-border-25)] text-[var(--accent)] hover:bg-[var(--accent-soft)] disabled:opacity-50 disabled:cursor-not-allowed text-[11px] font-semibold flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Try again
          </button>
        )}

        {(status === STATUS.INSTALLED || isActive) && (
          <div className="flex items-center gap-2">
            {isActive ? (
              <span className="flex-1 min-h-11 lg:min-h-0 py-2 rounded-xl bg-[var(--accent)] text-[var(--text)] text-[11px] font-semibold flex items-center justify-center gap-1.5">
                <Check className="w-3.5 h-3.5" aria-hidden="true" />
                Active
              </span>
            ) : (
              <button
                type="button"
                onClick={() => manager.setActive(model.id, version.tier)}
                className="flex-1 min-h-11 lg:min-h-0 py-2 rounded-xl bg-[var(--accent-soft)] hover:bg-[var(--accent-border-25)] border border-[var(--accent-border-25)] text-[var(--accent)] text-[11px] font-semibold transition-colors cursor-pointer"
              >
                Set Active
              </button>
            )}
            <button
              type="button"
              onClick={remove}
              className="tap-target p-2 rounded-xl text-[var(--text-subtle)] hover:text-[var(--danger)] hover:bg-[var(--chip-fill)] transition-colors cursor-pointer"
              title={isActive ? 'Delete (deactivates this model)' : 'Delete download'}
              aria-label={`Delete ${label}`}
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

function VoiceDictation({ dictation }) {
  const speech = dictation?.speech
  if (!speech) return null
  return (
    <section aria-label="Voice dictation">
      <div className="flex items-center gap-2 mb-1">
        <Mic className="w-3.5 h-3.5 text-[var(--accent)]" aria-hidden="true" />
        <h3 className="text-xs font-semibold">Voice dictation</h3>
      </div>
      <p className="text-[10px] text-[var(--text-muted)] mb-3">
        Speak your question instead of typing it. A small speech model turns your voice into text on this PC;
        the audio is never sent online.
      </p>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border-subtle)] bg-[var(--chip-fill)] px-3.5 py-3">
        <div className="text-[10px]">
          <span className="block font-semibold text-[var(--text)]">Speech model</span>
          <span className="font-mono text-[var(--text-muted)]">Whisper {speech.model} · {speech.size}</span>
          {speech.error && !speech.downloading && (
            <span className="mt-1 flex items-start gap-1.5 text-[var(--danger)]" role="alert">
              <AlertTriangle className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
              {speech.error}
            </span>
          )}
        </div>
        {speech.installed ? (
          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[var(--success)]">
            <Check className="w-3.5 h-3.5" aria-hidden="true" /> Ready
          </span>
        ) : speech.downloading ? (
          <span className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]" role="status">
            <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" /> Downloading...
          </span>
        ) : (
          <button
            type="button"
            onClick={dictation.download}
            className="min-h-11 lg:min-h-0 px-4 py-2 rounded-xl bg-[var(--accent)] hover:bg-[var(--accent-hover)] text-[var(--text)] text-[11px] font-semibold flex items-center gap-1.5 transition-colors cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            {speech.error ? 'Try again' : 'Download'}
          </button>
        )}
      </div>
    </section>
  )
}

function ComingSoon() {
  return (
    <div className="flex items-center gap-2 rounded-2xl border border-dashed border-[var(--border-subtle)] px-3.5 py-3 text-[10px] text-[var(--text-subtle)]">
      <Clock className="w-3.5 h-3.5" aria-hidden="true" />
      Coming soon
    </div>
  )
}

export default function ModelSelector({ open, onClose, manager, device, dictation }) {
  const dialogRef = useRef(null)
  const { refresh: refreshModels } = manager
  const { refresh: refreshDevice } = device
  const refreshSpeech = dictation?.refresh

  useDialogA11y({ open, onClose, containerRef: dialogRef })

  // Re-check Ollama and the hardware each time the dialog opens.
  useEffect(() => {
    if (!open) return
    refreshModels()
    refreshDevice()
    refreshSpeech?.()
  }, [open, refreshModels, refreshDevice, refreshSpeech])

  if (!open) return null

  const offline = !manager.ollamaRunning
  // A missing search model is fetched through any installed model's download (the backend only
  // pulls what's missing): the active one if there is one.
  const searchRetry = manager.activeModel ?? manager.models
    .flatMap(m => m.versions.map(v => ({ modelId: m.id, tier: v.tier, status: v.status })))
    .find(v => v.status === STATUS.INSTALLED) ?? null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-4 md:p-6 bg-[color-mix(in_srgb,var(--bg)_70%,transparent)] backdrop-blur-sm"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="models-title"
        tabIndex={-1}
        className="w-full max-w-5xl max-h-[94dvh] overflow-y-auto bg-[var(--surface-glass-60)] backdrop-blur-2xl border border-[var(--border-strong)] shadow-2xl rounded-3xl p-4 sm:p-5 md:p-7 outline-none text-[var(--text)]"
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="models-title" className="text-sm font-semibold tracking-wider uppercase">Models</h2>
            <p className="text-[11px] text-[var(--text-muted)] mt-1">
              Models download once and then run entirely on this PC. Downloads continue if you close this window.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="tap-target p-1.5 rounded-lg text-[var(--text-subtle)] hover:text-[var(--text)] hover:bg-[var(--chip-fill)] transition-colors cursor-pointer"
            title="Close"
            aria-label="Close models"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <DeviceSummary info={device} />

        <GpuCard />

        {manager.error ? (
          <Banner tone="danger">
            <AlertTriangle className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
            <span className="flex-1">Couldn't load models: {manager.error}</span>
            <button type="button" onClick={refreshModels} className="font-semibold underline cursor-pointer">Retry</button>
          </Banner>
        ) : offline ? (
          <Banner tone="danger">
            <AlertTriangle className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
            <span className="flex-1">Ollama isn't running, so models can't be downloaded or used. Start Ollama, then retry.</span>
            <button type="button" onClick={refreshModels} className="inline-flex items-center gap-1 font-semibold underline cursor-pointer">
              <RefreshCw className="w-3 h-3" aria-hidden="true" /> Retry
            </button>
          </Banner>
        ) : manager.embedding && !manager.embedding.installed && manager.hasInstalled ? (
          <Banner tone="danger">
            <AlertTriangle className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
            <span className="flex-1">
              The search model ({manager.embedding.model}, {manager.embedding.size}) isn't downloaded, so questions can't be answered yet.
            </span>
            {searchRetry && (
              <button type="button" onClick={() => manager.download(searchRetry.modelId, searchRetry.tier)} className="font-semibold underline cursor-pointer">
                Download it
              </button>
            )}
          </Banner>
        ) : manager.embedding && !manager.embedding.installed ? (
          <Banner tone="accent">
            <Download className="w-3 h-3 mt-px shrink-0" aria-hidden="true" />
            <span>The search model ({manager.embedding.model}, {manager.embedding.size}) downloads together with your first model.</span>
          </Banner>
        ) : null}

        {manager.loading && manager.models.length === 0 ? (
          <p className="mt-6 text-[11px] text-[var(--text-muted)]" role="status">Loading models...</p>
        ) : (
          <div className="mt-6 space-y-7">
            {manager.models.map(model => (
              <section key={model.id} aria-label={model.name}>
                <div className="flex items-center gap-2 mb-1">
                  <Cpu className="w-3.5 h-3.5 text-[var(--accent)]" aria-hidden="true" />
                  <h3 className="text-xs font-semibold">{model.name}</h3>
                </div>
                <p className="text-[10px] text-[var(--text-muted)] mb-3">{model.description}</p>
                {model.available ? (
                  <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
                    {model.versions.map(version => (
                      <VersionCard
                        key={version.tier}
                        model={model}
                        version={version}
                        device={device.device}
                        recommended={model.recommendedTier === version.tier}
                        state={manager.getVersionState(model.id, version.tier)}
                        manager={manager}
                        offline={offline}
                      />
                    ))}
                  </div>
                ) : (
                  <ComingSoon />
                )}
              </section>
            ))}
            <VoiceDictation dictation={dictation} />
          </div>
        )}
      </div>
    </div>
  )
}
