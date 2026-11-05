import { useState, useEffect, useRef } from 'react'
import { KeyRound, Loader2, FileDown, FileUp, Wifi, WifiOff } from 'lucide-react'
import { useToast } from '../toast/useToast.js'
import { getLicence, activateOnline, createRequestFile, installActivationFile } from '../api/licence.js'

const primaryBtn = 'min-h-11 px-5 py-2.5 rounded-2xl bg-[var(--accent)] hover:bg-[var(--accent-hover)] disabled:opacity-50 disabled:cursor-not-allowed text-[var(--text)] text-xs font-semibold tracking-wide transition-all duration-300 flex items-center justify-center gap-2 cursor-pointer'
const secondaryBtn = 'min-h-11 px-4 py-2.5 rounded-2xl border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text)] disabled:opacity-50 disabled:cursor-not-allowed text-xs font-semibold flex items-center gap-1.5 cursor-pointer'

function saveFile(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/**
 * Activate OmniRAG on this PC: online with the licence key, or offline with a request file
 * (taken to the licence portal on another device) and the activation file it gives back.
 * Calls onActivated(licenceState) when done. `footer` renders the step's Back button, if any.
 */
export default function LicenceActivation({ onActivated, footer = null }) {
  const toast = useToast()
  const [info, setInfo] = useState(null)
  const [key, setKey] = useState('')
  const [offline, setOffline] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const fileRef = useRef(null)

  useEffect(() => {
    getLicence().then(setInfo).catch(err => setError(err.message))
  }, [])

  const run = async (what, call) => {
    setBusy(what)
    setError('')
    try {
      return await call()
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
      return null
    } finally {
      setBusy('')
    }
  }

  const activate = async (e) => {
    e.preventDefault()
    const state = await run('online', () => activateOnline(key))
    if (state?.licensed) onActivated(state)
  }

  const downloadRequest = async () => {
    const req = await run('request', () => createRequestFile(key))
    if (req) {
      saveFile('OmniRAG-activation-request.json', JSON.stringify(req, null, 2))
      toast.success('Request file saved. Take it to the licence portal on a device with internet.')
    }
  }

  const openActivationFile = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    const state = await run('file', async () => installActivationFile(await file.text()))
    if (state?.licensed) onActivated(state)
  }

  return (
    <form onSubmit={activate} noValidate>
      <h1 className="text-lg font-semibold mb-2">Activate OmniRAG</h1>
      <p className="text-xs text-[var(--text-muted)] leading-relaxed">
        Enter the licence key you received with your purchase. This PC{info?.pcName ? ` (${info.pcName})` : ''} will
        use one of the PCs your licence allows. After this, OmniRAG doesn't need the internet to check the licence.
      </p>
      {info?.problem && info.problem !== "OmniRAG isn't activated on this PC yet." && (
        <p className="mt-3 text-[11px] text-[var(--warning)]">{info.problem}</p>
      )}

      <label htmlFor="licence-key" className="block mt-4 text-[10px] font-bold text-[var(--text-subtle)] tracking-wider uppercase mb-1.5">Licence key</label>
      <div className="relative">
        <KeyRound className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-[var(--text-subtle)]" aria-hidden="true" />
        <input
          id="licence-key"
          value={key}
          onChange={e => setKey(e.target.value.toUpperCase())}
          placeholder="OMNI-XXXX-XXXX-XXXX-XXXX"
          autoComplete="off"
          spellCheck={false}
          className="w-full bg-[var(--chip-fill)] border border-[var(--border-subtle)] focus:border-[var(--accent-border-40)] rounded-xl pl-10 pr-3.5 min-h-11 py-2.5 text-base sm:text-xs font-mono tracking-wider text-[var(--text)] placeholder-[var(--text-subtle)] outline-none focus:ring-2 focus:ring-[var(--accent-ring-20)]"
        />
      </div>

      {error && (
        <p role="alert" className="mt-4 px-3 py-2 rounded-xl bg-[var(--danger-soft)] border border-[var(--danger)] text-[11px] text-[var(--danger)]">{error}</p>
      )}

      {offline ? (
        <div className="mt-4 p-4 rounded-2xl border border-[var(--border-subtle)] bg-[var(--chip-fill)] space-y-3 text-[11px] text-[var(--text-muted)]">
          <p className="flex items-center gap-2 font-semibold text-[var(--text)]"><WifiOff className="w-4 h-4" aria-hidden="true" />Activate without internet</p>
          <ol className="list-decimal pl-4 space-y-1 leading-relaxed">
            <li>Enter the key above and save a request file.</li>
            <li>On any device with internet, upload it on the OmniRAG licence portal and download the activation file it gives you.</li>
            <li>Bring that file back to this PC (e.g. on a USB stick) and open it here.</li>
          </ol>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={downloadRequest} disabled={!key.trim() || !!busy} className={secondaryBtn}>
              {busy === 'request' ? <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" /> : <FileDown className="w-3.5 h-3.5" aria-hidden="true" />}
              Save request file
            </button>
            <button type="button" onClick={() => fileRef.current?.click()} disabled={!!busy} className={secondaryBtn}>
              {busy === 'file' ? <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" /> : <FileUp className="w-3.5 h-3.5" aria-hidden="true" />}
              Open activation file
            </button>
            <input ref={fileRef} type="file" accept=".lic,.txt,.cert" onChange={openActivationFile} className="hidden" />
          </div>
          <button type="button" onClick={() => setOffline(false)} className="flex items-center gap-1.5 text-[var(--accent)] font-semibold cursor-pointer">
            <Wifi className="w-3.5 h-3.5" aria-hidden="true" />This PC has internet after all
          </button>
        </div>
      ) : (
        <button type="button" onClick={() => setOffline(true)} className="mt-3 flex items-center gap-1.5 text-[11px] text-[var(--accent)] font-semibold cursor-pointer">
          <WifiOff className="w-3.5 h-3.5" aria-hidden="true" />No internet on this PC?
        </button>
      )}

      <div className="mt-6 flex items-center justify-between gap-3">
        {footer ?? <span />}
        <button type="submit" disabled={!key.trim() || !!busy} className={primaryBtn}>
          {busy === 'online' && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}Activate
        </button>
      </div>
    </form>
  )
}
