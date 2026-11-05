// What the copy button puts on the clipboard, kept free of React so it can be unit-tested.

export function pageLabel(source) {
  const { page_start: start, page_end: end } = source
  if (start == null) return 'page unknown'
  return end != null && end !== start ? `pp. ${start}–${end}` : `p. ${start}`
}

// An answer's [E1]-style markers mean nothing on their own, so its sources are copied with it.
export function copyTextFor(msg) {
  const text = (msg.text || '').trim()
  if (msg.sender !== 'ai' || !msg.sources?.length) return text
  const lines = msg.sources.map(s => `[${s.id}] ${s.title || s.citation} · ${pageLabel(s)}`)
  return `${text}\n\nSources:\n${lines.join('\n')}`
}

// The Clipboard API needs a secure context (localhost counts); fall back to the old
// textarea trick if a packaged build ever runs without one.
export async function copyToClipboard(text) {
  if (globalThis.isSecureContext && navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text)
    return
  }
  const area = document.createElement('textarea')
  area.value = text
  area.setAttribute('readonly', '')
  area.style.position = 'fixed'
  area.style.opacity = '0'
  document.body.appendChild(area)
  area.select()
  const ok = document.execCommand('copy')
  area.remove()
  if (!ok) throw new Error('copy failed')
}
