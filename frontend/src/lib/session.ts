import { AuthResponse, User } from '../types'

/**
 * Who is signed in. A normal login is kept in localStorage and shared by every tab. A demo person is
 * kept in sessionStorage, which belongs to one tab, so two tabs can be two different people.
 */
const KEYS = ['token', 'user', 'partnerLink'] as const

const read = (key: string): string | null => sessionStorage.getItem(key) ?? localStorage.getItem(key)

export const getToken = (): string | null => read('token')

export function loadUser(): User | null {
  const user = read('user')
  return getToken() && user ? JSON.parse(user) : null
}

export function saveSession(token: string, user: User, demo?: { partnerLink?: string }): void {
  const store = demo ? sessionStorage : localStorage
  store.setItem('token', token)
  store.setItem('user', JSON.stringify(user))
  if (demo?.partnerLink) store.setItem('partnerLink', demo.partnerLink)
}

/** Signs out this tab's person: the demo one if there is one, otherwise the normal login. */
export function clearSession(): void {
  const store = sessionStorage.getItem('token') ? sessionStorage : localStorage
  KEYS.forEach((k) => store.removeItem(k))
}

/** The part after # never leaves the browser, so the token stays out of server logs. */
export function demoLink(partner: AuthResponse, boardId: number): string {
  const data = JSON.stringify({ token: partner.access_token, user: partner.user, boardId })
  return `/join-demo#${encodeURIComponent(data)}`
}

export function parseDemoLink(hash: string): { token: string; user: User; boardId: number } | null {
  try {
    const d = JSON.parse(decodeURIComponent(hash.replace(/^#/, '')))
    return typeof d.token === 'string' && Number.isInteger(d.boardId) && typeof d.user?.id === 'number' ? d : null
  } catch {
    return null
  }
}

export function getPartnerLink(boardId: number): string | null {
  const link = sessionStorage.getItem('partnerLink')
  return link && parseDemoLink(link.slice(link.indexOf('#')))?.boardId === boardId ? link : null
}
