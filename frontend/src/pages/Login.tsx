import { useState } from 'react'
import { api } from '../services/api'
import { User } from '../types'

interface Props {
  onLogin: (token: string, user: User) => void
}

export default function Login({ onLogin }: Props) {
  const [isRegister, setIsRegister] = useState(false)
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      if (isRegister) {
        await api.register({ email, username, password })
        // auto login after register
        const data = await api.login(email, password)
        onLogin(data.access_token, data.user)
      } else {
        const data = await api.login(email, password)
        onLogin(data.access_token, data.user)
      }
    } catch (err: any) {
      setError(err.detail || 'Something went wrong')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={styles.container}>
      <div style={styles.card}>
        <h1 style={styles.title}>Realtime TaskBoard</h1>
        <p style={styles.subtitle}>{isRegister ? 'Create an account' : 'Sign in to continue'}</p>

        <form onSubmit={submit} style={styles.form}>
          {isRegister && (
            <input
              style={styles.input}
              placeholder="Username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
          )}
          <input
            style={styles.input}
            type="email"
            placeholder="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
          <input
            style={styles.input}
            type="password"
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            minLength={6}
          />
          {error && <div style={styles.error}>{error}</div>}
          <button style={styles.button} disabled={loading}>
            {loading ? '…' : isRegister ? 'Register' : 'Sign In'}
          </button>
        </form>

        <p style={styles.switch}>
          {isRegister ? 'Already have an account?' : "Don't have an account?"}{' '}
          <button style={styles.link} onClick={() => setIsRegister(!isRegister)}>
            {isRegister ? 'Sign in' : 'Register'}
          </button>
        </p>
      </div>
    </div>
  )
}

const styles: Record<string, React.CSSProperties> = {
  container: {
    minHeight: '100vh',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    background: 'linear-gradient(135deg, #0f172a 0%, #1e293b 100%)',
  },
  card: {
    background: '#1e293b',
    padding: '2.5rem',
    borderRadius: 16,
    width: '100%',
    maxWidth: 400,
    boxShadow: '0 25px 50px -12px rgba(0,0,0,0.5)',
  },
  title: { fontSize: '1.75rem', fontWeight: 700, marginBottom: 4 },
  subtitle: { color: '#94a3b8', marginBottom: 24 },
  form: { display: 'flex', flexDirection: 'column', gap: 12 },
  input: {
    padding: '12px 14px',
    borderRadius: 8,
    border: '1px solid #334155',
    background: '#0f172a',
    color: '#e2e8f0',
    fontSize: 15,
  },
  button: {
    marginTop: 8,
    padding: '12px',
    borderRadius: 8,
    border: 'none',
    background: '#3b82f6',
    color: 'white',
    fontWeight: 600,
    cursor: 'pointer',
    fontSize: 15,
  },
  error: { color: '#f87171', fontSize: 14 },
  switch: { marginTop: 20, textAlign: 'center', color: '#94a3b8', fontSize: 14 },
  link: { background: 'none', border: 'none', color: '#60a5fa', cursor: 'pointer', fontSize: 14 },
}
