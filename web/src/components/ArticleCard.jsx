import React, { useState } from 'react'

function formatDate(value) {
  if (!value) return '时间未知'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value).slice(0, 10)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return ''
  }
}

export default function ArticleCard({
  article,
  detail,
  onNeedDetail,
  color,
  favorite,
  publishedFavorite,
  pendingAction,
  syncConfigured = false,
  onToggleFavorite,
  onDelete,
  onTagClick,
  selectedTopics,
  compact = false,
  featured = false,
}) {
  const [introOpen, setIntroOpen] = useState(false)
  const queued = Boolean(pendingAction)
  const favLabel = queued
    ? pendingAction === 'add' ? '待同步收藏' : '待同步取消'
    : favorite ? '取消收藏' : '收藏'
  const tags = article.tags || []
  const pending = String(article.tag_status || '').startsWith('pending')
  const tip = article.tag_status === 'tip'
  const intro = detail?.intro || article.intro || article.summary || ''
  const previewLength = featured ? 120 : 90
  const previewIntro = introOpen || intro.length <= previewLength ? intro : `${intro.slice(0, previewLength)}…`
  const outline = detail?.outline || article.outline || []
  const shown = outline.slice(0, 3)
  const rest = outline.length - shown.length
  const host = hostOf(article.url)
  const visibleTags = compact ? tags.slice(0, 3) : tags

  return (
    <article
      className={`card ${compact ? 'card--compact' : ''} ${featured ? 'card--featured' : ''}`}
      style={{ '--accent': color }}
      onMouseEnter={onNeedDetail}
      onFocus={onNeedDetail}
    >
      <h3 className="card-title">
        <a href={article.url} target="_blank" rel="noopener noreferrer">
          {article.title || '（标题待补全，点击阅读原文）'}
        </a>
      </h3>

      <div className="card-top">
        <div className="card-top-left">
          <span className="company-pill">{article.company || '其他'}</span>
          {!compact && publishedFavorite ? (
            <span className="fav-badge" title="已同步到站点「我的收藏」">
              已收藏
            </span>
          ) : null}
        </div>
        <div className="card-actions">
          <button
            className={`card-fav ${queued ? 'is-pending' : favorite ? 'is-on' : ''}`}
            onClick={onToggleFavorite}
            aria-pressed={favorite}
            aria-label={favLabel}
            title={
              queued
                ? syncConfigured ? '点击重试这条同步任务' : '点击撤回本机操作，并从待提交队列移除'
                : favorite
                  ? '取消收藏，移回阅览'
                  : '收藏，移入书架'
            }
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <path
                d="M6 3h12v18l-6-4-6 4z"
                fill={favorite ? 'currentColor' : 'none'}
                stroke="currentColor"
                strokeWidth="1.6"
              />
            </svg>
            <span>{favLabel}</span>
          </button>
          <button
            className="card-del"
            onClick={onDelete}
            aria-label="删除这篇文章"
            title="永久删除，且不会再抓取回来"
          >
            删除
          </button>
        </div>
      </div>

      {!compact && intro ? (
        <div className="card-intro-block">
          <p className={`card-intro ${introOpen ? 'is-open' : ''}`}>{previewIntro}</p>
          {intro.length > previewLength ? (
            <button className="intro-toggle" onClick={() => setIntroOpen((prev) => !prev)}>
              {introOpen ? '收起' : '展开'}
            </button>
          ) : null}
        </div>
      ) : null}

      {!compact && outline.length ? (
        <details
          className="card-outline"
          onToggle={(event) => {
            if (event.currentTarget.open) onNeedDetail?.()
          }}
        >
          <summary>
            <span>章节大纲</span>
            <em>{outline.length} 节</em>
          </summary>
          <ol>
            {shown.map((heading, index) => (
              <li key={`${heading}-${index}`}>{heading}</li>
            ))}
            {rest > 0 ? (
              <li className="outline-more">还有 {rest} 节，点击标题阅读原文查看</li>
            ) : null}
          </ol>
        </details>
      ) : null}

      {pending ? <span className="pending-badge">待分类</span> : null}
      {tip ? <span className="pending-badge">待补全</span> : null}

      {!pending && !tip && visibleTags.length ? (
        <div className="card-tags">
          {visibleTags.map((tag) => compact ? (
            <span className="tag" key={tag}>{tag}</span>
          ) : (
            <button
              key={tag}
              className={`tag ${selectedTopics?.includes(tag) ? 'is-active' : ''}`}
              onClick={() => onTagClick(tag)}
              title={`筛选主题：${tag}`}
              aria-pressed={selectedTopics?.includes(tag) || false}
            >
              {tag}
            </button>
          ))}
        </div>
      ) : null}

      <div className="card-foot">
        <span className="source-name" title={article.source}>
          {article.source || host}
        </span>
        {compact ? (
          <span className="card-foot-right">
            <span className="card-date">{formatDate(article.published_at)}</span>
            <a className="card-link card-link--compact" href={article.url} target="_blank" rel="noopener noreferrer">
              阅读原文
              <svg viewBox="0 0 24 24" width="11" height="11" aria-hidden="true">
                <path
                  d="M7 17 17 7M9 7h8v8"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </a>
          </span>
        ) : (
          <span className="card-date">{formatDate(article.published_at)}</span>
        )}
      </div>

      {!compact ? (
        <a className="card-link" href={article.url} target="_blank" rel="noopener noreferrer">
          阅读原文
          <svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true">
            <path
              d="M7 17 17 7M9 7h8v8"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          {host ? <span className="card-host">{host}</span> : null}
        </a>
      ) : null}
    </article>
  )
}
