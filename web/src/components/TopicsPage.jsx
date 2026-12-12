import React, { useMemo } from 'react'

const ACTION_LABEL = { add: '新增', merge: '合并' }

export default function TopicsPage({ topics, articles, history, onNavigate }) {
  const counts = useMemo(() => {
    const map = new Map()
    for (const article of articles) {
      if (article.tag_status === 'pending') continue
      for (const tag of article.tags || []) map.set(tag, (map.get(tag) || 0) + 1)
    }
    return map
  }, [articles])

  const pending = articles.filter((article) => article.tag_status === 'pending').length
  const tagged = articles.filter((article) => article.tags?.length).length
  const rows = [...topics].sort((a, b) => (counts.get(b.name) || 0) - (counts.get(a.name) || 0))

  return (
    <div className="topics-page">
      <section className="hero topics-hero">
        <div className="hero-kicker">
          <span className="live-dot" /> 主题体系
        </div>
        <h1 className="hero-title">
          当前 <span className="grad">{topics.length}</span> 个主题
        </h1>
        <p className="hero-sub">
          标签全部由模型从固定标签表中选出，失败文章标记待分类，不做关键词猜测。标签上限 15 个，仅在同类文章 ≥3 篇时增补。
        </p>
        <div className="hero-stats">
          <div className="stat">
            <strong>{tagged}</strong>
            <span>已归类文章</span>
          </div>
          <div className="stat">
            <strong>{pending}</strong>
            <span>待分类</span>
          </div>
          <div className="stat">
            <strong>{history.length}</strong>
            <span>历史变更</span>
          </div>
        </div>
      </section>

      <section className="topic-grid">
        {rows.map((topic) => (
          <article className="topic-card" key={topic.name}>
            <div className="topic-card-head">
              <h3>{topic.name}</h3>
              <span className="topic-count">{counts.get(topic.name) || 0} 篇</span>
            </div>
            <p>{topic.description || '暂无说明'}</p>
          </article>
        ))}
        {rows.length === 0 ? <p className="muted">暂无主题，等待模型完成分类。</p> : null}
      </section>

      <details className="topic-history">
        <summary>
          <span>标签变更记录</span>
          <em>{history.length} 条</em>
        </summary>
        {history.length ? (
          <ol>
            {[...history].reverse().map((entry, index) => (
              <li key={`${entry.time}-${index}`}>
                <span className={`history-action history-action--${entry.action}`}>
                  {ACTION_LABEL[entry.action] || entry.action}
                </span>
                <strong>{entry.tag}</strong>
                {entry.into ? <span className="muted"> → {entry.into}</span> : null}
                <span className="history-meta">
                  {String(entry.time || '').slice(0, 16).replace('T', ' ')} · 当时共 {entry.total} 个 · 证据{' '}
                  {(entry.evidence || []).length} 篇
                </span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="muted">还没有发生过标签增补或合并。</p>
        )}
      </details>

      <button className="primary-btn" onClick={() => onNavigate('home')}>
        返回文章流
      </button>
    </div>
  )
}
