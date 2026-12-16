import React, { useEffect } from 'react'
import ArticleCard from './ArticleCard.jsx'

export default function FavoritesDrawer({
  open,
  articles,
  companyColors = {},
  details,
  favoriteIds,
  queue,
  syncConfigured,
  onToggleFavorite,
  onDeleteArticle,
  onNeedDetail,
  onClose,
}) {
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
        className="drawer drawer--wide"
        role="dialog"
        aria-modal="true"
        aria-label="我的收藏"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="drawer-head">
          <div>
            <h2>我的收藏</h2>
            <p className="muted">
              {articles.length} 篇 · {syncConfigured ? '同步约 1 分钟后生效' : '已同步到站点'}
            </p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="关闭我的收藏">
            ×
          </button>
        </div>

        <div className="drawer-list drawer-list--grid">
          {articles.length ? (
            <div className="favorite-grid">
              {articles.map((article) => (
                <div className="favorite-item" key={article.id}>
                  <ArticleCard
                    article={article}
                    detail={details?.get(article.id)}
                    onNeedDetail={onNeedDetail}
                    color={companyColors[article.company] || 'hsl(18 90% 58%)'}
                    favorite={favoriteIds ? favoriteIds.has(article.id) : article.favorite === true}
                    publishedFavorite={article.favorite === true && (!favoriteIds || favoriteIds.has(article.id))}
                    pendingAction={queue?.[article.id] || ''}
                    onToggleFavorite={() => onToggleFavorite(article.id)}
                    onDelete={() => onDeleteArticle(article)}
                    onTagClick={() => {}}
                    selectedTopics={[]}
                    compact
                  />
                </div>
              ))}
            </div>
          ) : (
            <div className="drawer-empty">
              <span>♡</span>
              <p>
                还没有收藏。在文章卡片上点「收藏」
                {syncConfigured ? '会自动同步到站点。' : '，再点工具栏「提交收藏」，同步后这里会显示你的收藏。'}
              </p>
            </div>
          )}
        </div>
      </aside>
    </div>
  )
}
