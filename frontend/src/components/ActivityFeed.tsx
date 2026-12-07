import { Activity } from '../types'
import { describeActivity } from '../lib/boardState'

export default function ActivityFeed({ activities }: { activities: Activity[] }) {
  if (activities.length === 0) return <p className="muted">No activity yet</p>
  return (
    <ul className="activity">
      {activities.map((a) => (
        <li key={a.id}>
          <strong>{a.actor?.username ?? 'Someone'}</strong> {describeActivity(a)}
          <time>{new Date(a.created_at).toLocaleString()}</time>
        </li>
      ))}
    </ul>
  )
}
