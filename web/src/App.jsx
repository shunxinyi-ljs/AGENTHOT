import React, { useEffect, useMemo, useState } from 'react'
import Header from './components/Header.jsx'
import HomePage from './components/HomePage.jsx'
import SubmitPage from './components/SubmitPage.jsx'
import FavoritesDrawer from './components/FavoritesDrawer.jsx'

const FAV_KEY = 'agenthot:favorites:v1'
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

function currentRoute() {
  const hash = window.location.hash.replace(/^#\/?/, '')
  return hash.startsWith('submit') ? 'submit' : 'home'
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
  })
  const [favorites, setFavorites] = useState(readFavorites)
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
    ])
      .then(([articles, tags, sources, report]) => {
        if (!alive) return
        setData({
          loading: false,
          error: '',
          articles: Array.isArray(articles) ? articles : [],
          topics: tags.topics || [],
          companies: sources.companies || [],
          report,
          sources,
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
    if (!toast) return undefined
    const timer = window.setTimeout(() => setToast(''), 2200)
    return () => window.clearTimeout(timer)
  }, [toast])

  const toggleFavorite = (id) => {
    setFavorites((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [id, ...prev]))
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
    window.location.hash = target === 'submit' ? '#/submit' : '#/'
  }

  return (
    <div className="app-shell">
      <Header
        route={route}
        onNavigate={go}
        favoriteCount={favorites.length}
        onOpenFavorites={() => setFavoritesOpen(true)}
        updatedAt={data.report?.generated_at}
        total={data.articles.length}
      />

      <main className="page">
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
        ) : (
          <HomePage
            articles={data.articles}
            topics={data.topics}
            companyColors={companyColors}
            favorites={favorites}
            onToggleFavorite={toggleFavorite}
            onOpenFavorites={() => setFavoritesOpen(true)}
            report={data.report}
          />
        )}
      </main>

      <footer className="site-footer">
        <div>
          <strong>AGENTHOT</strong>
          <span className="muted"> · 国内大厂 Agent 技术文章聚合</span>
          <p className="footer-note">
            只聚合标题、发布时间、链接与 h2/h3 大纲，不存储正文；抓取遵循 robots.txt 与 ≥2s 限速。
          </p>
        </div>
        <div className="footer-meta">
          {data.report?.stats ? (
            <span>
              {data.report.stats.total} 篇文章 · {Object.keys(data.report.stats.by_company || {}).length} 个公司/来源
            </span>
          ) : null}
          {data.report?.generated_at ? <span>更新于 {data.report.generated_at.slice(0, 16).replace('T', ' ')}</span> : null}
        </div>
      </footer>

      <FavoritesDrawer
        open={favoritesOpen}
        articles={favoriteArticles}
        onClose={() => setFavoritesOpen(false)}
        onRemove={toggleFavorite}
        onClear={() => setFavorites([])}
        onToast={setToast}
      />

      {toast ? <div className="toast">{toast}</div> : null}
    </div>
  )
}
