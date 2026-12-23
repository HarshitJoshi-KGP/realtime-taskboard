import { Activity, AuthResponse, Board, BoardDetail, Card, DemoSession, List, Member, Role, User } from '../types'
import { clearSession, getToken } from '../lib/session'

const API = '/api/v1'

/** Error thrown for every non-2xx response. `detail` is always a human-readable string. */
export class ApiError extends Error {
  status: number
  detail: string
  /** The raw `detail` payload from the server (e.g. `{ message, current }` for 409s). */
  data: any

  constructor(status: number, data: any) {
    const detail = describe(data)
    super(detail)
    this.status = status
    this.detail = detail
    this.data = data
  }

  /** The server's current copy of the entity, present on 409 version conflicts. */
  get current(): any | undefined {
    return this.status === 409 ? this.data?.current : undefined
  }
}

function describe(data: any): string {
  if (typeof data === 'string') return data
  if (Array.isArray(data)) {
    return data.map((e) => [e?.loc?.slice(1).join('.'), e?.msg].filter(Boolean).join(': ')).join('; ')
  }
  return data?.message || 'Something went wrong'
}

export function errorMessage(e: unknown, fallback = 'Something went wrong'): string {
  return e instanceof ApiError ? e.detail : fallback
}

async function parse(res: Response): Promise<never | any> {
  if (res.ok) return res.status === 204 ? undefined : res.json()
  const body = await res.json().catch(() => ({ detail: res.statusText }))
  // An expired or revoked token: drop the session instead of failing silently.
  if (res.status === 401 && getToken()) {
    clearSession()
    window.location.assign('/login')
  }
  throw new ApiError(res.status, body?.detail ?? body)
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string>),
  }
  if (token) headers['Authorization'] = `Bearer ${token}`
  return parse(await fetch(`${API}${path}`, { ...options, headers }))
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
})

export const api = {
  register: (data: { email: string; username: string; password: string; full_name?: string }) =>
    request<User>('/auth/register', json('POST', data)),

  login: async (email: string, password: string): Promise<AuthResponse> => {
    const form = new URLSearchParams({ username: email, password })
    const res = await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: form,
    })
    return parse(res)
  },

  demoEnabled: () => request<{ enabled: boolean }>('/demo').then((d) => d.enabled),
  startDemo: () => request<DemoSession>('/demo', json('POST')),

  getBoards: () => request<Board[]>('/boards'),
  getBoard: (id: number) => request<BoardDetail>(`/boards/${id}`),
  createBoard: (data: { title: string; description?: string }) => request<Board>('/boards', json('POST', data)),

  createList: (boardId: number, data: { title: string }) =>
    request<List>(`/boards/${boardId}/lists`, json('POST', data)),
  updateList: (boardId: number, listId: number, data: { title?: string; position?: number; version: number }) =>
    request<List>(`/boards/${boardId}/lists/${listId}`, json('PATCH', data)),
  deleteList: (boardId: number, listId: number) =>
    request<void>(`/boards/${boardId}/lists/${listId}`, json('DELETE')),

  createCard: (boardId: number, listId: number, data: { title: string; description?: string }) =>
    request<Card>(`/boards/${boardId}/lists/${listId}/cards`, json('POST', data)),
  updateCard: (
    boardId: number,
    cardId: number,
    data: Partial<Pick<Card, 'title' | 'description' | 'assignee_id' | 'due_date'>> & { version: number },
  ) => request<Card>(`/boards/${boardId}/cards/${cardId}`, json('PATCH', data)),
  moveCard: (boardId: number, cardId: number, data: { list_id: number; position: number; version: number }) =>
    request<Card>(`/boards/${boardId}/cards/${cardId}/move`, json('POST', data)),
  deleteCard: (boardId: number, cardId: number) =>
    request<void>(`/boards/${boardId}/cards/${cardId}`, json('DELETE')),

  addMember: (boardId: number, data: { email: string; role: Role }) =>
    request<Member>(`/boards/${boardId}/members`, json('POST', data)),
  removeMember: (boardId: number, userId: number) =>
    request<void>(`/boards/${boardId}/members/${userId}`, json('DELETE')),

  getActivities: (boardId: number, cursor?: number) =>
    request<Activity[]>(`/boards/${boardId}/activities${cursor ? `?cursor=${cursor}` : ''}`),
}
