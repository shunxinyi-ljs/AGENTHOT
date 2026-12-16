import React from 'react'

export default function Header({ route, onNavigate, favoriteCount, onOpenSyncSettings, syncConfigured, updatedAt }) {
  return (
    <header className="site-header">
      <div className="header-inner">
        <button className="brand" onClick={() => onNavigate('home')} aria-label="返回首页">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="22" height="22">
              <path d="M12 2c1.1 4.2 4.8 5 4.8 9.2A4.8 4.8 0 0 1 12 16a4.8 4.8 0 0 1-4.8-4.8c0-2.8 1.7-3.9 2.5-6.4 1.4 1.4 1.8 2.5 2.1 3.6.4-2.4.2-4.2.2-6.4z" fill="currentColor" />
              <path d="M12 16c2.4 1.1 3.6 3 3.6 5H8.4c0-2 1.2-3.9 3.6-5z" fill="currentColor" opacity=".55" />
            </svg>
          </span>
          <span className="brand-text">AGENTHOT</span>
        </button>

        <nav className="nav" aria-label="主导航">
          <button className={`nav-link ${route === 'home' ? 'is-active' : ''}`} onClick={() => onNavigate('home')} aria-current={route === 'home' ? 'page' : undefined}>
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M4 5h6a3 3 0 0 1 3 3v12a4 4 0 0 0-4-3H4zM20 5h-4a3 3 0 0 0-3 3v12a4 4 0 0 1 4-3h3z" /></svg>
            阅览
          </button>
          <button className={`nav-link favorite-btn ${route === 'favorites' ? 'is-active' : ''}`} onClick={() => onNavigate('favorites')} aria-current={route === 'favorites' ? 'page' : undefined}>
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M6 3h12v18l-6-4-6 4z" /></svg>
            书架
            <span className="favorite-count">{favoriteCount}</span>
          </button>
          <button className={`nav-link ${route === 'submit' ? 'is-active' : ''}`} onClick={() => onNavigate('submit')} aria-current={route === 'submit' ? 'page' : undefined}>
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M12 4v16M4 12h16" /></svg>
            补录
          </button>
        </nav>

        <div className="header-actions">
          <span className="header-stat" title={updatedAt ? `数据更新于 ${updatedAt}` : '我的收藏数量'}>{favoriteCount} 篇收藏</span>
          <button className={`sync-settings-btn ${syncConfigured ? 'is-on' : ''}`} onClick={onOpenSyncSettings} aria-label="同步设置" title={syncConfigured ? '同步接口已配置，点击修改' : '配置 Worker 地址与同步口令'}>
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="m10 3-.7 2.3-2 .9L5 5.6 3 9l1.6 1.8v2.4L3 15l2 3.4 2.3-.6 2 .9.7 2.3h4l.7-2.3 2-.9 2.3.6 2-3.4-1.6-1.8v-2.4L21 9l-2-3.4-2.3.6-2-.9L14 3z" /><circle cx="12" cy="12" r="3" /></svg>
            <span className="sync-label">同步设置</span>
          </button>
        </div>
      </div>
    </header>
  )
}
