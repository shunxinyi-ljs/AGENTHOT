import React from 'react'
import ArticleCard from './ArticleCard.jsx'

export default function FavoritesPage({
  articles,
  companyColors = {},
  details,
  favoriteIds,
  queue,
  queuedCount,
  favoriteIssue,
  deletedItems,
  deleteIssue,
  syncConfigured,
  onToggleFavorite,
  onDeleteArticle,
  onUndoDelete,
  onNeedDetail,
  onNavigate,
}) {
  return (
    <div className="favorites-page">
      <section className="hero shelf-hero">
        <div className="hero-intro">
          <h1 className="hero-title">留住想再读的。</h1>
          <p className="hero-sub">你的书架，不用急着读完。好的想法，随时回来翻翻。</p>
        </div>
        <div className="collection-note">
          <span>我的书架</span>
          <p><strong>{articles.length}</strong> 篇收藏</p>
          <span>{queuedCount ? '含本机待同步操作，尚未全部写入站点' : syncConfigured ? '同步任务受理后，站点稍后更新' : '来自站点收藏数据'}</span>
        </div>
      </section>

      <div className="shelf-toolbar">
        <div><h2>我的收藏</h2><span>按发布时间排列</span></div>
        <div className="queue-actions">
          <span className={`pending-pill ${queuedCount ? 'is-on' : ''}`}>待提交 {queuedCount} 条</span>
          {favoriteIssue ? <a className="primary-btn" href={favoriteIssue.href} target="_blank" rel="noopener noreferrer">提交收藏</a> : null}
        </div>
      </div>

      {deletedItems?.length ? (
        <section className="delete-banner" aria-label="待提交删除">
          <div className="delete-banner-text">
            <strong>已删除 {deletedItems.length} 条，待提交</strong>
            <span>
              删除会同步到所有设备，且不会再次抓回。
              {deleteIssue && deletedItems.length > deleteIssue.ids.length ? ` 单个 Issue 最多 ${deleteIssue.ids.length} 条，本次先提交前 ${deleteIssue.ids.length} 条。` : ''}
            </span>
          </div>
          <div className="delete-banner-actions">
            <button className="ghost-btn" onClick={() => onUndoDelete()}>撤销最近一条</button>
            {deleteIssue ? <a className="danger-btn" href={deleteIssue.href} target="_blank" rel="noopener noreferrer">提交删除</a> : null}
          </div>
          <details className="delete-list">
            <summary>查看待删除条目</summary>
            <ul>{deletedItems.map((item) => <li key={item.id}><span title={item.title}>{item.title}</span><button onClick={() => onUndoDelete(item.id)}>撤销</button></li>)}</ul>
          </details>
        </section>
      ) : null}

      {articles.length ? (
        <section className="favorite-grid" aria-label="收藏文章">
          {articles.map((article) => (
            <div className="favorite-item" key={article.id}>
              <ArticleCard
                article={article}
                detail={details?.get(article.id)}
                onNeedDetail={onNeedDetail}
                color={companyColors[article.company]}
                favorite={favoriteIds.has(article.id)}
                publishedFavorite={article.favorite === true && favoriteIds.has(article.id)}
                pendingAction={queue[article.id] || ''}
                syncConfigured={syncConfigured}
                onToggleFavorite={() => onToggleFavorite(article.id)}
                onDelete={() => onDeleteArticle(article)}
                selectedTopics={[]}
                compact
              />
            </div>
          ))}
        </section>
      ) : (
        <div className="empty-state shelf-empty">
          <svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" strokeWidth="1.2" aria-hidden="true"><path d="M6 3h12v18l-6-4-6 4z" /></svg>
          <h2>书架还空着</h2>
          <p>在阅览中点「收藏」，文章就会移入书架。{syncConfigured ? '同步会自动提交，站点稍后更新。' : '未配置同步时，再点「提交收藏」通过 Issue 同步到站点。'}</p>
          <button className="primary-btn" onClick={() => onNavigate('home')}>去阅览文章</button>
        </div>
      )}
    </div>
  )
}
