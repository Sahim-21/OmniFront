import { useEffect, useRef, useState } from 'react'
import { Bot, User, Volume2, Pause, Play, Square, Copy, Check } from 'lucide-react'
import { useToast } from '../toast/useToast.js'
import { copyTextFor, copyToClipboard, pageLabel } from './copyText.js'

const speechBtn = 'tap-target p-1.5 rounded-lg text-[var(--text-subtle)] hover:text-[var(--accent)] hover:bg-[var(--chip-fill)] transition-colors cursor-pointer'

function CopyButton({ msg }) {
  const toast = useToast()
  const [copied, setCopied] = useState(false)
  const timer = useRef(null)
  useEffect(() => () => clearTimeout(timer.current), [])

  const copy = async () => {
    try {
      await copyToClipboard(copyTextFor(msg))
      setCopied(true)
      clearTimeout(timer.current)
      timer.current = setTimeout(() => setCopied(false), 1500)
    } catch {
      toast.error("Couldn't copy the text. Select it and press Ctrl+C instead.")
    }
  }

  const label = msg.sender === 'user' ? 'Copy question' : 'Copy answer'
  return (
    <button onClick={copy} className={speechBtn} title={copied ? 'Copied' : label} aria-label={copied ? 'Copied' : label}>
      {copied ? <Check className="w-3.5 h-3.5 text-[var(--accent)]" /> : <Copy className="w-3.5 h-3.5" />}
    </button>
  )
}

function SpeechControls({ msg, speech }) {
  const isSpeaking = speech.speakingId === msg.id

  if (!isSpeaking) {
    return (
      <button
        onClick={() => speech.speak(msg.id, msg.text)}
        className={speechBtn}
        title="Read aloud"
        aria-label="Read aloud"
      >
        <Volume2 className="w-3.5 h-3.5" />
      </button>
    )
  }

  return (
    <div className="flex items-center gap-0.5">
      <Volume2
        className={`w-3.5 h-3.5 mx-1.5 text-[var(--accent)] ${speech.isPaused ? '' : 'animate-pulse'}`}
        aria-hidden="true"
      />
      {speech.isPaused ? (
        <button onClick={speech.resume} className={speechBtn} title="Resume" aria-label="Resume reading">
          <Play className="w-3.5 h-3.5" />
        </button>
      ) : (
        <button onClick={speech.pause} className={speechBtn} title="Pause" aria-label="Pause reading">
          <Pause className="w-3.5 h-3.5" />
        </button>
      )}
      <button onClick={speech.stop} className={speechBtn} title="Stop" aria-label="Stop reading">
        <Square className="w-3.5 h-3.5" />
      </button>
    </div>
  )
}

function Sources({ sources }) {
  if (!sources?.length) return null
  return (
    <div className="w-full mt-1 px-3 py-2 rounded-xl bg-[var(--surface-glass-25)] border border-[var(--border-subtle)]">
      <span className="block text-[9px] font-bold tracking-wider uppercase text-[var(--text-subtle)] mb-1">Sources</span>
      <ul className="space-y-0.5">
        {sources.map(s => (
          <li key={s.id} className="text-[10px] text-[var(--text-muted)] leading-snug">
            <span className="font-mono text-[var(--accent)]">[{s.id}]</span>{' '}
            {s.title || s.citation} · {pageLabel(s)}
          </li>
        ))}
      </ul>
    </div>
  )
}

function StatusNote({ msg }) {
  let text = null
  if (msg.status === 'failed' && msg.warnings?.some(w => w.type === 'stopped')) text = msg.text ? 'Stopped before it finished.' : 'Stopped before any answer was written.'
  else if (msg.status === 'failed') text = msg.text ? 'The answer was interrupted before it finished.' : 'No answer was produced. Please try again.'
  else if (msg.warnings?.some(w => w.type === 'uncited')) text = 'This answer cites no sources. Check it against the papers.'
  if (!text) return null
  return <span className="text-[10px] text-[var(--danger)] px-1">{text}</span>
}

function MessageBubble({ msg, speech }) {
  // The answer's bubble appears with its first words; until then the "searching" indicator shows.
  if (msg.sender === 'ai' && msg.streaming && !msg.text) return null

  const bubble = (
    <div className={`px-4 py-3 rounded-2xl leading-relaxed text-xs ${
      msg.sender === 'user'
        ? 'bg-[var(--accent-soft)] border border-[var(--accent-border-20)] text-[var(--text)] rounded-br-sm'
        : 'bg-[var(--chip-fill)] border border-[var(--border-subtle)] text-[var(--text)] rounded-bl-sm whitespace-pre-wrap'
    }`}>
      {msg.text}
    </div>
  )

  return (
    <div
      className={`flex gap-3 ${msg.sender === 'user' ? 'justify-end' : 'justify-start'}`}
    >
      {msg.sender === 'ai' && (
        <div className="w-8 h-8 rounded-full bg-[var(--chip-fill)] border border-[var(--border-strong)] flex items-center justify-center shadow-md">
          <Bot className="w-4 h-4 text-[var(--accent)]" />
        </div>
      )}

      {msg.sender === 'ai' ? (
        <div className="max-w-[75%] flex flex-col items-start gap-1">
          {bubble}
          <Sources sources={msg.sources} />
          <StatusNote msg={msg} />
          {!msg.streaming && msg.text && (
            <div className="flex items-center gap-0.5">
              <CopyButton msg={msg} />
              {speech?.supported && <SpeechControls msg={msg} speech={speech} />}
            </div>
          )}
        </div>
      ) : (
        <div className="max-w-[75%] flex flex-col items-end gap-1">
          {bubble}
          {msg.text && <CopyButton msg={msg} />}
        </div>
      )}

      {msg.sender === 'user' && (
        <div className="w-8 h-8 rounded-full bg-[var(--accent-soft)] border border-[var(--accent-border-20)] flex items-center justify-center shadow-md">
          <User className="w-4 h-4 text-[var(--accent)]" />
        </div>
      )}
    </div>
  )
}

export default MessageBubble
