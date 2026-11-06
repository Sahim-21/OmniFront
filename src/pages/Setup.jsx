import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Cpu, Loader2, Check, Database, Download, AlertTriangle, Sparkles, ArrowLeft, Mic, X } from 'lucide-react'
import { useAuth } from '../auth/useAuth.js'
import { useToast } from '../toast/useToast.js'
import { useSetup } from '../setup/useSetup.js'
import useModelManager, { STATUS } from '../hooks/useModelManager.js'
import useDeviceInfo from '../hooks/useDeviceInfo.js'
import { DeviceSummary } from '../components/ModelSelector.jsx'
import { getDomains, finishSetup } from '../api/setup.js'
import { getSpeechStatus, downloadSpeechModel } from '../api/speech.js'
import { TIER_LABELS } from '../models/catalog.js'
import LicenceActivation from '../components/LicenceActivation.jsx'

// First-run setup. Activation and the account come first, so every later step uses the normal
// logged-in endpoints. The licence step is skipped when the PC is already activated.
const STEPS = [
  { id: 'welcome', label: 'Welcome' },
  { id: 'licence', label: 'Licence' },
  { id: 'account', label: 'Account' },
  { id: 'domain', label: 'Domain' },
  { id: 'model', label: 'Model' },
  { id: 'install', label: 'Install' },
]

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

const primaryBtn = 'min-h-11 px-5 py-2.5 rounded-2xl bg-[var(--accent)] hover:bg-[var(--accent-hover)] disabled:opacity-50 disabled:cursor-not-allowed text-[var(--text)] text-xs font-semibold tracking-wide transition-all duration-300 flex items-center justify-center gap-2 cursor-pointer'
const secondaryBtn = 'min-h-11 px-4 py-2.5 rounded-2xl border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text)] text-xs font-semibold flex items-center gap-1.5 cursor-pointer'
const card = (selected, disabled) =>
  `w-full text-left p-4 rounded-2xl border transition-all duration-200 ${
    disabled
      ? 'opacity-50 cursor-not-allowed border-[var(--border-subtle)] bg-[var(--chip-fill)]'
      : selected
        ? 'cursor-pointer border-[var(--accent-border-40)] bg-[var(--accent-soft)] shadow-[0_0_15px_var(--accent-glow-15)]'
        : 'cursor-pointer border-[var(--border-subtle)] bg-[var(--chip-fill)] hover:border-[var(--accent-border-20)]'
  }`

function StepBar({ current }) {
  const index = STEPS.findIndex(s => s.id === current)
  return (
    <ol className="flex items-center gap-1.5 mb-6" aria-label="Setup steps">
      {STEPS.map((s, i) => (
        <li key={s.id} className="flex-1 min-w-0" aria-current={i === index ? 'step' : undefined}>
          <div className={`h-1 rounded-full ${i <= index ? 'bg-[var(--accent)]' : 'bg-[var(--border-subtle)]'}`} />
          <span className={`block mt-1.5 text-[9px] font-bold tracking-wider uppercase truncate ${i === index ? 'text-[var(--accent)]' : 'text-[var(--text-subtle)]'}`}>
            {s.label}
          </span>
        </li>
      ))}
    </ol>
  )
}

function Footer({ onBack, children }) {
  return (
    <div className="mt-6 flex items-center justify-between gap-3">
      {onBack ? (
        <button type="button" onClick={onBack} className={secondaryBtn}>
          <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" /> Back
        </button>
      ) : <span />}
      {children}
    </div>
  )
}

// ---- steps ------------------------------------------------------------------------------------

function WelcomeStep({ onNext }) {
  return (
    <>
      <h1 className="text-lg font-semibold mb-2">Welcome to OmniRAG</h1>
      <p className="text-xs text-[var(--text-muted)] leading-relaxed">
        OmniRAG answers questions from trusted documents, with citations, entirely on this PC. Nothing you ask
        or upload leaves it.
      </p>
      <ul className="mt-4 space-y-2 text-xs text-[var(--text-muted)]">
        <li className="flex gap-2"><Check className="w-4 h-4 text-[var(--accent)] shrink-0" aria-hidden="true" />Activate with your licence key</li>
        <li className="flex gap-2"><Check className="w-4 h-4 text-[var(--accent)] shrink-0" aria-hidden="true" />Create the first account for this PC</li>
        <li className="flex gap-2"><Check className="w-4 h-4 text-[var(--accent)] shrink-0" aria-hidden="true" />Choose what OmniRAG should know about (the domain)</li>
        <li className="flex gap-2"><Check className="w-4 h-4 text-[var(--accent)] shrink-0" aria-hidden="true" />Choose a model that suits this PC and download it (internet needed once)</li>
      </ul>
      <Footer>
        <button type="button" onClick={onNext} className={primaryBtn}>Get started</button>
      </Footer>
    </>
  )
}

function AccountStep({ hasUsers, onBack, onNext }) {
  const { login, signup } = useAuth()
  const toast = useToast()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    if (busy) return
    if (!EMAIL_RE.test(email.trim())) return setError('Enter a valid email address.')
    if (password.length < 6) return setError('Password must be at least 6 characters.')
    setBusy(true)
    setError('')
    try {
      await (hasUsers ? login : signup)(email, password)
      onNext()
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
      setBusy(false)
    }
  }

  const input = 'w-full bg-[var(--chip-fill)] border border-[var(--border-subtle)] focus:border-[var(--accent-border-40)] rounded-xl px-3.5 min-h-11 py-2.5 text-base sm:text-xs text-[var(--text)] placeholder-[var(--text-subtle)] outline-none focus:ring-2 focus:ring-[var(--accent-ring-20)]'
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="text-lg font-semibold mb-2">{hasUsers ? 'Log in to finish setup' : 'Create the first account'}</h1>
      <p className="text-xs text-[var(--text-muted)] leading-relaxed mb-4">
        {hasUsers
          ? 'An account already exists on this PC. Log in with it to finish setting up.'
          : 'Everyone who uses OmniRAG on this PC gets their own account; others can sign up later from the login page.'}
      </p>
      <label htmlFor="setup-email" className="block text-[10px] font-bold text-[var(--text-subtle)] tracking-wider uppercase mb-1.5">Email</label>
      <input id="setup-email" type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" className={input} />
      <label htmlFor="setup-password" className="block mt-4 text-[10px] font-bold text-[var(--text-subtle)] tracking-wider uppercase mb-1.5">Password</label>
      <input id="setup-password" type="password" autoComplete={hasUsers ? 'current-password' : 'new-password'} value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 6 characters" className={input} />
      {error && (
        <p role="alert" className="mt-4 px-3 py-2 rounded-xl bg-[var(--danger-soft)] border border-[var(--danger)] text-[11px] text-[var(--danger)]">{error}</p>
      )}
      <Footer onBack={onBack}>
        <button type="submit" disabled={busy} className={primaryBtn}>
          {busy && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}
          {hasUsers ? 'Log in' : 'Create account'}
        </button>
      </Footer>
    </form>
  )
}

function DomainStep({ domainId, onChoose, onBack, onNext }) {
  const [domains, setDomains] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    getDomains()
      .then(list => { if (!cancelled) setDomains(list) })
      .catch(err => { if (!cancelled) setError(err.message) })
    return () => { cancelled = true }
  }, [])

  // Pre-select the first installed domain (IEEE today).
  useEffect(() => {
    const first = domains?.find(d => d.installed)
    if (first && !domainId) onChoose(first.id)
  }, [domains, domainId, onChoose])

  return (
    <>
      <h1 className="text-lg font-semibold mb-2">Choose a domain</h1>
      <p className="text-xs text-[var(--text-muted)] leading-relaxed mb-4">
        The domain is the knowledge OmniRAG answers from. More domains can be added later from Manage models.
      </p>
      {error && <p role="alert" className="text-xs text-[var(--danger)]">{error}</p>}
      {!domains && !error && <p className="text-xs text-[var(--text-muted)]" role="status">Loading domains...</p>}
      <div className="space-y-2" role="radiogroup" aria-label="Domains">
        {domains?.map(d => (
          <button
            key={d.id}
            type="button"
            role="radio"
            aria-checked={domainId === d.id}
            disabled={!d.installed}
            onClick={() => onChoose(d.id)}
            className={card(domainId === d.id, !d.installed)}
          >
            <span className="flex items-center gap-2 text-sm font-semibold">
              <Database className="w-4 h-4 text-[var(--accent)]" aria-hidden="true" />{d.name}
              {domainId === d.id && <Check className="w-4 h-4 ml-auto text-[var(--accent)]" aria-hidden="true" />}
            </span>
            <span className="block mt-1 text-[11px] text-[var(--text-muted)] leading-snug">{d.description}</span>
            {!d.installed && <span className="block mt-1 text-[10px] text-[var(--warning)]">Not installed on this PC</span>}
          </button>
        ))}
      </div>
      <Footer onBack={onBack}>
        <button type="button" onClick={onNext} disabled={!domainId} className={primaryBtn}>Next</button>
      </Footer>
    </>
  )
}

function ModelStep({ manager, device, domainId, tier, onChoose, onBack, onNext }) {
  const model = manager.models.find(m => m.id === domainId)
  const recommended = model?.recommendedTier ?? null

  // Start on the recommended tier (or Low when even Low doesn't fit this PC).
  useEffect(() => {
    if (model && !tier) onChoose(recommended ?? 'low')
  }, [model, tier, recommended, onChoose])

  return (
    <>
      <h1 className="text-lg font-semibold mb-2">Choose a model</h1>
      <p className="text-xs text-[var(--text-muted)] leading-relaxed">
        The model writes the answers. Bigger models answer better but need more memory and are slower.
      </p>
      <DeviceSummary info={device} />
      {!manager.ollamaRunning && (
        <p className="mt-3 text-[11px] text-[var(--danger)] flex gap-1.5">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />Ollama isn't running, so models can't be checked or downloaded. Start it and come back.
        </p>
      )}
      {manager.loading && <p className="mt-4 text-xs text-[var(--text-muted)]" role="status">Loading models...</p>}
      <div className="mt-4 space-y-2" role="radiogroup" aria-label="Model tiers">
        {model?.versions.map(v => {
          const isRecommended = v.tier === recommended
          const downloaded = v.status === STATUS.INSTALLED || v.status === STATUS.ACTIVE
          return (
            <button
              key={v.tier}
              type="button"
              role="radio"
              aria-checked={tier === v.tier}
              onClick={() => onChoose(v.tier)}
              className={card(tier === v.tier, false)}
            >
              <span className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                {TIER_LABELS[v.tier] ?? v.tier}
                {isRecommended && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[var(--accent-soft)] border border-[var(--accent-border-25)] text-[9px] font-bold tracking-wider uppercase text-[var(--accent)]">
                    <Sparkles className="w-3 h-3" aria-hidden="true" />Recommended for this PC
                  </span>
                )}
                {downloaded && <span className="text-[10px] font-semibold text-[var(--success)]">Already downloaded</span>}
                {tier === v.tier && <Check className="w-4 h-4 ml-auto text-[var(--accent)]" aria-hidden="true" />}
              </span>
              <span className="block mt-1 text-[11px] text-[var(--text-muted)]">
                {v.size} download · {v.speed} · {v.quality} answers · needs {v.minRam} GB RAM
              </span>
              {!v.fits && (
                <span className="block mt-1 text-[10px] text-[var(--warning)]">May be too big for this PC: expect slow answers or failures.</span>
              )}
            </button>
          )
        })}
      </div>
      <Footer onBack={onBack}>
        <button type="button" onClick={onNext} disabled={!tier} className={primaryBtn}>Next</button>
      </Footer>
    </>
  )
}

function VoiceOption() {
  const [speech, setSpeech] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const load = () => getSpeechStatus().then(s => { if (!cancelled) setSpeech(s) }).catch(() => {})
    load()
    const timer = setInterval(() => { if (speech?.downloading) load() }, 1000)
    return () => { cancelled = true; clearInterval(timer) }
  }, [speech?.downloading])

  const start = async () => {
    setError('')
    try {
      setSpeech(await downloadSpeechModel())
    } catch (err) {
      setError(err.message)
    }
  }

  if (!speech) return null
  return (
    <div className="mt-4 p-3 rounded-2xl border border-[var(--border-subtle)] bg-[var(--chip-fill)] flex items-center gap-3 text-[11px]">
      <Mic className="w-4 h-4 text-[var(--accent)] shrink-0" aria-hidden="true" />
      <span className="flex-1 text-[var(--text-muted)]">
        Voice dictation (optional, {speech.size}){speech.error ? ` - ${speech.error}` : ''}{error ? ` - ${error}` : ''}
      </span>
      {speech.installed ? (
        <span className="font-semibold text-[var(--success)] flex items-center gap-1"><Check className="w-3.5 h-3.5" aria-hidden="true" />Ready</span>
      ) : speech.downloading ? (
        <span className="text-[var(--text-muted)] flex items-center gap-1"><Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />Downloading</span>
      ) : (
        <button type="button" onClick={start} className="px-3 min-h-9 rounded-xl border border-[var(--accent-border-25)] text-[var(--accent)] font-semibold cursor-pointer">Download</button>
      )}
    </div>
  )
}

function InstallStep({ manager, domainId, tier, onBack, onFinished }) {
  const toast = useToast()
  const [finishing, setFinishing] = useState(false)
  const model = manager.models.find(m => m.id === domainId)
  const v = manager.getVersionState(domainId, tier)
  const modelReady = v.status === STATUS.INSTALLED || v.status === STATUS.ACTIVE
  const searchReady = manager.embedding?.installed !== false
  const ready = modelReady && searchReady
  const downloading = v.status === STATUS.DOWNLOADING

  const finish = async () => {
    setFinishing(true)
    try {
      await finishSetup(domainId, tier)
      await onFinished()
    } catch (err) {
      toast.error(err.message)
      setFinishing(false)
    }
  }

  return (
    <>
      <h1 className="text-lg font-semibold mb-2">Install</h1>
      <p className="text-xs text-[var(--text-muted)] leading-relaxed">
        {model?.name} with the {TIER_LABELS[tier] ?? tier} model. The search model ({manager.embedding?.size ?? '270 MB'}) is included.
        Downloads continue if you close this window, and only need the internet this once.
      </p>

      <div className="mt-4 p-4 rounded-2xl border border-[var(--border-subtle)] bg-[var(--chip-fill)]">
        <div className="flex items-center gap-2 text-sm font-semibold">
          {ready ? <Check className="w-4 h-4 text-[var(--success)]" aria-hidden="true" /> : <Download className="w-4 h-4 text-[var(--accent)]" aria-hidden="true" />}
          {TIER_LABELS[tier] ?? tier} model · {v.size}
          <span className="ml-auto text-[11px] font-semibold text-[var(--text-muted)]">
            {ready ? 'Ready' : downloading ? `${v.progress}%` : modelReady ? 'Search model missing' : 'Not downloaded'}
          </span>
        </div>
        {downloading && (
          <>
            <div className="mt-3 h-1.5 rounded-full bg-[var(--border-subtle)] overflow-hidden" role="progressbar" aria-valuenow={v.progress} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-full bg-[var(--accent)] transition-all duration-500" style={{ width: `${v.progress}%` }} />
            </div>
            {v.phase && <p className="mt-1.5 text-[10px] text-[var(--text-subtle)]">{v.phase}</p>}
          </>
        )}
        {v.error && <p role="alert" className="mt-2 text-[11px] text-[var(--danger)]">{v.error}</p>}
        <div className="mt-3 flex gap-2">
          {!ready && !downloading && (
            <button type="button" onClick={() => manager.download(domainId, tier)} disabled={!manager.ollamaRunning} className={primaryBtn}>
              <Download className="w-4 h-4" aria-hidden="true" />{v.error ? 'Try again' : 'Download'}
            </button>
          )}
          {downloading && (
            <button type="button" onClick={() => manager.cancel(domainId, tier)} className={secondaryBtn}>
              <X className="w-3.5 h-3.5" aria-hidden="true" />Cancel
            </button>
          )}
        </div>
      </div>

      <VoiceOption />

      <Footer onBack={downloading ? null : onBack}>
        <button type="button" onClick={finish} disabled={!ready || finishing} className={primaryBtn}>
          {finishing && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}Finish setup
        </button>
      </Footer>
    </>
  )
}

// ---- page -------------------------------------------------------------------------------------

function SignedInSteps({ step, setStep }) {
  const toast = useToast()
  const navigate = useNavigate()
  const { refresh } = useSetup()
  const manager = useModelManager({ onError: toast.error })
  const device = useDeviceInfo()
  const [domainId, setDomainId] = useState(null)
  const [tier, setTier] = useState(null)

  const finished = async () => {
    await refresh()
    toast.success('OmniRAG is ready. Ask your first question.')
    navigate('/', { replace: true })
  }

  if (step === 'domain') {
    return <DomainStep domainId={domainId} onChoose={setDomainId} onBack={null} onNext={() => setStep('model')} />
  }
  if (step === 'model') {
    return (
      <ModelStep manager={manager} device={device} domainId={domainId} tier={tier} onChoose={setTier}
        onBack={() => setStep('domain')} onNext={() => setStep('install')} />
    )
  }
  return <InstallStep manager={manager} domainId={domainId} tier={tier} onBack={() => setStep('model')} onFinished={finished} />
}

export default function Setup() {
  const { user } = useAuth()
  const { status, refresh } = useSetup()
  const [step, setStep] = useState(user && status?.licensed ? 'domain' : 'welcome')
  const signedInStep = ['domain', 'model', 'install'].includes(step)
  const afterLicence = () => setStep(user ? 'domain' : 'account')
  const activated = async () => {
    await refresh()
    afterLicence()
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
              <span className="block text-[10px] text-[var(--success-muted)] font-mono tracking-wider font-semibold">SETUP</span>
            </div>
          </div>
          <StepBar current={step} />
          {step === 'welcome' && <WelcomeStep onNext={() => (status?.licensed ? afterLicence() : setStep('licence'))} />}
          {step === 'licence' && (
            <LicenceActivation
              onActivated={activated}
              footer={
                <button type="button" onClick={() => setStep('welcome')} className={secondaryBtn}>
                  <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" /> Back
                </button>
              }
            />
          )}
          {step === 'account' && (
            <AccountStep hasUsers={!!status?.hasUsers} onBack={() => setStep(status?.licensed ? 'welcome' : 'licence')} onNext={() => setStep('domain')} />
          )}
          {signedInStep && user && <SignedInSteps step={step} setStep={setStep} />}
          {signedInStep && !user && (
            <AccountStep hasUsers={!!status?.hasUsers} onBack={() => setStep('welcome')} onNext={() => setStep('domain')} />
          )}
        </main>
      </div>
    </div>
  )
}
