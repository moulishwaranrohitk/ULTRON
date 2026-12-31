import { api } from './api'

/** ULTRON spoken voice.
 *
 * Primary: backend /api/tts (edge-tts neural voices — Ryan by default,
 * Tamil voices auto-selected for Tamil script; needs internet, no API
 * key). Fallback: the browser/app built-in speechSynthesis so ULTRON
 * still speaks offline, just with a plainer voice.
 */
let currentAudio: HTMLAudioElement | null = null
let currentUrl: string | null = null

export interface SpeakOptions {
  voice?: string
  onStart?: () => void
  onEnd?: () => void
  onNote?: (note: string) => void
}

export function stopSpeaking() {
  if (currentAudio) {
    currentAudio.pause()
    currentAudio = null
  }
  if (currentUrl) {
    URL.revokeObjectURL(currentUrl)
    currentUrl = null
  }
  try { window.speechSynthesis?.cancel() } catch { /* noop */ }
}

function fallbackSpeak(text: string, opts: SpeakOptions) {
  if (!('speechSynthesis' in window)) {
    opts.onNote?.('Voice unavailable here, Sir — no neural voice (internet?) and no built-in speech.')
    opts.onEnd?.()
    return
  }
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text.slice(0, 1200))
  u.lang = /[\u0b80-\u0bff]/.test(text) ? 'ta-IN' : 'en-GB'
  u.onstart = () => opts.onStart?.()
  u.onend = () => opts.onEnd?.()
  u.onerror = () => opts.onEnd?.()
  window.speechSynthesis.speak(u)
}

export async function speakText(text: string, opts: SpeakOptions = {}) {
  const clean = (text || '').trim()
  if (!clean) return
  stopSpeaking()
  try {
    const blob = await api.tts(clean, opts.voice)
    const url = URL.createObjectURL(blob)
    const audio = new Audio(url)
    currentAudio = audio
    currentUrl = url
    audio.onplay = () => opts.onStart?.()
    audio.onended = () => { stopSpeaking(); opts.onEnd?.() }
    audio.onerror = () => { stopSpeaking(); fallbackSpeak(clean, opts) }
    await audio.play()
  } catch {
    // Offline / voice service unreachable / autoplay blocked: plain voice.
    fallbackSpeak(clean, opts)
  }
}
