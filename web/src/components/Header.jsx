import React from 'react'

export default function Header({ route, onNavigate, favoriteCount, onOpenFavorites, updatedAt, total }) {
  return (
    <header className="site-header">
      <div className="header-inner">
        <button className="brand" onClick={() => onNavigate('home')} aria-label="返回首页">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="22" height="22">
              <path
                d="M12 2c1.1 4.2 4.8 5 4.8 9.2A4.8 4.8 0 0 1 12 16a4.8 4.8 0 0 1-4.8-4.8c0-2.8 1.7-3.9 2.5-6.4 1.4 1.4 1.8 2.5 2.1 3.6.4-2.4.2-4.2.2-6.4z"
                fill="currentColor"
              />
              <path d="M12 16c2.4 1.1 3.6 3 3.6 5H8.4c0-2 1.2-3.9 3.6-5z" fill="currentColor" opacity=".55" />
            </svg>
          </span>
          <span className="brand-text">
            AGENT<span className="brand-hot">HOT</span>
          </span>
        </button>

        <nav className="nav" aria-label="主导航">
          <button className={`nav-link ${route === 'home' ? 'is-active' : ''}`} onClick={() => onNavigate('home')}>
            文章流
          </button>
          <button className={`nav-link ${route === 'topics' ? 'is-active' : ''}`} onClick={() => onNavigate('topics')}>
            主题
          </button>
          <button className={`nav-link ${route === 'submit' ? 'is-active' : ''}`} onClick={() => onNavigate('submit')}>
            贴链接
          </button>
        </nav>

        <div className="header-actions">
          <span className="header-stat" title={updatedAt ? `数据更新于 ${updatedAt}` : ''}>
            {total ? `${total} 篇` : '—'}
          </span>
          <button className="favorite-btn" onClick={onOpenFavorites} aria-label="查看我的收藏">
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <path
                d="M12 20.3l-1.4-1.3C5.4 14.5 2 11.4 2 7.6 2 4.5 4.4 2 7.5 2c1.7 0 3.4.8 4.5 2.1C13.1 2.8 14.8 2 16.5 2 19.6 2 22 4.5 22 7.6c0 3.8-3.4 6.9-8.6 11.4L12 20.3z"
                fill="currentColor"
              />
            </svg>
            收藏
            {favoriteCount > 0 ? <span className="favorite-count">{favoriteCount}</span> : null}
          </button>
        </div>
      </div>
    </header>
  )
}
