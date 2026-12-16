import React, { useEffect } from 'react'

function formatDate(value) {
  if (!value) return ''
  return String(value).slice(0, 10)
}

export default function FavoritesDrawer({ open, articles, companyColors = {}, onClose }) {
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
            <h2>我的收藏</h2>
            <p className="muted">{articles.length} 篇 · 已同步到站点</p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="关闭我的收藏">
            ×
          </button>
        </div>

        <div className="drawer-list">
          {articles.length ? (
            articles.map((article) => (
              <article className="favorite-item" key={article.id}>
                <div className="favorite-item-head">
                  <span
                    className="drawer-company"
                    style={{ '--accent': companyColors[article.company] || '#ff5a2f' }}
                  >
                    {article.company || '其他'}
                  </span>
                  <span className="drawer-date">{formatDate(article.published_at)}</span>
                </div>
                <a
                  className="favorite-item-title"
                  href={article.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {article.title || '（标题待补全，点击阅读原文）'}
                </a>
                {article.tags?.length ? (
                  <div className="favorite-item-tags">
                    {article.tags.map((tag) => (
                      <span className="favorite-tag" key={tag}>
                        {tag}
                      </span>
                    ))}
                  </div>
                ) : null}
                <a
                  className="favorite-item-link"
                  href={article.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  阅读原文 ↗
                </a>
              </article>
            ))
          ) : (
            <div className="drawer-empty">
              <span>♡</span>
              <p>还没有收藏。在文章卡片上点「收藏」，再点工具栏「提交收藏」，同步后这里会显示你的收藏。</p>
            </div>
          )}
        </div>
      </aside>
    </div>
  )
}
