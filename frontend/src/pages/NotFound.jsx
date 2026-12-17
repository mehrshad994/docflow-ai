import { Link } from 'react-router-dom'
import Icon from '../icons'

export default function NotFound() {
  return (
    <div className="empty page">
      <Icon name="search" />
      <h3>404 — nothing here</h3>
      <p>The page you are looking for does not exist in this workspace.</p>
      <Link to="/" className="btn btn-gold">
        Back to dashboard
      </Link>
    </div>
  )
}
