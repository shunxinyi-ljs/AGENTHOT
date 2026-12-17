import React, { useEffect, useRef } from 'react'

export default function DeleteConfirmDialog({ title, onConfirm, onCancel }) {
  const confirmRef = useRef(null)
  const settledRef = useRef(false)
  const onConfirmRef = useRef(onConfirm)
  const onCancelRef = useRef(onCancel)
  onConfirmRef.current = onConfirm
  onCancelRef.current = onCancel

  const finish = (callback) => {
    if (settledRef.current) return
    settledRef.current = true
    callback?.()
  }

  useEffect(() => {
    settledRef.current = false
    const previousFocus = document.activeElement
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    confirmRef.current?.focus()

    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        finish(onCancelRef.current)
      } else if (event.key === 'Enter') {
        event.preventDefault()
        finish(onConfirmRef.current)
      }
    }

    document.addEventListener('keydown', onKeyDown)
    return () => {
      settledRef.current = true
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = previousOverflow
      if (previousFocus && typeof previousFocus.focus === 'function') previousFocus.focus()
    }
  }, [])

  return (
    <div className="confirm-backdrop" role="presentation" onClick={() => finish(onCancelRef.current)}>
      <div
        className="confirm-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="delete-confirm-title"
        aria-describedby="delete-confirm-desc"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="confirm-icon" aria-hidden="true">!</div>
        <h2 id="delete-confirm-title">删除这篇文章？</h2>
        <p id="delete-confirm-desc" className="confirm-desc">
          删除「{title}」后不可恢复，且不会再次抓回。确定删除吗？
        </p>
        <div className="confirm-actions">
          <button className="ghost-btn" type="button" onClick={() => finish(onCancelRef.current)}>
            取消
          </button>
          <button
            className="primary-btn"
            type="button"
            ref={confirmRef}
            onClick={() => finish(onConfirmRef.current)}
          >
            确定
          </button>
        </div>
      </div>
    </div>
  )
}
