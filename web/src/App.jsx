import React, { useEffect, useMemo, useState } from 'react'
import Header from './components/Header.jsx'
import HomePage from './components/HomePage.jsx'
import SubmitPage from './components/SubmitPage.jsx'
import FavoritesDrawer from './components/FavoritesDrawer.jsx'
import TopicsPage from './components/TopicsPage.jsx'

const FAV_KEY = 'agenthot:favorites:v1'
const QUEUE_KEY = 'agenthot:favorites-queue:v1'
const IMPORT_KEY = 'agenthot:favorites-import-v1'
const BASE = import.meta.env.BASE_URL || './'
export const GITHUB_REPO = import.meta.env.VITE_GITHUB_REPO || 'YOUR_GITHUB_NAME/AGENTHOT'

async function fetchJSON(path) {
  const resp = await fetch(`${BASE}${path}`, { cache: 'no-cache' })
  if (!resp.ok) throw new Error(`加载 ${path} 失败：HTTP ${resp.status}`)
  return resp.json()
}

function readFavorites() {
  try {
    const parsed = JSON.parse(localStorage.getItem(FAV_KEY) || '[]')
    return Array.isArray(parsed) ? parsed.filter((id) => typeof id === 'string') : []
  } catch {
    return []
  }
}

function readQueue() {
  try {
    const parsed = JSON.parse(localStorage.getItem(QUEUE_KEY) || '{}')
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    const queue = {}
    for (const [id, action] of Object.entries(parsed)) {
      if (typeof id === 'string' && (action === 'add' || action === 'remove')) queue[id] = action
    }
    return queue
  } catch {
    return {}
  }
}

function currentRoute() {
  const hash = window.location.hash.replace(/^#\/?/, '')
  if (hash.startsWith('submit')) return 'submit'
  if (hash.startsWith('topics')) return 'topics'
  return 'home'
}

export default function App() {
  const [route, setRoute] = useState(currentRoute)
  const [data, setData] = useState({
    loading: true,
    error: '',
    articles: [],
    topics: [],
    companies: [],
    report: null,
    sources: null,
    tagHistory: [],
  })
  const [favorites, setFavorites] = useState(readFavorites)
  const [queue, setQueue] = useState(readQueue)
  const [favoriteOnly, setFavoriteOnly] = useState(false)
  const [importPrompt, setImportPrompt] = useState(
    () => readFavorites().length > 0 && !localStorage.getItem(IMPORT_KEY),
  )
  const [favoritesOpen, setFavoritesOpen] = useState(false)
  const [toast, setToast] = useState('')

  useEffect(() => {
    const onHash = () => {
      setRoute(currentRoute())
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    let alive = true
    Promise.all([
      fetchJSON('data/articles.json'),
      fetchJSON('data/tags.json').catch(() => ({ topics: [] })),
      fetchJSON('data/sources.json').catch(() => ({ companies: [] })),
      fetchJSON('data/crawl-report.json').catch(() => null),
      fetchJSON('data/tags-history.json').catch(() => []),
    ])
      .then(([articles, tags, sources, report, tagHistory]) => {
        if (!alive) return
        setData({
          loading: false,
          error: '',
          articles: Array.isArray(articles) ? articles : [],
          topics: tags.topics || [],
          companies: sources.companies || [],
          report,
          sources,
          tagHistory: Array.isArray(tagHistory) ? tagHistory : [],
        })
      })
      .catch((error) => {
        if (alive) setData((prev) => ({ ...prev, loading: false, error: error.message }))
      })
    return () => {
      alive = false
    }
  }, [])

  useEffect(() => {
    localStorage.setItem(FAV_KEY, JSON.stringify(favorites))
  }, [favorites])

  useEffect(() => {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(queue))
  }, [queue])

  useEffect(() => {
    if (!toast) return undefined
    const timer = window.setTimeout(() => setToast(''), 2200)
    return () => window.clearTimeout(timer)
  }, [toast])

  const toggleLocalFavorite = (id) => {
    setFavorites((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [id, ...prev]))
  }

  const favoriteIds = useMemo(() => {
    const ids = new Set()
    for (const article of data.articles) {
      if (article.favorite === true) ids.add(article.id)
    }
    return ids
  }, [data.articles])

  const toggleFavorite = (id) => {
    setQueue((prev) => {
      const next = { ...prev }
      if (next[id]) {
        delete next[id]
        return next
      }
      const article = data.articles.find((row) => row.id === id)
      next[id] = article && article.favorite === true ? 'remove' : 'add'
      return next
    })
  }

  const pendingCount = Object.keys(queue).length

  const favoriteIssue = useMemo(() => {
    const add = []
    const remove = []
    for (const [id, action] of Object.entries(queue)) {
      if (action === 'add') add.push(id)
      else if (action === 'remove') remove.push(id)
    }
    if (!add.length && !remove.length) return null
    const title = `[收藏] 同步我的收藏（+${add.length} / -${remove.length}）`
    const lines = ['<!-- favorites-sync -->']
    if (add.length) lines.push(`add: ${add.join(',')}`)
    if (remove.length) lines.push(`remove: ${remove.join(',')}`)
    const body = lines.join('\n')
    const href = `https://github.com/${GITHUB_REPO}/issues/new?${new URLSearchParams({ title, body }).toString()}`
    return { title, body, href }
  }, [queue])

  const importLocalFavorites = () => {
    localStorage.setItem(IMPORT_KEY, 'imported')
    setImportPrompt(false)
    const known = new Map(data.articles.map((article) => [article.id, article]))
    setQueue((prev) => {
      const next = { ...prev }
      for (const id of favorites) {
        const article = known.get(id)
        if (!article || article.favorite === true) continue
        if (!next[id]) next[id] = 'add'
      }
      return next
    })
    setToast('已加入待提交队列，确认后点「提交收藏」')
  }

  const dismissImport = () => {
    localStorage.setItem(IMPORT_KEY, 'dismissed')
    setImportPrompt(false)
  }

  const favoriteArticles = useMemo(
    () =>
      favorites
        .map((id) => data.articles.find((article) => article.id === id))
        .filter(Boolean),
    [favorites, data.articles],
  )

  const companyColors = useMemo(() => {
    const map = {}
    for (const item of data.companies) map[item.name] = item.color
    return map
  }, [data.companies])

  const go = (target) => {
    if (target === 'submit') window.location.hash = '#/submit'
    else if (target === 'topics') window.location.hash = '#/topics'
    else window.location.hash = '#/'
  }

  const visibleArticles = useMemo(
    () => data.articles.filter((article) => article.is_agent !== false),
    [data.articles],
  )

  return (
    <div className="app-shell">
      <Header
        route={route}
        onNavigate={go}
        favoriteCount={favoriteIds.size}
        onOpenFavorites={() => {
          go('home')
          setFavoriteOnly(true)
        }}
        updatedAt={data.report?.generated_at}
        total={visibleArticles.length}
      />

      <main className="page">
        {!data.loading && !data.error && route === 'home' && importPrompt ? (
          <div className="import-banner">
            <div>
              <strong>检测到本机旧收藏 {favorites.length} 篇</strong>
              <span>可以把它们导入待提交队列，确认后统一提交到站点；不会自动提交。</span>
            </div>
            <div className="import-actions">
              <button className="primary-btn" onClick={importLocalFavorites}>
                导入待提交
              </button>
              <button className="ghost-btn" onClick={dismissImport}>
                暂不
              </button>
            </div>
          </div>
        ) : null}
        {data.loading ? (
          <div className="state-panel">
            <div className="loader" />
            <p>正在加载文章索引…</p>
          </div>
        ) : data.error ? (
          <div className="state-panel state-panel--error">
            <h2>数据加载失败</h2>
            <p>{data.error}</p>
            <p className="muted">请先运行 <code>python -m crawler.run</code> 与 <code>npm run build</code>。</p>
          </div>
        ) : route === 'submit' ? (
          <SubmitPage repo={GITHUB_REPO} onToast={setToast} companies={data.companies} />
        ) : route === 'topics' ? (
          <TopicsPage
            topics={data.topics}
            articles={visibleArticles}
            history={data.tagHistory}
            onNavigate={go}
          />
        ) : (
          <HomePage
            articles={data.articles}
            topics={data.topics}
            companyColors={companyColors}
            favoriteIds={favoriteIds}
            queue={queue}
            queuedCount={pendingCount}
            favoriteIssue={favoriteIssue}
            favoriteOnly={favoriteOnly}
            onFavoriteOnlyChange={setFavoriteOnly}
            onToggleFavorite={toggleFavorite}
            onOpenFavorites={() => setFavoritesOpen(true)}
            localFavoriteCount={favorites.length}
            report={data.report}
          />
        )}
      </main>

      <footer className="site-footer">
        <div>
          <strong>AGENTHOT</strong>
          <span className="muted"> · 国内大厂 Agent 技术文章聚合</span>
          <p className="footer-note">
            只聚合标题、发布时间、链接、首段摘录与 h2/h3 大纲，不存储正文；抓取遵循 robots.txt 与 ≥2s 限速。
          </p>
        </div>
        <div className="footer-meta">
          {data.report?.stats ? (
            <span>
              {data.report.stats.total} 篇文章 · {Object.keys(data.report.stats.by_company || {}).length} 个公司/来源
            </span>
          ) : null}
          {data.report?.finished_at ? (
            <span>上次成功抓取：{data.report.finished_at.slice(0, 16).replace('T', ' ')}（北京时间）</span>
          ) : null}
          {data.report?.failed_sources?.length ? (
            <details className="failed-sources">
              <summary>{data.report.failed_sources.length} 个源失败</summary>
              <ul>
                {data.report.failed_sources.map((id) => (
                  <li key={id}>{id}</li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      </footer>

      <FavoritesDrawer
        open={favoritesOpen}
        articles={favoriteArticles}
        onClose={() => setFavoritesOpen(false)}
        onRemove={toggleLocalFavorite}
        onClear={() => setFavorites([])}
        onImport={importLocalFavorites}
        onToast={setToast}
      />

      {toast ? <div className="toast">{toast}</div> : null}
    </div>
  )
}
