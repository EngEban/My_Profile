import { useEffect, useRef } from 'react'

type Props = {
  open: boolean
  title: string
  message: string
  confirmLabel?: string
  busy?: boolean
  error?: string
  onCancel: () => void
  onConfirm: () => void
}

/** In-app confirmation (replaces window.confirm, which some browsers
 * suppress and which cannot show busy/error state). */
export default function ConfirmDialog({ open, title, message, confirmLabel = 'Delete', busy = false, error = '', onCancel, onConfirm }: Props) {
  const confirmRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (open) confirmRef.current?.focus()
  }, [open])
  if (!open) return null
  return (
    <div className="modal-backdrop confirm-backdrop" onMouseDown={e => { if (e.target === e.currentTarget && !busy) onCancel() }}>
      <div className="confirm-dialog" role="alertdialog" aria-modal="true" aria-label={title}>
        <h2>{title}</h2>
        <p>{message}</p>
        {error && <div className="alert alert-error" role="alert">{error}</div>}
        <div className="confirm-actions">
          <button type="button" className="button button-secondary" disabled={busy} onClick={onCancel}>Cancel</button>
          <button type="button" ref={confirmRef} className="button button-danger-solid" disabled={busy} onClick={onConfirm}>
            {busy ? 'Working…' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
