import { beforeEach, describe, expect, it, vi } from 'vitest'
import { clearSession, demoLink, getPartnerLink, getToken, loadUser, parseDemoLink, saveSession } from './session'

const store = () => {
  const m = new Map<string, string>()
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) }
}
const user = (id: number, username: string) =>
  ({ id, username, email: `${username}@x.com`, full_name: null, is_active: true, created_at: '' })
const ben = { access_token: 'ben.jwt', token_type: 'bearer', user: user(2, 'Ben#1 & %') }

beforeEach(() => {
  vi.stubGlobal('localStorage', store())
  vi.stubGlobal('sessionStorage', store())
})

describe('session', () => {
  it('lets a demo person use a tab without signing out the normal account', () => {
    saveSession('mine', user(9, 'harshit'))
    saveSession('demo', user(1, 'Asha'), {})
    expect([getToken(), loadUser()?.username]).toEqual(['demo', 'Asha'])
    clearSession()
    expect([getToken(), loadUser()?.username]).toEqual(['mine', 'harshit'])
    clearSession()
    expect([getToken(), loadUser()]).toEqual([null, null])
  })

  it('carries the second person in the link, whatever is in the name', () => {
    const link = demoLink(ben as any, 7)
    expect(link.startsWith('/join-demo#')).toBe(true)
    expect(parseDemoLink(link.slice(link.indexOf('#')))).toEqual({ token: 'ben.jwt', user: ben.user, boardId: 7 })
  })

  it('refuses a broken link', () => {
    for (const bad of ['', '#', '#%', '#{}', '#%7B%22token%22%3A1%7D']) expect(parseDemoLink(bad)).toBeNull()
  })

  it('offers the second person only on the demo board', () => {
    saveSession('demo', user(1, 'Asha'), { partnerLink: demoLink(ben as any, 7) })
    expect(getPartnerLink(7)).toContain('/join-demo#')
    expect(getPartnerLink(8)).toBeNull()
  })
})
