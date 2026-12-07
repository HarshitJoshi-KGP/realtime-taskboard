import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errorMessage } from '../services/api'
import { Board, User } from '../types'

interface Props {
  user: User
  onLogout: () => void
}

export default function BoardList({ user, onLogout }: Props) {
  const [boards, setBoards] = useState<Board[]>([])
  const [title, setTitle] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    try {
      const data = await api.getBoards()
      setBoards(data)
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const create = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim()) return
    try {
      const board = await api.createBoard({ title: title.trim() })
      setBoards((prev) => [board, ...prev])
      setTitle('')
      setError('')
    } catch (e) {
      setError(errorMessage(e, 'Could not create board'))
    }
  }

  return (
    <div style={{ maxWidth: 900, margin: '0 auto', padding: '2rem 1rem' }}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 32 }}>
        <div>
          <h1 style={{ fontSize: '1.5rem' }}>My Boards</h1>
          <p style={{ color: '#94a3b8', fontSize: 14 }}>Signed in as {user.username}</p>
        </div>
        <button onClick={onLogout} style={btnSecondary}>Logout</button>
      </header>

      <form onSubmit={create} style={{ display: 'flex', gap: 8, marginBottom: 32 }}>
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="New board title…"
          style={inputStyle}
        />
        <button type="submit" style={btnPrimary}>Create</button>
      </form>

      {error && <p style={{ color: '#f87171', marginBottom: 16 }}>{error}</p>}

      {loading ? (
        <p>Loading boards…</p>
      ) : boards.length === 0 ? (
        <p style={{ color: '#64748b' }}>No boards yet. Create one above.</p>
      ) : (
        <div style={{ display: 'grid', gap: 12 }}>
          {boards.map((b) => (
            <Link
              key={b.id}
              to={`/boards/${b.id}`}
              style={{
                display: 'block',
                padding: '16px 20px',
                background: '#1e293b',
                borderRadius: 12,
                textDecoration: 'none',
                color: '#e2e8f0',
                border: '1px solid #334155',
              }}
            >
              <div style={{ fontWeight: 600, fontSize: 17 }}>{b.title}</div>
              {b.description && <div style={{ color: '#94a3b8', fontSize: 14, marginTop: 4 }}>{b.description}</div>}
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}

const inputStyle: React.CSSProperties = {
  flex: 1,
  padding: '10px 14px',
  borderRadius: 8,
  border: '1px solid #334155',
  background: '#0f172a',
  color: '#e2e8f0',
  fontSize: 15,
}

const btnPrimary: React.CSSProperties = {
  padding: '10px 18px',
  borderRadius: 8,
  border: 'none',
  background: '#3b82f6',
  color: 'white',
  fontWeight: 600,
  cursor: 'pointer',
}

const btnSecondary: React.CSSProperties = {
  padding: '8px 14px',
  borderRadius: 8,
  border: '1px solid #475569',
  background: 'transparent',
  color: '#94a3b8',
  cursor: 'pointer',
}
