// Offline voice dictation: the backend's local Whisper model turns recordings into text.
import { request, upload } from './client.js'

export const getSpeechStatus = () => request('/speech').then(d => d.speech)

export const downloadSpeechModel = () => request('/speech/download', { method: 'POST' }).then(d => d.speech)

/** Sends a recording (a Blob from MediaRecorder) and resolves to the transcribed text. */
export const transcribe = (audio, { signal } = {}) => upload('/transcribe', audio, { signal }).then(d => d.text)
