import { Home } from 'lucide-react'
import { ButtonLink } from '../components/ui/Button'

export function NotFoundPage() {
  return (
    <div className="grid place-items-center py-24 text-center">
      <p className="font-mono text-sm text-cyan">404</p>
      <h1 className="mt-2 text-2xl font-semibold">Page not found</h1>
      <p className="mt-2 text-sm text-muted">The page you are looking for does not exist.</p>
      <ButtonLink to="/" variant="primary" className="mt-6" icon={<Home aria-hidden className="size-4" />}>
        Back to dashboard
      </ButtonLink>
    </div>
  )
}
