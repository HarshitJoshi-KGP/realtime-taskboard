import { useCallback, useState } from 'react'

export interface Toast {
  id: number
  text: string
  kind: 'error' | 'info'
}

let nextId = 1

export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([])
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), [])
  const push = useCallback(
    (text: string, kind: Toast['kind'] = 'info') => {
      const id = nextId++
      setToasts((t) => [...t.slice(-3), { id, text, kind }])
      setTimeout(() => dismiss(id), 5000)
    },
    [dismiss],
  )
  return { toasts, push, dismiss }
}

export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast-${t.kind}`} onClick={() => onDismiss(t.id)}>
          {t.text}
        </div>
      ))}
    </div>
  )
}
