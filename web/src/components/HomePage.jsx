import React, { useMemo, useState } from 'react'
import ArticleCard from './ArticleCard.jsx'

const PENDING_KEY = '__待分类__'
const TIP_KEY = '__待补全__'

const SORT_OPTIONS = [
  { id: 'published_desc', label: '最新发布' },
  { id: 'published_asc', label: '最早发布' },
  { id: 'collected_desc', label: '最新收录' },
]

function hashColor(name) {
  let hash = 0
  for (let i = 0; i < name.length; i += 1) hash = (hash * 31 + name.charCodeAt(i)) % 360
  return `hsl(${hash} 70% 58%)`
}

function countBy(items, pick) {
  const map = new Map()
  for (const item of items) {
    const value = pick(item)
    if (!value) continue
    map.set(value, (map.get(value) || 0) + 1)
  }
  return map
}

function sortArticles(articles, sort) {
  const copy = [...articles]
  if (sort === 'published_asc') {
    copy.sort((a, b) => (a.published_at || '').localeCompare(b.published_at || ''))
  } else if (sort === 'collected_desc') {
    copy.sort((a, b) => (b.collected_at || '').localeCompare(a.collected_at || ''))
  } else {
    copy.sort((a, b) => (b.published_at || '').localeCompare(a.published_at || ''))
  }
  return copy
}

export default function HomePage({
  articles,
  topics,
  companyColors,
  favoriteIds,
  queue,
  queuedCount,
  favoriteIssue,
  favoriteOnly,
  onFavoriteOnlyChange,
  onToggleFavorite,
  onOpenFavorites,
  localFavoriteCount,
  deletedItems,
  deleteIssue,
  onDeleteArticle,
  onUndoDelete,
  report,
  details,
  onNeedDetail,
}) {
  const [company, setCompany] = useState('全部')
  const [selectedTopics, setSelectedTopics] = useState([])
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState('published_desc')

  const visible = useMemo(() => articles.filter((item) => item.is_agent !== false), [articles])
  const favoriteCount = useMemo(
    () => visible.filter((item) => favoriteIds.has(item.id)).length,
    [visible, favoriteIds],
  )
  const pendingCount = useMemo(() => visible.filter((item) => String(item.tag_status || '').startsWith('pending')).length, [visible])
  const tipCount = useMemo(() => visible.filter((item) => item.tag_status === 'tip').length, [visible])
  const companyCounts = useMemo(() => countBy(visible, (item) => item.company || '其他'), [visible])
  const tagCounts = useMemo(() => {
    const map = new Map()
    for (const item of visible) {
      if (String(item.tag_status || '').startsWith('pending')) continue
      for (const tag of item.tags || []) map.set(tag, (map.get(tag) || 0) + 1)
    }
    return map
  }, [visible])

  const companies = useMemo(
    () => [...companyCounts.entries()].sort((a, b) => b[1] - a[1]),
    [companyCounts],
  )

  const topicList = useMemo(() => {
    const configured = topics.map((topic) => topic.name)
    const extra = [...tagCounts.keys()].filter((name) => !configured.includes(name))
    return [...configured, ...extra].filter((name) => tagCounts.get(name) > 0)
  }, [topics, tagCounts])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    const picked = selectedTopics.filter((tag) => tag !== PENDING_KEY && tag !== TIP_KEY)
    const rows = visible.filter((article) => {
      if (favoriteOnly && !favoriteIds.has(article.id)) return false
      if (company !== '全部' && article.company !== company) return false
      if (selectedTopics.includes(PENDING_KEY) && !String(article.tag_status || '').startsWith('pending')) return false
      if (selectedTopics.includes(TIP_KEY) && article.tag_status !== 'tip') return false
      if (picked.length) {
        const tags = article.tags || []
        if (!picked.some((tag) => tags.includes(tag))) return false
      }
      if (!q) return true
      const detail = details?.get(article.id)
      const haystack = [
        article.title,
        article.intro || detail?.intro,
        article.summary,
        article.company,
        article.source,
        ...(article.tags || []),
        ...(article.outline || detail?.outline || []),
      ]
        .join(' ')
        .toLowerCase()
      return haystack.includes(q)
    })
    return sortArticles(rows, sort)
  }, [visible, favoriteOnly, favoriteIds, company, selectedTopics, query, sort, details])

  const latestDate = useMemo(
    () => visible.reduce((max, row) => ((row.published_at || '') > max ? row.published_at : max), ''),
    [visible],
  )
  const recentCount = useMemo(() => {
    if (!latestDate) return 0
    const cutoff = new Date(latestDate)
    cutoff.setDate(cutoff.getDate() - 30)
    const iso = cutoff.toISOString().slice(0, 10)
    return visible.filter((row) => (row.published_at || '').slice(0, 10) >= iso).length
  }, [visible, latestDate])

  const toggleTopic = (name) => {
    setSelectedTopics((prev) => (prev.includes(name) ? prev.filter((tag) => tag !== name) : [...prev, name]))
  }

  const resetFilters = () => {
    setCompany('全部')
    setSelectedTopics([])
    setQuery('')
    onFavoriteOnlyChange(false)
  }

  const activeFilters =
    favoriteOnly || company !== '全部' || selectedTopics.length > 0 || query.trim() !== ''
  const sourceCount = Object.keys(report?.stats?.by_source || {}).length || companies.length

  return (
    <div className="home">
      {deletedItems?.length ? (
        <section className="delete-banner" aria-label="待提交删除">
          <div className="delete-banner-text">
            <strong>已删除 {deletedItems.length} 条，待提交</strong>
            <span>
              删除会同步到所有设备，且不会再次抓回。
              {deleteIssue && deletedItems.length > deleteIssue.ids.length
                ? ` 单个 Issue 最多 ${deleteIssue.ids.length} 条，本次先提交前 ${deleteIssue.ids.length} 条。`
                : ''}
            </span>
          </div>
          <div className="delete-banner-actions">
            <button className="ghost-btn" onClick={() => onUndoDelete()}>
              撤销最近一条
            </button>
            {deleteIssue ? (
              <a
                className="danger-btn"
                href={deleteIssue.href}
                target="_blank"
                rel="noopener noreferrer"
                title="生成预填好的 GitHub Issue，提交后服务端会永久删除"
              >
                提交删除
              </a>
            ) : null}
          </div>
          <details className="delete-list">
            <summary>查看待删除条目</summary>
            <ul>
              {deletedItems.map((item) => (
                <li key={item.id}>
                  <span title={item.title}>{item.title}</span>
                  <button onClick={() => onUndoDelete(item.id)}>撤销</button>
                </li>
              ))}
            </ul>
          </details>
        </section>
      ) : null}

      <section className="hero">
        <div className="hero-kicker">
          <span className="live-dot" /> 国内大厂 Agent 技术观察站
        </div>
        <h1 className="hero-title">
          把大厂 Agent 实践
          <br />
          <span className="grad">烧成一锅热点。</span>
        </h1>
        <p className="hero-sub">
          美团 · 腾讯 · 字节 · 得物 · 蚂蚁 · B站 · InfoQ，每日自动抓取标题、发布时间与章节大纲。
          只读外站，不存正文，专注做一张可检索的 Agent 技术地图。
        </p>
        <div className="hero-stats">
          <div className="stat">
            <strong>{visible.length}</strong>
            <span>篇文章</span>
          </div>
          <div className="stat">
            <strong>{companies.length}</strong>
            <span>公司 / 来源</span>
          </div>
          <div className="stat">
            <strong>{recentCount}</strong>
            <span>近 30 天</span>
          </div>
          <div className="stat">
            <strong>{sourceCount}</strong>
            <span>抓取源</span>
          </div>
        </div>
      </section>

      <section className="filter-panel" aria-label="筛选">
        <div className="toolbar">
          <label className="search-box">
            <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
              <path
                d="M10.5 3a7.5 7.5 0 0 1 5.9 12.1l4.3 4.3-1.4 1.4-4.3-4.3A7.5 7.5 0 1 1 10.5 3zm0 2a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z"
                fill="currentColor"
              />
            </svg>
            <input
              type="search"
              value={query}
              onChange={(event) => {
                onNeedDetail?.()
                setQuery(event.target.value)
              }}
              onFocus={onNeedDetail}
              placeholder="搜索标题、大纲、主题、公司…"
              aria-label="搜索文章"
            />
            {query ? (
              <button className="search-clear" onClick={() => setQuery('')} aria-label="清空搜索">
                ×
              </button>
            ) : null}
          </label>

          <div className="toolbar-right">
            <span className={`pending-pill ${queuedCount ? 'is-on' : ''}`}>待提交 {queuedCount} 条</span>
            {favoriteIssue ? (
              <a
                className="primary-btn"
                href={favoriteIssue.href}
                target="_blank"
                rel="noopener noreferrer"
                title="生成预填好的 GitHub Issue，提交后一两分钟两端同步"
              >
                提交收藏
              </a>
            ) : (
              <button className="primary-btn" disabled>
                提交收藏
              </button>
            )}
            <button className="ghost-btn" onClick={onOpenFavorites}>
              本地收藏{localFavoriteCount ? ` ${localFavoriteCount}` : ''}
            </button>
            <label className="sort-box">
              <span>排序</span>
              <select value={sort} onChange={(event) => setSort(event.target.value)} aria-label="排序方式">
                {SORT_OPTIONS.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        <div className="filter-row">
          <span className="filter-label">我的</span>
          <div className="chip-scroll">
            <button
              className={`chip chip--fav ${favoriteOnly ? 'is-active' : ''}`}
              onClick={() => onFavoriteOnlyChange(!favoriteOnly)}
              aria-pressed={favoriteOnly}
              title="只显示已同步到站点的收藏"
            >
              ★ 我的收藏 <em>{favoriteCount}</em>
            </button>
          </div>
        </div>

        <div className="filter-row">
          <span className="filter-label">公司</span>
          <div className="chip-scroll">
            <button
              className={`chip ${company === '全部' ? 'is-active' : ''}`}
              onClick={() => setCompany('全部')}
            >
              全部 <em>{visible.length}</em>
            </button>
            {companies.map(([name, count]) => (
              <button
                key={name}
                className={`chip ${company === name ? 'is-active' : ''}`}
                onClick={() => setCompany(company === name ? '全部' : name)}
                style={{ '--chip-color': companyColors[name] || hashColor(name) }}
              >
                <i className="dot" />
                {name} <em>{count}</em>
              </button>
            ))}
          </div>
        </div>

        <div className="filter-row">
          <span className="filter-label">主题</span>
          <div className="chip-scroll chip-scroll--wrap">
            {topicList.map((name) => (
              <button
                key={name}
                className={`chip chip--topic ${selectedTopics.includes(name) ? 'is-active' : ''}`}
                onClick={() => toggleTopic(name)}
                aria-pressed={selectedTopics.includes(name)}
              >
                {name} <em>{tagCounts.get(name)}</em>
              </button>
            ))}
            {pendingCount > 0 ? (
              <button
                className={`chip chip--topic ${selectedTopics.includes(PENDING_KEY) ? 'is-active' : ''}`}
                onClick={() => toggleTopic(PENDING_KEY)}
                aria-pressed={selectedTopics.includes(PENDING_KEY)}
              >
                待分类 <em>{pendingCount}</em>
              </button>
            ) : null}
            {tipCount > 0 ? (
              <button
                className={`chip chip--topic ${selectedTopics.includes(TIP_KEY) ? 'is-active' : ''}`}
                onClick={() => toggleTopic(TIP_KEY)}
                aria-pressed={selectedTopics.includes(TIP_KEY)}
              >
                待补全 <em>{tipCount}</em>
              </button>
            ) : null}
            {topicList.length === 0 && pendingCount === 0 && tipCount === 0 ? <span className="muted">暂无主题标签</span> : null}
          </div>
        </div>

        <div className="result-line">
          <span>
            共 <strong>{visible.length}</strong> 篇，当前显示 <strong>{filtered.length}</strong> 篇
            {favoriteOnly ? ' · 仅看我的收藏' : ''}
            {selectedTopics.length ? ` · 已选 ${selectedTopics.length} 个主题` : ''}
          </span>
          {activeFilters ? (
            <button className="text-btn" onClick={resetFilters}>
              清除筛选
            </button>
          ) : null}
        </div>
      </section>

      {filtered.length ? (
        <section className="card-grid">
          {filtered.map((article) => (
            <ArticleCard
              key={article.id}
              article={article}
              detail={details?.get(article.id)}
              onNeedDetail={onNeedDetail}
              color={companyColors[article.company] || hashColor(article.company || '其他')}
              favorite={favoriteIds.has(article.id)}
              publishedFavorite={article.favorite === true}
              pendingAction={queue[article.id] || ''}
              onToggleFavorite={() => onToggleFavorite(article.id)}
              onDelete={() => onDeleteArticle(article)}
              onTagClick={toggleTopic}
              selectedTopics={selectedTopics}
            />
          ))}
        </section>
      ) : (
        <div className="empty-state">
          <div className="empty-flame">△</div>
          <h3>{favoriteOnly ? '我的收藏还是空的' : '这口锅里暂时没有文章'}</h3>
          <p>
            {favoriteOnly
              ? '在卡片上点「收藏」，再到右上角「提交收藏」生成同步 Issue，一两分钟后两端都能看到。'
              : '换个关键词，或者清除公司 / 主题筛选试试。'}
          </p>
          {activeFilters ? (
            <button className="primary-btn" onClick={resetFilters}>
              清除筛选
            </button>
          ) : null}
        </div>
      )}
    </div>
  )
}
