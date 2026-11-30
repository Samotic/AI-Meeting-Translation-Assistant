import { useState } from 'react'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import { ApiContext, createApi } from './api'
import { ToastProvider } from './components/ui/Toast'
import { routes } from './routes'
import type { MeetingApi } from './types/api'

const router = createBrowserRouter(routes)

export default function App({ api: injected }: { api?: MeetingApi }) {
  const [api] = useState(() => injected ?? createApi())
  return (
    <ApiContext.Provider value={api}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </ApiContext.Provider>
  )
}
