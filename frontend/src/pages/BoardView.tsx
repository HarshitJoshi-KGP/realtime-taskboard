import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError, errorMessage } from '../services/api'
import { useWebSocket } from '../hooks/useWebSocket'
import { Activity, Card, User } from '../types'
import {
  BoardState,
  ListWithCards,
  applyEvent,
  applyPresence,
  computeDrop,
  findCard,
  moveCardLocally,
  normalizeBoard,
  removeCard,
  upsertCard,
  upsertList,
} from '../lib/boardState'
import ListColumn from '../components/ListColumn'
import CardModal from '../components/CardModal'
import MembersPanel from '../components/MembersPanel'
import ActivityFeed from '../components/ActivityFeed'
import { getPartnerLink } from '../lib/session'
import { Toasts, useToasts } from '../components/Toasts'

interface Props {
  user: User
  onLogout: () => void
}

type Tab = 'activity' | 'members'

export default function BoardView({ user, onLogout }: Props) {
  const boardId = Number(useParams<{ id: string }>().id)
  const navigate = useNavigate()
  const { toasts, push, dismiss } = useToasts()

  const [board, setBoard] = useState<BoardState | null>(null)
  const [activities, setActivities] = useState<Activity[]>([])
  const [online, setOnline] = useState<number[]>([])
  const [fatal, setFatal] = useState('')
  const [tab, setTab] = useState<Tab>('activity')
  const [openCard, setOpenCard] = useState<Card | null>(null)
  const [draggingId, setDraggingId] = useState<number | null>(null)
  const [newListTitle, setNewListTitle] = useState('')
  const partnerLink = getPartnerLink(boardId)
  const activityTimer = useRef<ReturnType<typeof setTimeout>>()

  const loadActivities = useCallback(async () => {
    try {
      setActivities(await api.getActivities(boardId))
    } catch {
      /* the feed is non-essential */
    }
  }, [boardId])

  const load = useCallback(async () => {
    try {
      setBoard(normalizeBoard(await api.getBoard(boardId)))
      setFatal('')
      loadActivities()
    } catch (e) {
      setFatal(errorMessage(e, 'Failed to load board'))
    }
  }, [boardId, loadActivities])

  useEffect(() => {
    load()
    return () => clearTimeout(activityTimer.current)
  }, [load])

  // --- real-time ---------------------------------------------------------------
  const onMessage = useCallback(
    (msg: any) => {
      if (msg.type?.startsWith('presence')) {
        setOnline((o) => applyPresence(o, msg))
        return
      }
      if (msg.type === 'member.removed' && msg.user_id === user.id) {
        push('You were removed from this board', 'error')
        navigate('/')
        return
      }
      setBoard((b) => (b ? applyEvent(b, msg) : b))
      clearTimeout(activityTimer.current) // coalesce bursts into one refetch
      activityTimer.current = setTimeout(loadActivities, 400)
    },
    [loadActivities, navigate, push, user.id],
  )
  const wsStatus = useWebSocket(boardId, onMessage, load) // refetch on every (re)connect

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpenCard(null)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // --- permissions -------------------------------------------------------------
  const me = board?.members.find((m) => m.user_id === user.id)
  const canEdit = me?.role === 'owner' || me?.role === 'admin' || me?.role === 'member'
  const canAdmin = me?.role === 'owner' || me?.role === 'admin'
  const onlineMembers = useMemo(
    () => (board?.members ?? []).filter((m) => online.includes(m.user_id)),
    [board?.members, online],
  )

  // --- actions -----------------------------------------------------------------
  const guard = useCallback(
    async (fn: () => Promise<void>) => {
      try {
        await fn()
      } catch (e) {
        if (e instanceof ApiError && e.current) {
          // Someone else got there first: show their version instead of ours.
          const current = e.current
          setBoard((b) => (b ? ('list_id' in current ? upsertCard(b, current) : upsertList(b, current)) : b))
          push('That item was just changed by someone else — showing the latest version', 'info')
        } else {
          push(errorMessage(e), 'error')
          load()
        }
      }
    },
    [load, push],
  )

  const createList = (e: React.FormEvent) => {
    e.preventDefault()
    const title = newListTitle.trim()
    if (!title) return
    setNewListTitle('')
    guard(async () => {
      const list = await api.createList(boardId, { title })
      setBoard((b) => (b ? upsertList(b, list) : b))
    })
  }

  const addCard = (listId: number, title: string) =>
    guard(async () => {
      const card = await api.createCard(boardId, listId, { title })
      setBoard((b) => (b ? upsertCard(b, card) : b))
    })

  const renameList = (list: ListWithCards, title: string) =>
    guard(async () => {
      const updated = await api.updateList(boardId, list.id, { title, version: list.version })
      setBoard((b) => (b ? upsertList(b, updated) : b))
    })

  const deleteList = (list: ListWithCards) => {
    const n = list.cards.length
    const warning = n ? `Delete “${list.title}” and its ${n} card${n === 1 ? '' : 's'}?` : `Delete “${list.title}”?`
    if (!window.confirm(warning)) return
    guard(async () => {
      await api.deleteList(boardId, list.id)
      setBoard((b) => (b ? { ...b, lists: b.lists.filter((l) => l.id !== list.id) } : b))
    })
  }

  const dropCard = (listId: number, index: number) => {
    const cardId = draggingId
    setDraggingId(null)
    if (!board || cardId === null) return
    const card = findCard(board, cardId)
    const target = board.lists.find((l) => l.id === listId)
    if (!card || !target) return

    const { position, noop } = computeDrop(target.cards, cardId, index)
    if (noop && card.list_id === listId) return

    setBoard(moveCardLocally(board, cardId, listId, position)) // optimistic
    guard(async () => {
      const moved = await api.moveCard(boardId, cardId, { list_id: listId, position, version: card.version })
      setBoard((b) => (b ? upsertCard(b, moved) : b))
    })
  }

  // --- render ------------------------------------------------------------------
  if (fatal) {
    return (
      <div className="center-screen">
        <p>{fatal}</p>
        <Link to="/">← Back to boards</Link>
      </div>
    )
  }
  if (!board) return <div className="center-screen">Loading board…</div>

  return (
    <div className="board-page">
      <header className="topbar">
        <div className="row">
          <Link to="/" className="muted-link">← Boards</Link>
          <h1>{board.title}</h1>
          {me && <span className="badge">{me.role}</span>}
        </div>
        <div className="row">
          <div className="avatars" aria-label="Online now">
            {onlineMembers.map((m) => (
              <span key={m.user_id} className="avatar" title={`${m.user?.username} (online)`}>
                {(m.user?.username ?? '?').slice(0, 2).toUpperCase()}
              </span>
            ))}
          </div>
          <span className={`pill pill-${wsStatus}`}>
            {wsStatus === 'live' ? 'Live' : wsStatus === 'connecting' ? 'Reconnecting…' : 'Offline'}
          </span>
          <span className="muted">{user.username}</span>
          <button className="btn" onClick={onLogout}>Logout</button>
        </div>
      </header>

      {wsStatus === 'offline' && (
        <div className="banner banner-warn banner-top">
          Live updates are off. <button className="link" onClick={() => window.location.reload()}>Reload</button> or sign in again.
        </div>
      )}
      {partnerLink && (
        <div className="banner banner-info banner-top">
          You are Asha. To see live updates, <a className="link" href={partnerLink} target="_blank" rel="noopener">open this board as Ben</a> in a
          second window and put the two side by side.
        </div>
      )}
      {!canEdit && me && <div className="banner banner-info banner-top">You have view-only access to this board.</div>}

      <div className="board-body">
        <main className="canvas">
          {board.lists.map((list) => (
            <ListColumn
              key={list.id}
              list={list}
              canEdit={!!canEdit}
              canAdmin={!!canAdmin}
              draggingId={draggingId}
              onDragStart={setDraggingId}
              onDragEnd={() => setDraggingId(null)}
              onDropCard={dropCard}
              onOpenCard={setOpenCard}
              onAddCard={addCard}
              onRename={renameList}
              onDelete={deleteList}
            />
          ))}
          {canEdit && (
            <form className="list list-new" onSubmit={createList}>
              <input className="input" value={newListTitle} onChange={(e) => setNewListTitle(e.target.value)} placeholder="New list…" />
              <button className="btn btn-primary" type="submit">Add list</button>
            </form>
          )}
        </main>

        <aside className="sidebar">
          <div className="tabs" role="tablist">
            {(['activity', 'members'] as Tab[]).map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} className={`tab${tab === t ? ' tab-on' : ''}`} onClick={() => setTab(t)}>
                {t === 'activity' ? 'Activity' : `Members (${board.members.length})`}
              </button>
            ))}
          </div>
          {tab === 'activity' ? (
            <ActivityFeed activities={activities} />
          ) : (
            <MembersPanel boardId={boardId} me={me} members={board.members} online={online} onError={(t) => push(t, 'error')} />
          )}
        </aside>
      </div>

      {openCard && (
        <CardModal
          key={openCard.id}
          boardId={boardId}
          card={openCard}
          members={board.members}
          canEdit={!!canEdit}
          onClose={() => setOpenCard(null)}
          onSaved={(c) => setBoard((b) => (b ? upsertCard(b, c) : b))}
          onDeleted={(id) => setBoard((b) => (b ? removeCard(b, id) : b))}
        />
      )}
      <Toasts toasts={toasts} onDismiss={dismiss} />
    </div>
  )
}
