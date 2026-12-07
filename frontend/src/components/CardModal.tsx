import { useState } from 'react'
import { api, ApiError, errorMessage } from '../services/api'
import { Card, Member } from '../types'

interface Props {
  boardId: number
  card: Card
  members: Member[]
  canEdit: boolean
  onClose: () => void
  onSaved: (card: Card) => void
  onDeleted: (cardId: number) => void
}

const toDateInput = (iso: string | null) => (iso ? iso.slice(0, 10) : '')

export default function CardModal({ boardId, card, members, canEdit, onClose, onSaved, onDeleted }: Props) {
  // The draft is based on the version we opened; if someone else saves first the
  // server answers 409 and we offer to load their version rather than overwrite it.
  const [base, setBase] = useState(card)
  const [title, setTitle] = useState(card.title)
  const [description, setDescription] = useState(card.description ?? '')
  const [assignee, setAssignee] = useState<number | null>(card.assignee_id)
  const [due, setDue] = useState(toDateInput(card.due_date))
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState<Card | null>(null)
  const [busy, setBusy] = useState(false)

  const save = async () => {
    const changes: Record<string, unknown> = {}
    if (title.trim() !== base.title) changes.title = title.trim()
    if ((description || null) !== base.description) changes.description = description || null
    if (assignee !== base.assignee_id) changes.assignee_id = assignee
    if (due !== toDateInput(base.due_date)) changes.due_date = due ? new Date(`${due}T00:00:00Z`).toISOString() : null
    if (!title.trim()) return setError('Title is required')
    if (Object.keys(changes).length === 0) return onClose()

    setBusy(true)
    setError('')
    try {
      onSaved(await api.updateCard(boardId, base.id, { ...changes, version: base.version }))
      onClose()
    } catch (e) {
      if (e instanceof ApiError && e.current) setConflict(e.current as Card)
      else setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  const loadLatest = () => {
    if (!conflict) return
    setBase(conflict)
    setTitle(conflict.title)
    setDescription(conflict.description ?? '')
    setAssignee(conflict.assignee_id)
    setDue(toDateInput(conflict.due_date))
    onSaved(conflict)
    setConflict(null)
  }

  const remove = async () => {
    if (!window.confirm(`Delete “${base.title}”?`)) return
    try {
      await api.deleteCard(boardId, base.id)
      onDeleted(base.id)
      onClose()
    } catch (e) {
      setError(errorMessage(e))
    }
  }

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label="Card details">
        <label className="field">
          <span>Title</span>
          <input className="input" value={title} disabled={!canEdit} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field">
          <span>Description</span>
          <textarea
            className="input"
            rows={5}
            value={description}
            disabled={!canEdit}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        <div className="row">
          <label className="field grow">
            <span>Assignee</span>
            <select
              className="input"
              value={assignee ?? ''}
              disabled={!canEdit}
              onChange={(e) => setAssignee(e.target.value ? Number(e.target.value) : null)}
            >
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>{m.user?.username ?? `User ${m.user_id}`}</option>
              ))}
            </select>
          </label>
          <label className="field grow">
            <span>Due date</span>
            <input className="input" type="date" value={due} disabled={!canEdit} onChange={(e) => setDue(e.target.value)} />
          </label>
        </div>

        {conflict && (
          <div className="banner banner-warn">
            Someone else changed this card while you were editing.{' '}
            <button className="link" onClick={loadLatest}>Load their version</button>
          </div>
        )}
        {error && <div className="banner banner-error">{error}</div>}

        <div className="row modal-actions">
          {canEdit && <button className="btn btn-danger" onClick={remove}>Delete</button>}
          <span className="grow" />
          <button className="btn" onClick={onClose}>{canEdit ? 'Cancel' : 'Close'}</button>
          {canEdit && <button className="btn btn-primary" disabled={busy || !!conflict} onClick={save}>Save</button>}
        </div>
      </div>
    </div>
  )
}
