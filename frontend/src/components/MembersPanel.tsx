import { useState } from 'react'
import { api, errorMessage } from '../services/api'
import { Member, Role } from '../types'

interface Props {
  boardId: number
  me: Member | undefined
  members: Member[]
  online: number[]
  onError: (text: string) => void
}

export default function MembersPanel({ boardId, me, members, online, onError }: Props) {
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<Role>('member')
  const [busy, setBusy] = useState(false)
  const isOwner = me?.role === 'owner'
  const canManage = isOwner || me?.role === 'admin'

  const add = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!email.trim()) return
    setBusy(true)
    try {
      await api.addMember(boardId, { email: email.trim(), role }) // the member.added event updates the list
      setEmail('')
    } catch (err) {
      onError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const remove = async (m: Member) => {
    if (!window.confirm(`Remove ${m.user?.username ?? 'this member'} from the board?`)) return
    try {
      await api.removeMember(boardId, m.user_id)
    } catch (err) {
      onError(errorMessage(err))
    }
  }

  const removable = (m: Member) => canManage && m.role !== 'owner' && (isOwner || m.role !== 'admin')

  return (
    <div className="members">
      <ul className="member-list">
        {members.map((m) => (
          <li key={m.user_id} className="member">
            <span className={`dot ${online.includes(m.user_id) ? 'dot-on' : ''}`} title={online.includes(m.user_id) ? 'Online' : 'Offline'} />
            <span className="grow">{m.user?.username ?? `User ${m.user_id}`}</span>
            <span className="badge">{m.role}</span>
            {removable(m) && (
              <button className="icon-btn" aria-label={`Remove ${m.user?.username}`} onClick={() => remove(m)}>✕</button>
            )}
          </li>
        ))}
      </ul>

      {canManage && (
        <form className="invite" onSubmit={add}>
          <input
            className="input"
            type="email"
            placeholder="Invite by email…"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <div className="row">
            <select className="input grow" value={role} onChange={(e) => setRole(e.target.value as Role)}>
              <option value="member">Member</option>
              <option value="viewer">Viewer</option>
              {isOwner && <option value="admin">Admin</option>}
            </select>
            <button className="btn btn-primary" disabled={busy}>Add</button>
          </div>
        </form>
      )}
    </div>
  )
}
