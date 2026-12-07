/**
 * Pure board-state helpers. Everything here is a plain function over plain data so
 * it can be unit-tested without React. The UI applies real-time events with
 * `applyEvent` instead of refetching the whole board on every change.
 */
import { BoardDetail, Card, List, Member } from '../types'

export type ListWithCards = Omit<List, 'cards'> & { cards: Card[] }
export type BoardState = Omit<BoardDetail, 'lists'> & { lists: ListWithCards[] }

const byPosition = <T extends { position: number }>(a: T, b: T) => a.position - b.position

export function normalizeBoard(b: BoardDetail): BoardState {
  return {
    ...b,
    lists: [...b.lists]
      .sort(byPosition)
      .map((l) => ({ ...l, cards: [...(l.cards ?? [])].sort(byPosition) })),
  }
}

/** Fractional indexing: a position strictly between two neighbours (either may be absent). */
export function positionBetween(before: number | null, after: number | null): number {
  if (before === null && after === null) return 1
  if (before === null) return after! > 0 ? after! / 2 : after! - 1
  if (after === null) return before + 1
  return (before + after) / 2
}

/**
 * Where a card dropped at `index` of a list should land.
 * `index` is a slot in the list *as rendered* (including the card being dragged);
 * returns null when the drop would not change anything.
 */
export function computeDrop(
  listCards: Card[],
  movingId: number,
  index: number,
): { position: number; noop: boolean } {
  const origIdx = listCards.findIndex((c) => c.id === movingId)
  const others = listCards.filter((c) => c.id !== movingId)
  const slot = origIdx >= 0 && origIdx < index ? index - 1 : index // removing it shifts later slots up
  const clamped = Math.max(0, Math.min(slot, others.length))
  const before = clamped > 0 ? others[clamped - 1].position : null
  const after = clamped < others.length ? others[clamped].position : null
  return { position: positionBetween(before, after), noop: origIdx >= 0 && origIdx === clamped }
}

export function findCard(state: BoardState, cardId: number): Card | undefined {
  for (const l of state.lists) {
    const c = l.cards.find((x) => x.id === cardId)
    if (c) return c
  }
  return undefined
}

export function removeCard(state: BoardState, cardId: number): BoardState {
  return { ...state, lists: state.lists.map((l) => ({ ...l, cards: l.cards.filter((c) => c.id !== cardId) })) }
}

/** Insert or replace a card (possibly moving it between lists). Ignores stale versions. */
export function upsertCard(state: BoardState, card: Card): BoardState {
  const existing = findCard(state, card.id)
  if (existing && existing.version > card.version) return state
  const without = removeCard(state, card.id)
  return {
    ...without,
    lists: without.lists.map((l) =>
      l.id === card.list_id ? { ...l, cards: [...l.cards, card].sort(byPosition) } : l,
    ),
  }
}

/** Optimistic local move; the server response / echo event later replaces it. */
export function moveCardLocally(state: BoardState, cardId: number, listId: number, position: number): BoardState {
  const card = findCard(state, cardId)
  if (!card) return state
  const without = removeCard(state, cardId)
  return {
    ...without,
    lists: without.lists.map((l) =>
      l.id === listId ? { ...l, cards: [...l.cards, { ...card, list_id: listId, position }].sort(byPosition) } : l,
    ),
  }
}

export function upsertList(state: BoardState, list: List): BoardState {
  const existing = state.lists.find((l) => l.id === list.id)
  if (existing && existing.version > list.version) return state
  const merged: ListWithCards = { ...list, cards: existing?.cards ?? [] }
  const lists = existing ? state.lists.map((l) => (l.id === list.id ? merged : l)) : [...state.lists, merged]
  return { ...state, lists: lists.sort(byPosition) }
}

export function addMember(members: Member[], member: Member): Member[] {
  return members.some((m) => m.user_id === member.user_id) ? members : [...members, member]
}

/** Apply a server-sent board event. Unknown events are ignored (state returned unchanged). */
export function applyEvent(state: BoardState, msg: any): BoardState {
  switch (msg?.type) {
    case 'card.created':
    case 'card.updated':
    case 'card.moved':
      return upsertCard(state, msg.data)
    case 'card.deleted':
      return removeCard(state, msg.card_id)
    case 'list.created':
    case 'list.updated':
      return upsertList(state, msg.data)
    case 'list.deleted':
      return { ...state, lists: state.lists.filter((l) => l.id !== msg.list_id) }
    case 'board.updated':
      return { ...state, title: msg.data.title, description: msg.data.description, updated_at: msg.data.updated_at }
    case 'member.added':
      return { ...state, members: addMember(state.members, msg.data) }
    case 'member.removed':
      return {
        ...state,
        members: state.members.filter((m) => m.user_id !== msg.user_id),
        lists: state.lists.map((l) => ({
          ...l,
          cards: l.cards.map((c) => (c.assignee_id === msg.user_id ? { ...c, assignee_id: null, assignee: null } : c)),
        })),
      }
    default:
      return state
  }
}

/** Presence: `presence` is a full snapshot, join/leave are deltas. */
export function applyPresence(online: number[], msg: any): number[] {
  switch (msg?.type) {
    case 'presence':
      return [...msg.users]
    case 'presence.join':
      return online.includes(msg.user_id) ? online : [...online, msg.user_id]
    case 'presence.leave':
      return online.filter((id) => id !== msg.user_id)
    default:
      return online
  }
}

export function describeActivity(a: { action: string; meta: Record<string, any> | null }): string {
  const title = a.meta?.title ? ` “${a.meta.title}”` : ''
  switch (a.action) {
    case 'card.created': return `created card${title}`
    case 'card.updated': return 'edited a card'
    case 'card.moved': return 'moved a card'
    case 'card.deleted': return `deleted card${title}`
    case 'list.created': return `created list${title}`
    case 'list.updated': return 'edited a list'
    case 'list.deleted': return `deleted list${title}`
    case 'board.updated': return 'updated the board'
    case 'member.added': return `added a ${a.meta?.role ?? 'member'}`
    case 'member.removed': return 'removed a member'
    default: return a.action.replace('.', ' ')
  }
}
