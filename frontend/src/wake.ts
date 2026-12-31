/** Wake phrases — mirror of backend/app/core/wake.py + pet matcher.
 *  Phrase must start the utterance; the rest is a follow-up command. */
export const WAKE_PHRASES: [string, 'hey' | 'home'][] = [
  ['daddy is home', 'home'],
  ['daddys home', 'home'],
  ['ultron wake up', 'hey'],
  ['wake up ultron', 'hey'],
  ['hey ultron', 'hey'],
]

export const WAKE_REPLIES: Record<'hey' | 'home', string> = {
  home: 'Welcome home, Sir. ULTRON is online.',
  hey: 'At your service, Sir.',
}

export function normalizeWakeText(text: string): string {
  return (text || '')
    .toLowerCase()
    .replace(/[’']/g, '')
    .replace(/[^a-z0-9\u0b80-\u0bff ]+/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .join(' ')
}

export function matchWake(text: string): { kind: 'hey' | 'home'; command: string } | null {
  const norm = normalizeWakeText(text)
  if (!norm) return null
  for (const [phrase, kind] of WAKE_PHRASES) {
    if (norm === phrase) return { kind, command: '' }
    if (norm.startsWith(phrase + ' ')) {
      return { kind, command: norm.slice(phrase.length).trim() }
    }
  }
  return null
}
