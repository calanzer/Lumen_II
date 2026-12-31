import { Download, FileSearch, FileText, LayoutTemplate, ScrollText, Settings, Upload, Users } from 'lucide-react'
import type { User } from '@/lib/types'

export const NAV = [
  { to: '/import', label: 'Import', icon: Upload },
  { to: '/clients', label: 'Clients', icon: Users },
  { to: '/review', label: 'Review data', icon: FileSearch },
  { to: '/generate', label: 'Generate', icon: FileText },
  { to: '/export', label: 'Export', icon: Download },
  { to: '/templates', label: 'Templates', icon: LayoutTemplate },
  { to: '/settings', label: 'Settings', icon: Settings },
] as const

const ADMIN_NAV = [{ to: '/activity', label: 'Activity log', icon: ScrollText }] as const

export const navFor = (role: User['role'] | undefined) => (role === 'admin' ? [...NAV, ...ADMIN_NAV] : NAV)

/** The sidebar links that really mean "this step for the period I'm working on". */
const PERIOD_STEPS = ['/review', '/generate', '/export']

/** Whether a sidebar link is the current page: `/review` also covers `/periods/<id>/review`. */
export function isNavActive(to: string, pathname: string): boolean {
  if (pathname === to || pathname.startsWith(`${to}/`)) return true
  return PERIOD_STEPS.includes(to) && /^\/periods\/[^/]+\//.test(pathname) && pathname.endsWith(to)
}

/** Screens that need the room: side-by-side editing, settings, the activity log, and the grid of client cards. */
export const isWidePage = (pathname: string) =>
  pathname.startsWith('/periods/') || ['/clients', '/templates', '/settings', '/activity'].includes(pathname)
