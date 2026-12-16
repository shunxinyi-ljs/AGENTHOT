import React, { useEffect, useState } from 'react'

export function normalizeSyncUrl(value) {
  return String(value || '')
    .trim()
    .replace(/\/+$/, '')
    .replace(/\/sync$/i, '')
    .replace(/\/+$/, '')
}

export default function SyncSettingsDialog({ config, onSave, onClear, onClose }) {
  const [url, setUrl] = useState(config.url || '')
  const [key, setKey] = useState(config.key || '')
  const [error, setError] = useState('')
  const configured = Boolean(config.url && config.key)

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'Escape') onClose()
    }
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = previousOverflow
    }
  }, [onClose])

  const submit = (event) => {
    event.preventDefault()
    const cleanUrl = normalizeSyncUrl(url)
    const cleanKey = key.trim()
    if (!/^https?:\/\/[^\s]+$/i.test(cleanUrl)) {
      setError('请填写 http:// 或 https:// 开头的 Worker 地址')
      return
    }
    if (!cleanKey) {
      setError('请填写同步口令 SYNC_KEY')
      return
    }
    setError('')
    onSave({ url: cleanUrl, key: cleanKey })
  }

  return (
    <div className="sync-backdrop" onClick={onClose} role="presentation">
      <div
        className="sync-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="同步设置"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="sync-dialog-head">
          <div>
            <h2>同步设置</h2>
            <p className={`sync-status ${configured ? 'is-on' : ''}`} role="status">
              {configured ? '已配置：收藏 / 删除将直接调用 Worker' : '未配置：收藏 / 删除仍使用 GitHub Issue 流程'}
            </p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="关闭同步设置">
            ×
          </button>
        </div>

        <form className="sync-form" onSubmit={submit}>
          <label className="field">
            <span>Worker 地址</span>
            <input
              type="url"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="https://agenthot-cron.xxx.workers.dev"
              aria-label="Worker 地址"
              autoFocus
              autoComplete="off"
              spellCheck={false}
            />
          </label>
          <label className="field">
            <span>同步口令（SYNC_KEY）</span>
            <input
              type="password"
              value={key}
              onChange={(event) => setKey(event.target.value)}
              placeholder="在 Cloudflare Worker 的 Secret 中设置"
              aria-label="同步口令 SYNC_KEY"
              autoComplete="off"
            />
          </label>
          {error ? <div className="field-warn">{error}</div> : null}
          <p className="sync-note">
            地址和口令只保存在这台设备的浏览器 localStorage 里。Worker 会触发 GitHub Actions 更新数据并重建站点，通常约
            1 分钟后生效，刷新页面后以站点数据为准；网络失败时仍可用「提交收藏 / 提交删除」走 Issue 兜底。
          </p>
          <div className="sync-actions">
            <button className="primary-btn" type="submit">
              保存设置
            </button>
            {configured ? (
              <button
                className="ghost-btn"
                type="button"
                onClick={() => {
                  setUrl('')
                  setKey('')
                  setError('')
                  onClear()
                }}
              >
                清除设置
              </button>
            ) : null}
            <button className="ghost-btn" type="button" onClick={onClose}>
              取消
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
