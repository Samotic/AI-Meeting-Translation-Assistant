export type Reachability = 'checking' | 'online' | 'offline'

/** "local:base.en" → "Local · base.en", "groq" → "Groq (cloud)". */
export function providerName(value: string | null | undefined): string {
  if (!value) return 'Not configured'
  const [kind, model] = value.split(':')
  const name = kind === 'groq' ? 'Groq (cloud)' : kind === 'local' ? 'Local' : kind === 'mock' ? 'Mock' : kind
  return model ? `${name} · ${model}` : name
}
