import React from 'react'

export default function Header({
  route,
  onNavigate,
  favoriteCount,
  onOpenFavorites,
  onOpenSyncSettings,
  syncConfigured,
  updatedAt,
}) {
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
          <button className={`nav-link ${route === 'home' ? 'is-active' : ''}`} onClick={() => onNavigate('home')} aria-current={route === 'home' ? 'page' : undefined}>
            文章流
          </button>
          <button className={`nav-link ${route === 'submit' ? 'is-active' : ''}`} onClick={() => onNavigate('submit')} aria-current={route === 'submit' ? 'page' : undefined}>
            贴链接
          </button>
        </nav>

        <div className="header-actions">
          <span className="header-stat" title={updatedAt ? `我的收藏 · 数据更新于 ${updatedAt}` : '我的收藏数量'}>
            {favoriteCount} 篇
          </span>
          <button
            className={`sync-settings-btn ${syncConfigured ? 'is-on' : ''}`}
            onClick={onOpenSyncSettings}
            aria-label="同步设置"
            title={syncConfigured ? '同步接口已配置，点击修改' : '配置 Worker 地址与同步口令'}
          >
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
              <path d="m10 3-.7 2.3-2 .9L5 5.6 3 9l1.6 1.8v2.4L3 15l2 3.4 2.3-.6 2 .9.7 2.3h4l.7-2.3 2-.9 2.3.6 2-3.4-1.6-1.8v-2.4L21 9l-2-3.4-2.3.6-2-.9L14 3z" />
              <circle cx="12" cy="12" r="3" />
            </svg>
            <span className="sync-label">同步设置</span>
          </button>
          <button className="favorite-btn" onClick={onOpenFavorites} aria-label="打开我的收藏抽屉">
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
