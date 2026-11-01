import { useState, useEffect, useCallback, useRef } from 'react'
import { getSpeechStatus, downloadSpeechModel, transcribe } from '../api/speech.js'

// Records from the microphone and has the backend's local Whisper model transcribe it.
// The audio goes only to OmniFront's own backend on this PC, never to an online service.
const MAX_SECONDS = 60
const POLL_MS = 2000

export const DICTATION = { IDLE: 'idle', RECORDING: 'recording', TRANSCRIBING: 'transcribing' }

function micErrorMessage(err) {
  if (err?.name === 'NotAllowedError' || err?.name === 'SecurityError') {
    return 'Microphone access was blocked. Allow it in the browser to use voice dictation.'
  }
  if (err?.name === 'NotFoundError' || err?.name === 'OverconstrainedError') {
    return 'No microphone was found. Connect one and try again.'
  }
  if (err?.name === 'NotReadableError') return 'The microphone is being used by another app.'
  return "Couldn't start the microphone. Please try again."
}

export default function useDictation({ onText, onError, onSuccess } = {}) {
  const [state, setState] = useState(DICTATION.IDLE)
  const [speech, setSpeech] = useState(null)       // speech model status from the backend
  const recorder = useRef(null)
  const stopTimer = useRef(null)
  const callbacks = useRef({ onText, onError, onSuccess })

  useEffect(() => {
    callbacks.current = { onText, onError, onSuccess }
  }, [onText, onError, onSuccess])

  const wasDownloading = useRef(false)

  const refresh = useCallback(async () => {
    try {
      const next = await getSpeechStatus()
      if (wasDownloading.current && !next.downloading) {
        if (next.installed) callbacks.current.onSuccess?.('Speech model downloaded. Voice dictation is ready.')
        else if (next.error) callbacks.current.onError?.(next.error)
      }
      wasDownloading.current = next.downloading
      setSpeech(next)
    } catch {
      // Status is informational; the mic button still reports errors when used.
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  useEffect(() => {
    if (!speech?.downloading) return
    const timer = setInterval(refresh, POLL_MS)
    return () => clearInterval(timer)
  }, [speech?.downloading, refresh])

  const download = useCallback(async () => {
    try {
      const next = await downloadSpeechModel()
      wasDownloading.current = next.downloading
      setSpeech(next)
    } catch (err) {
      callbacks.current.onError?.(err.message)
      refresh()
    }
  }, [refresh])

  const stop = useCallback(() => {
    clearTimeout(stopTimer.current)
    if (recorder.current?.state === 'recording') recorder.current.stop()
  }, [])

  const start = useCallback(async () => {
    if (recorder.current) return
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      callbacks.current.onError?.("This browser can't record audio.")
      return
    }
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (err) {
      callbacks.current.onError?.(micErrorMessage(err))
      return
    }

    const rec = new MediaRecorder(stream)
    const chunks = []
    rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data) }
    rec.onstop = async () => {
      stream.getTracks().forEach(t => t.stop())
      recorder.current = null
      setState(DICTATION.TRANSCRIBING)
      try {
        const text = await transcribe(new Blob(chunks, { type: rec.mimeType || 'audio/webm' }))
        if (text) callbacks.current.onText?.(text)
        else callbacks.current.onError?.("Didn't catch any speech. Try again a little closer to the microphone.")
      } catch (err) {
        callbacks.current.onError?.(err.message)
      } finally {
        setState(DICTATION.IDLE)
      }
    }
    recorder.current = rec
    rec.start()
    setState(DICTATION.RECORDING)
    stopTimer.current = setTimeout(stop, MAX_SECONDS * 1000)
  }, [stop])

  // Release the microphone if the page unmounts mid-recording.
  useEffect(() => () => {
    clearTimeout(stopTimer.current)
    const rec = recorder.current
    if (rec) {
      rec.onstop = null
      if (rec.state === 'recording') rec.stop()
      rec.stream.getTracks().forEach(t => t.stop())
    }
  }, [])

  return { state, speech, start, stop, download, refresh, maxSeconds: MAX_SECONDS }
}
