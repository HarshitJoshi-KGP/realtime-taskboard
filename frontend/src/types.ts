export type Role = 'owner' | 'admin' | 'member' | 'viewer'

export interface User {
  id: number
  email: string
  username: string
  full_name: string | null
  is_active: boolean
  created_at: string
}

export interface UserBrief {
  id: number
  username: string
  full_name: string | null
}

export interface Board {
  id: number
  title: string
  description: string | null
  owner_id: number
  created_at: string
  updated_at: string
}

export interface Card {
  id: number
  list_id: number
  title: string
  description: string | null
  position: number
  assignee_id: number | null
  due_date: string | null
  version: number
  created_at: string
  updated_at: string
  assignee?: UserBrief | null
}

export interface List {
  id: number
  board_id: number
  title: string
  position: number
  version: number
  created_at: string
  updated_at: string
  cards?: Card[]
}

export interface Member {
  id: number
  board_id: number
  user_id: number
  role: Role
  joined_at: string
  user: UserBrief | null
}

export interface BoardDetail extends Board {
  lists: List[]
  members: Member[]
}

export interface Activity {
  id: number
  board_id: number
  actor_id: number
  action: string
  entity_type: string
  entity_id: number | null
  meta: Record<string, any> | null
  created_at: string
  actor?: { id: number; username: string } | null
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: User
}

/** Two signed-in people on one private board. */
export interface DemoSession {
  board_id: number
  you: AuthResponse
  partner: AuthResponse
}
