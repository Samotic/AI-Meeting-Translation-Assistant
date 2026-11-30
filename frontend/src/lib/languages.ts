import type { LanguageCode } from '../types/api'

export interface LanguageOption {
  code: LanguageCode
  name: string
  /** Name of the language in that language. */
  nativeName: string
}

export const LANGUAGES: readonly LanguageOption[] = [
  { code: 'en', name: 'English', nativeName: 'English' },
  { code: 'tr', name: 'Turkish', nativeName: 'Türkçe' },
]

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
 */
export function selectLanguage(
  pair: LanguagePair,
  side: 'source' | 'target',
  code: LanguageCode,
): LanguagePair {
  const other = side === 'source' ? pair.target : pair.source
  if (code === other) return swapPair(pair)
  return side === 'source' ? { ...pair, source: code } : { ...pair, target: code }
}
