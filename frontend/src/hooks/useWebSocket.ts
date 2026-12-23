import { useEffect, useRef, useState } from 'react'
import { getToken } from '../lib/session'

export type WsStatus = 'connecting' | 'live' | 'offline'

const HEARTBEAT_MS = 25_000
const WS_POLICY_VIOLATION = 1008

/**
 * Board WebSocket with first-message authentication (the JWT is never put in the URL),
 * a heartbeat, and jittered exponential-backoff reconnects.
 *
 * - `onMessage` receives every server event except the auth ack and pongs.
 * - `onSynced` fires every time the socket is (re)authenticated so the caller can refetch
 *   whatever it missed while disconnected, including events between its first REST load
 *   and the socket coming up.
 * - Close code 1008 (auth failure / removed from board) stops reconnecting.
 */
export function useWebSocket(
  boardId: number | null,
  onMessage: (msg: any) => void,
  onSynced?: () => void,
): WsStatus {
  const [status, setStatus] = useState<WsStatus>('connecting')
  const messageRef = useRef(onMessage)
  const syncedRef = useRef(onSynced)
  messageRef.current = onMessage
  syncedRef.current = onSynced

  useEffect(() => {
    if (!boardId) return

    let cancelled = false
    let ws: WebSocket | null = null
    let heartbeat: ReturnType<typeof setInterval> | undefined
    let retry: ReturnType<typeof setTimeout> | undefined
    let attempts = 0

    const connect = () => {
      const token = getToken()
      if (!token) {
        setStatus('offline')
        return
      }
      setStatus('connecting')
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
      const socket = new WebSocket(`${scheme}://${window.location.host}/api/v1/ws/boards/${boardId}`)
      ws = socket

      socket.onopen = () => socket.send(JSON.stringify({ type: 'auth', token }))

      socket.onmessage = (ev) => {
        let data: any
        try {
          data = JSON.parse(ev.data)
        } catch {
          return
        }
        if (data.type === 'authenticated') {
          attempts = 0
          setStatus('live')
          heartbeat = setInterval(() => socket.readyState === WebSocket.OPEN && socket.send('ping'), HEARTBEAT_MS)
          syncedRef.current?.()
          return
        }
        if (data.type !== 'pong') messageRef.current(data)
      }

      socket.onclose = (ev) => {
        clearInterval(heartbeat)
        if (cancelled) return
        if (ev.code === WS_POLICY_VIOLATION) {
          setStatus('offline')
          return
        }
        setStatus('connecting')
        const backoff = Math.min(1000 * 2 ** attempts, 15_000) * (0.75 + Math.random() * 0.5)
        attempts += 1
        retry = setTimeout(connect, backoff)
      }

      socket.onerror = () => socket.close()
    }

    connect()
    return () => {
      cancelled = true
      clearInterval(heartbeat)
      clearTimeout(retry)
      ws?.close()
    }
  }, [boardId])

  return status
}
