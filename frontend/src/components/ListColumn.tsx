import { useState } from 'react'
import { Card } from '../types'
import { ListWithCards } from '../lib/boardState'

interface Props {
  list: ListWithCards
  canEdit: boolean
  canAdmin: boolean
  draggingId: number | null
  onDragStart: (cardId: number) => void
  onDragEnd: () => void
  onDropCard: (listId: number, index: number) => void
  onOpenCard: (card: Card) => void
  onAddCard: (listId: number, title: string) => Promise<void>
  onRename: (list: ListWithCards, title: string) => Promise<void>
  onDelete: (list: ListWithCards) => void
}

const initials = (name?: string) => (name ?? '?').slice(0, 2).toUpperCase()

export default function ListColumn(p: Props) {
  const { list, canEdit, canAdmin, draggingId } = p
  const [dropIndex, setDropIndex] = useState<number | null>(null)
  const [adding, setAdding] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [renaming, setRenaming] = useState(false)
  const [draftTitle, setDraftTitle] = useState(list.title)

  const submitCard = async () => {
    const title = newTitle.trim()
    if (!title) return
    setNewTitle('')
    await p.onAddCard(list.id, title)
  }

  const submitRename = async () => {
    setRenaming(false)
    const title = draftTitle.trim()
    if (title && title !== list.title) await p.onRename(list, title)
    else setDraftTitle(list.title)
  }

  const overCard = (e: React.DragEvent, index: number) => {
    if (draggingId === null || !canEdit) return
    e.preventDefault()
    e.stopPropagation()
    const rect = e.currentTarget.getBoundingClientRect()
    setDropIndex(e.clientY < rect.top + rect.height / 2 ? index : index + 1)
  }

  return (
    <section
      className={`list${dropIndex !== null ? ' list-drop' : ''}`}
      onDragOver={(e) => {
        if (draggingId === null || !canEdit) return
        e.preventDefault()
        if (dropIndex === null) setDropIndex(list.cards.length)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setDropIndex(null)
      }}
      onDrop={(e) => {
        if (draggingId === null || !canEdit) return
        e.preventDefault()
        const index = dropIndex ?? list.cards.length
        setDropIndex(null)
        p.onDropCard(list.id, index)
      }}
    >
      <header className="list-header">
        {renaming ? (
          <input
            className="input"
            autoFocus
            value={draftTitle}
            onChange={(e) => setDraftTitle(e.target.value)}
            onBlur={submitRename}
            onKeyDown={(e) => {
              if (e.key === 'Enter') submitRename()
              if (e.key === 'Escape') {
                setDraftTitle(list.title)
                setRenaming(false)
              }
            }}
          />
        ) : (
          <h2
            className="list-title"
            title={canEdit ? 'Double-click to rename' : undefined}
            onDoubleClick={() => canEdit && setRenaming(true)}
          >
            {list.title} <span className="count">{list.cards.length}</span>
          </h2>
        )}
        {canAdmin && (
          <button className="icon-btn" aria-label={`Delete list ${list.title}`} onClick={() => p.onDelete(list)}>
            ✕
          </button>
        )}
      </header>

      <div className="cards">
        {list.cards.map((card, i) => (
          <div key={card.id}>
            {dropIndex === i && draggingId !== card.id && <div className="drop-indicator" />}
            <article
              className={`card${draggingId === card.id ? ' card-dragging' : ''}`}
              draggable={canEdit}
              tabIndex={0}
              onDragStart={(e) => {
                e.dataTransfer.effectAllowed = 'move'
                e.dataTransfer.setData('text/plain', String(card.id)) // required by Firefox
                p.onDragStart(card.id)
              }}
              onDragEnd={() => {
                setDropIndex(null)
                p.onDragEnd()
              }}
              onDragOver={(e) => overCard(e, i)}
              onClick={() => p.onOpenCard(card)}
              onKeyDown={(e) => e.key === 'Enter' && p.onOpenCard(card)}
            >
              <div className="card-title">{card.title}</div>
              {card.description && <div className="card-desc">{card.description}</div>}
              <div className="card-meta">
                {card.due_date && <span className="badge">📅 {new Date(card.due_date).toLocaleDateString()}</span>}
                {card.assignee && (
                  <span className="avatar avatar-sm" title={card.assignee.username}>
                    {initials(card.assignee.username)}
                  </span>
                )}
              </div>
            </article>
          </div>
        ))}
        {dropIndex === list.cards.length && <div className="drop-indicator" />}
      </div>

      {canEdit &&
        (adding ? (
          <div className="add-card">
            <input
              className="input"
              autoFocus
              value={newTitle}
              placeholder="Card title…"
              onChange={(e) => setNewTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') submitCard()
                if (e.key === 'Escape') setAdding(false)
              }}
            />
            <div className="row">
              <button className="btn btn-primary" onClick={submitCard}>Add</button>
              <button className="btn" onClick={() => setAdding(false)}>Done</button>
            </div>
          </div>
        ) : (
          <button className="btn btn-ghost" onClick={() => setAdding(true)}>+ Add card</button>
        ))}
    </section>
  )
}
