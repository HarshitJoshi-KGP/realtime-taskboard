import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { parseDemoLink } from '../lib/session'
import { User } from '../types'

interface Props {
  onJoin: (token: string, user: User, boardId: number) => void
}

/** Opened in a second tab by "open this board as Ben". */
export default function JoinDemo({ onJoin }: Props) {
  const [demo] = useState(() => parseDemoLink(window.location.hash))

  useEffect(() => {
    if (demo) onJoin(demo.token, demo.user, demo.boardId) // replaces this address, token included
  }, [])

  if (demo) return <div className="center-screen">Opening the board…</div>
  return (
    <div className="center-screen">
      <p>This demo link is not complete.</p>
      <Link to="/login">Start a new demo</Link>
    </div>
  )
}
