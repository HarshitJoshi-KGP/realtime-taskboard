import { describe, expect, it } from 'vitest'
import {
  applyEvent,
  applyPresence,
  BoardState,
  computeDrop,
  describeActivity,
  moveCardLocally,
  normalizeBoard,
  positionBetween,
  upsertCard,
} from './boardState'
import { BoardDetail, Card, List } from '../types'

const ts = '2026-01-01T00:00:00Z'
const card = (id: number, list_id: number, position: number, version = 1, extra: Partial<Card> = {}): Card => ({
  id, list_id, title: `c${id}`, description: null, position, assignee_id: null, due_date: null,
  version, created_at: ts, updated_at: ts, ...extra,
})
const list = (id: number, position: number, cards: Card[] = [], version = 1): List => ({
  id, board_id: 1, title: `l${id}`, position, version, created_at: ts, updated_at: ts, cards,
})
const detail = (lists: List[]): BoardDetail => ({
  id: 1, title: 'B', description: null, owner_id: 1, created_at: ts, updated_at: ts, lists,
  members: [{ id: 1, board_id: 1, user_id: 1, role: 'owner', joined_at: ts, user: { id: 1, username: 'a', full_name: null } }],
})
const make = (): BoardState =>
  normalizeBoard(detail([list(2, 2, [card(21, 2, 1)]), list(1, 1, [card(12, 1, 2), card(11, 1, 1)])]))
const ids = (s: BoardState, listId: number) => s.lists.find((l) => l.id === listId)!.cards.map((c) => c.id)

describe('normalizeBoard', () => {
  it('sorts lists and cards by position', () => {
    const s = make()
    expect(s.lists.map((l) => l.id)).toEqual([1, 2])
    expect(ids(s, 1)).toEqual([11, 12])
  })
  it('tolerates lists without cards', () => {
    const s = normalizeBoard(detail([{ ...list(1, 1), cards: undefined }]))
    expect(s.lists[0].cards).toEqual([])
  })
})

describe('positionBetween', () => {
  it('handles empty, head, tail and middle', () => {
    expect(positionBetween(null, null)).toBe(1)
    expect(positionBetween(null, 4)).toBe(2)
    expect(positionBetween(3, null)).toBe(4)
    expect(positionBetween(1, 2)).toBe(1.5)
  })
  it('stays valid when the first card sits at or below zero', () => {
    expect(positionBetween(null, 0)).toBeLessThan(0)
    expect(positionBetween(null, -1)).toBeLessThan(-1)
  })
})

describe('computeDrop', () => {
  const cards = [card(1, 1, 1), card(2, 1, 2), card(3, 1, 3)]
  it('drops between two neighbours in another list', () => {
    expect(computeDrop(cards, 99, 1)).toEqual({ position: 1.5, noop: false })
  })
  it('drops at the end and at the start', () => {
    expect(computeDrop(cards, 99, 3).position).toBe(4)
    expect(computeDrop(cards, 99, 0).position).toBe(0.5)
  })
  it('drops into an empty list', () => {
    expect(computeDrop([], 99, 0)).toEqual({ position: 1, noop: false })
  })
  it('compensates for the dragged card when moving down inside the same list', () => {
    // [1,2,3], drag card 1 to slot 3 (after card 3, as rendered) => ends after 3
    expect(computeDrop(cards, 1, 3).position).toBe(4)
    // drag card 1 to slot 2 (between 2 and 3)
    expect(computeDrop(cards, 1, 2).position).toBe(2.5)
  })
  it('moving up inside the same list needs no compensation', () => {
    expect(computeDrop(cards, 3, 1).position).toBe(1.5)
  })
  it('flags drops that would not change anything', () => {
    expect(computeDrop(cards, 2, 1).noop).toBe(true) // just above itself
    expect(computeDrop(cards, 2, 2).noop).toBe(true) // just below itself
    expect(computeDrop(cards, 2, 0).noop).toBe(false)
  })
})

describe('card events', () => {
  it('moveCardLocally moves across lists in order', () => {
    const s = moveCardLocally(make(), 11, 2, 1.5)
    expect(ids(s, 1)).toEqual([12])
    expect(ids(s, 2)).toEqual([21, 11])
  })
  it('card.created adds, and is idempotent when the echo arrives after the API response', () => {
    let s = make()
    const c = card(30, 1, 5)
    s = applyEvent(s, { type: 'card.created', data: c })
    s = applyEvent(s, { type: 'card.created', data: c })
    expect(ids(s, 1)).toEqual([11, 12, 30])
  })
  it('card.moved relocates a card between lists', () => {
    const s = applyEvent(make(), { type: 'card.moved', data: card(11, 2, 0.5, 2) })
    expect(ids(s, 1)).toEqual([12])
    expect(ids(s, 2)).toEqual([11, 21])
  })
  it('ignores stale versions so a late echo cannot undo newer data', () => {
    const newer = upsertCard(make(), card(11, 1, 1, 5, { title: 'new' }))
    const after = applyEvent(newer, { type: 'card.updated', data: card(11, 1, 1, 3, { title: 'old' }) })
    expect(after.lists[0].cards[0].title).toBe('new')
  })
  it('card.deleted removes it', () => {
    expect(ids(applyEvent(make(), { type: 'card.deleted', card_id: 11 }), 1)).toEqual([12])
  })
})

describe('list / board / member events', () => {
  it('list.created appends in position order, list.updated keeps cards', () => {
    let s = applyEvent(make(), { type: 'list.created', data: list(3, 0.5) })
    expect(s.lists.map((l) => l.id)).toEqual([3, 1, 2])
    s = applyEvent(s, { type: 'list.updated', data: { ...list(1, 1, [], 2), title: 'renamed' } })
    expect(s.lists.find((l) => l.id === 1)!.title).toBe('renamed')
    expect(ids(s, 1)).toEqual([11, 12])
  })
  it('list.deleted drops the list and its cards', () => {
    expect(applyEvent(make(), { type: 'list.deleted', list_id: 1 }).lists.map((l) => l.id)).toEqual([2])
  })
  it('board.updated changes title', () => {
    expect(applyEvent(make(), { type: 'board.updated', data: { title: 'T', description: 'd', updated_at: ts } }).title).toBe('T')
  })
  it('member.added is idempotent; member.removed also unassigns their cards', () => {
    const m = { id: 2, board_id: 1, user_id: 7, role: 'member' as const, joined_at: ts, user: null }
    let s = applyEvent(make(), { type: 'member.added', data: m })
    s = applyEvent(s, { type: 'member.added', data: m })
    expect(s.members).toHaveLength(2)
    s = upsertCard(s, card(11, 1, 1, 2, { assignee_id: 7 }))
    s = applyEvent(s, { type: 'member.removed', user_id: 7 })
    expect(s.members).toHaveLength(1)
    expect(s.lists[0].cards[0].assignee_id).toBeNull()
  })
  it('unknown events leave state untouched', () => {
    const s = make()
    expect(applyEvent(s, { type: 'nope' })).toBe(s)
  })
})

describe('presence', () => {
  it('snapshot replaces, join adds once, leave removes', () => {
    let o = applyPresence([], { type: 'presence', users: [1, 2] })
    o = applyPresence(o, { type: 'presence.join', user_id: 3 })
    o = applyPresence(o, { type: 'presence.join', user_id: 3 })
    expect(o).toEqual([1, 2, 3])
    expect(applyPresence(o, { type: 'presence.leave', user_id: 2 })).toEqual([1, 3])
  })
})

describe('describeActivity', () => {
  it('includes titles where known and falls back gracefully', () => {
    expect(describeActivity({ action: 'card.created', meta: { title: 'Ship it' } })).toBe('created card “Ship it”')
    expect(describeActivity({ action: 'card.moved', meta: null })).toBe('moved a card')
    expect(describeActivity({ action: 'weird.thing', meta: null })).toBe('weird thing')
  })
})
