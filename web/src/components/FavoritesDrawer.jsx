import React, { useEffect } from 'react'

function download(filename, text) {
  const blob = new Blob([text], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function formatDate(value) {
  if (!value) return ''
  return String(value).slice(0, 10)
}

export default function FavoritesDrawer({ open, articles, onClose, onRemove, onClear, onImport, onToast }) {
  useEffect(() => {
    if (!open) return undefined
    const onKey = (event) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = previous
    }
  }, [open, onClose])

  if (!open) return null

  const exportJSON = () => {
    if (!articles.length) {
      onToast('收藏夹还是空的')
      return
    }
    const stamp = new Date().toISOString().slice(0, 10).replace(/-/g, '')
    download(`agenthot-favorites-${stamp}.json`, JSON.stringify(articles, null, 2))
    onToast(`已导出 ${articles.length} 篇收藏`)
  }

  const copyLinks = async () => {
    if (!articles.length) {
      onToast('收藏夹还是空的')
      return
    }
    const text = articles.map((item) => `${item.title}\n${item.url}`).join('\n\n')
    try {
      await navigator.clipboard.writeText(text)
      onToast('已复制全部链接')
    } catch {
      onToast('复制失败，请手动选择')
    }
  }

  const clearAll = () => {
    if (!articles.length) return
    if (window.confirm('确定清空全部收藏吗？此操作不可撤销。')) {
      onClear()
      onToast('收藏夹已清空')
    }
  }

  return (
    <div className="drawer-backdrop" onClick={onClose} role="presentation">
      <aside
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-label="我的收藏"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="drawer-head">
          <div>
            <h2>本地收藏（旧）</h2>
            <p className="muted">{articles.length} 篇 · 只保存在这台设备</p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="关闭收藏夹">
            ×
          </button>
        </div>

        <p className="drawer-note">
          现在「我的收藏」是站点分类：在卡片上点「收藏」，再到工具栏「提交收藏」生成同步 Issue，
          一两分钟后手机和电脑都能筛到同一批文章。这里的旧收藏可以导入待提交队列。
        </p>

        <div className="drawer-actions">
          <button className="primary-btn" onClick={onImport} disabled={!articles.length}>
            导入到待提交
          </button>
          <button className="ghost-btn" onClick={exportJSON}>
            导出 JSON
          </button>
          <button className="ghost-btn" onClick={copyLinks}>
            复制全部链接
          </button>
          <button className="danger-btn" onClick={clearAll} disabled={!articles.length}>
            清空
          </button>
        </div>

        <div className="drawer-list">
          {articles.length ? (
            articles.map((article) => (
              <div className="drawer-item" key={article.id}>
                <div className="drawer-item-main">
                  <span className="drawer-company" style={{ '--accent': article.color || '#ff5a2f' }}>
                    {article.company || '其他'}
                  </span>
                  <a href={article.url} target="_blank" rel="noopener noreferrer">
                    {article.title}
                  </a>
                  <span className="drawer-date">{formatDate(article.published_at)}</span>
                </div>
                <button
                  className="icon-btn icon-btn--small"
                  onClick={() => onRemove(article.id)}
                  aria-label={`移除收藏：${article.title}`}
                  title="移除收藏"
                >
                  ×
                </button>
              </div>
            ))
          ) : (
            <div className="drawer-empty">
              <span>♡</span>
              <p>没有旧版本机收藏。新收藏请在卡片上点「收藏」，再用工具栏「提交收藏」同步到站点。</p>
            </div>
          )}
        </div>
      </aside>
    </div>
  )
}
