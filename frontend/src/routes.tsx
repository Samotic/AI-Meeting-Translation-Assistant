import type { RouteObject } from 'react-router-dom'
import { AppShell } from './components/layout/AppShell'
import { DashboardPage } from './pages/DashboardPage'
import { HistoryPage } from './pages/HistoryPage'
import { LiveMeetingPage } from './pages/LiveMeetingPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { SettingsPage } from './pages/SettingsPage'
import { TranscriptPage } from './pages/TranscriptPage'

export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: 'meeting', element: <LiveMeetingPage /> },
      { path: 'history', element: <HistoryPage /> },
      { path: 'history/:sessionId', element: <TranscriptPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
