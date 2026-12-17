import type { LanguageCode } from '../types/api'

export interface LanguageOption {
  code: LanguageCode
  name: string
  /** Name of the language in that language. */
  nativeName: string
  /** Written right to left. */
  rtl?: boolean
}

export const LANGUAGES: readonly LanguageOption[] = [
  { code: 'en', name: 'English', nativeName: 'English' },
  { code: 'tr', name: 'Turkish', nativeName: 'Türkçe' },
  { code: 'fa', name: 'Persian (Farsi)', nativeName: 'فارسی', rtl: true },
]

/** Text direction for a language's text ("auto" for unknown codes). */
export function textDir(code: string | null | undefined): 'rtl' | 'ltr' | 'auto' {
  const l = LANGUAGES.find((x) => x.code === code)
  return l ? (l.rtl ? 'rtl' : 'ltr') : 'auto'
}

export function nativeName(code: string | null | undefined): string {
  return LANGUAGES.find((l) => l.code === code)?.nativeName ?? languageName(code)
}

export function languageName(code: string | null | undefined): string {
  return LANGUAGES.find((l) => l.code === code)?.name ?? (code ? code.toUpperCase() : 'Unknown')
}

export function isLanguageCode(value: string): value is LanguageCode {
  return LANGUAGES.some((l) => l.code === value)
}

export interface LanguagePair {
  source: LanguageCode
  target: LanguageCode
}

/** Swap source and target. */
export function swapPair(pair: LanguagePair): LanguagePair {
  return { source: pair.target, target: pair.source }
}

/**
 * Change one side of the pair. Translating a language into itself is not
 * useful, so choosing the language already on the other side swaps them.
 * Every meeting pairs English with one other language (the server's summary,
 * questions and reports read the English side), so choosing a non-English
 * language puts English on the other side.
 */
export function selectLanguage(
  pair: LanguagePair,
  side: 'source' | 'target',
  code: LanguageCode,
): LanguagePair {
  const other = side === 'source' ? pair.target : pair.source
  if (code === other) return swapPair(pair)
  const next = side === 'source' ? { ...pair, source: code } : { ...pair, target: code }
  if (next.source !== 'en' && next.target !== 'en') {
    return side === 'source' ? { ...next, target: 'en' } : { ...next, source: 'en' }
  }
  return next
}
