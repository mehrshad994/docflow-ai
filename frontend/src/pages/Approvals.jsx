import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { formatBytes, formatRelative } from '../format'
import Icon from '../icons'
import { EmptyState, Spinner, StatusBadge, TypeBadge, useToast } from '../ui'

export default function Approvals() {
  const navigate = useNavigate()
  const toast = useToast()
  const [items, setItems] = useState(null)

  useEffect(() => {
    let cancelled = false
    api('/approvals/pending')
      .then((data) => !cancelled && setItems(data))
      .catch((err) => {
        if (!cancelled) {
          setItems([])
          toast.error('Could not load the review queue', err.message)
        }
      })
    return () => {
      cancelled = true
    }
  }, [toast])

  if (items === null) {
    return (
      <div className="panel panel-pad">
        <Spinner label="Loading review queue…" />
      </div>
    )
  }

  return (
    <div className="stagger">
      {items.length > 0 ? (
        <div className="banner banner-info" style={{ alignItems: 'center' }}>
          <Icon name="checkCircle" />
          <div>
            <b>
              {items.length} document{items.length === 1 ? '' : 's'}
            </b>{' '}
            {items.length === 1 ? 'is' : 'are'} waiting for a human decision. Open one to inspect
            the extraction evidence, validation findings and duplicate status before approving or
            rejecting it.
          </div>
        </div>
      ) : null}

      <div className="panel" style={{ overflow: 'hidden' }}>
        {items.length === 0 ? (
          <EmptyState icon="checkCircle" title="The queue is clear">
            Nothing needs your attention right now. Uploaded documents appear here as soon as the
            pipeline flags them for review.
          </EmptyState>
        ) : (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Size</th>
                  <th>Waiting since</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {items.map((doc) => (
                  <tr key={doc.id} onClick={() => navigate(`/documents/${doc.id}`)}>
                    <td>
                      <div className="file-cell">
                        <div className="file-icon">
                          <Icon name="file" />
                        </div>
                        <div style={{ minWidth: 0 }}>
                          <div className="file-name">{doc.original_filename}</div>
                          <div className="file-meta">{doc.page_count} page(s)</div>
                        </div>
                      </div>
                    </td>
                    <td>
                      <TypeBadge type={doc.document_type} />
                    </td>
                    <td>
                      <StatusBadge status={doc.processing_status} />
                    </td>
                    <td className="mono muted">{formatBytes(doc.file_size)}</td>
                    <td className="muted small">{formatRelative(doc.created_at)}</td>
                    <td className="right">
                      <span className="btn btn-sm">
                        Review <Icon name="chevronRight" />
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
