import { useState, useEffect } from 'react'
import { Routes, Route, Navigate, useNavigate } from 'react-router-dom'
import { User } from './types'
import { clearSession, loadUser, saveSession } from './lib/session'
import Login from './pages/Login'
import BoardList from './pages/BoardList'
import BoardView from './pages/BoardView'
import JoinDemo from './pages/JoinDemo'

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const navigate = useNavigate()

  useEffect(() => {
    setUser(loadUser())
    setLoading(false)
  }, [])

  const handleLogin = (token: string, user: User) => {
    saveSession(token, user)
    setUser(user)
    navigate('/')
  }

  // Demo people live in this tab only, so two tabs can be two different people.
  const handleDemo = (token: string, user: User, boardId: number, partnerLink?: string) => {
    saveSession(token, user, { partnerLink })
    setUser(user)
    navigate(`/boards/${boardId}`, { replace: true })
  }

  const handleLogout = () => {
    clearSession()
    setUser(null)
    navigate('/login')
  }

  if (loading) return <div style={{ padding: 40, textAlign: 'center' }}>Loading…</div>

  return (
    <Routes>
      <Route path="/login" element={user ? <Navigate to="/" /> : <Login onLogin={handleLogin} onDemo={handleDemo} />} />
      <Route path="/join-demo" element={<JoinDemo onJoin={handleDemo} />} />
      <Route
        path="/"
        element={user ? <BoardList user={user} onLogout={handleLogout} /> : <Navigate to="/login" />}
      />
      <Route
        path="/boards/:id"
        element={user ? <BoardView user={user} onLogout={handleLogout} /> : <Navigate to="/login" />}
      />
    </Routes>
  )
}
