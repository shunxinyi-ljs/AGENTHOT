import React, { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Header from './components/Header.jsx'
import HomePage from './components/HomePage.jsx'
import SyncSettingsDialog, { normalizeSyncUrl } from './components/SyncSettingsDialog.jsx'
import DeleteConfirmDialog from './components/DeleteConfirmDialog.jsx'

const SubmitPage = lazy(() => import('./components/SubmitPage.jsx'))
const FavoritesPage = lazy(() => import('./components/FavoritesPage.jsx'))

const FAV_KEY = 'agenthot:favorites:v1'
const QUEUE_KEY = 'agenthot:favorites-queue:v1'
const DELETED_QUEUE_KEY = 'agenthot:deleted-queue:v1'
const SYNC_CONFIG_KEY = 'agenthot:sync-config:v1'
const MAX_DELETE_BATCH = 200
const IMPORT_KEY = 'agenthot:favorites-import-v1'
const INDEX_CACHE_KEY = 'agenthot:articles-index:v1'
const META_CACHE_KEY = 'agenthot:meta:v1'
const DETAILS_CACHE_KEY = 'agenthot:articles-details:v1'
const BASE = import.meta.env.BASE_URL || './'
const DATA_VERSION = __DATA_VERSION__
export const GITHUB_REPO = import.meta.env.VITE_GITHUB_REPO || 'shunxinyi-ljs/AGENTHOT'

async function fetchJSON(path) {
  const resp = await fetch(`${BASE}${path}`, { cache: 'no-cache' })
  if (!resp.ok) throw new Error(`加载 ${path} 失败：HTTP ${resp.status}`)
  return resp.json()
}

function readCache(key) {
  try {
    const parsed = JSON.parse(localStorage.getItem(key) || 'null')
    return parsed && parsed.v === DATA_VERSION ? parsed : null
  } catch {
    return null
  }
}

function writeCache(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Ignore quota errors; the network copy is still authoritative.
  }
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

function readDeletedQueue() {
  try {
    const parsed = JSON.parse(localStorage.getItem(DELETED_QUEUE_KEY) || '[]')
    if (!Array.isArray(parsed)) return []
    return [...new Set(parsed.filter((id) => typeof id === 'string'))]
  } catch {
    return []
  }
}

function readSyncConfig() {
  try {
    const parsed = JSON.parse(localStorage.getItem(SYNC_CONFIG_KEY) || 'null')
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return { url: '', key: '' }
    return {
      url: typeof parsed.url === 'string' ? parsed.url : '',
      key: typeof parsed.key === 'string' ? parsed.key : '',
    }
  } catch {
    return { url: '', key: '' }
  }
}

function currentRoute() {
  const hash = window.location.hash.replace(/^#\/?/, '')
  if (hash.startsWith('topics')) {
    window.history.replaceState(null, '', '#/')
    return 'home'
  }
  if (hash.startsWith('submit')) return 'submit'
  if (hash.startsWith('favorites')) return 'favorites'
  return 'home'
}

const PAGE_FALLBACK = (
  <div className="state-panel">
    <div className="loader" />
    <p>正在加载页面…</p>
  </div>
)

export default function App() {
  const [route, setRoute] = useState(currentRoute)
  const cachedIndex = useMemo(() => readCache(INDEX_CACHE_KEY), [])
  const cachedMeta = useMemo(() => readCache(META_CACHE_KEY), [])
  const [data, setData] = useState(() => ({
    loading: !(cachedIndex && Array.isArray(cachedIndex.rows)),
    error: '',
    articles: Array.isArray(cachedIndex?.rows) ? cachedIndex.rows : [],
    topics: cachedMeta?.topics || [],
    companies: cachedMeta?.companies || [],
    report: cachedMeta?.report || null,
  }))
  const [details, setDetails] = useState(null)
  const detailsPromise = useRef(null)
  const [favorites, setFavorites] = useState(readFavorites)
  const [queue, setQueue] = useState(readQueue)
  const [deletedQueue, setDeletedQueue] = useState(readDeletedQueue)
  const [importPrompt, setImportPrompt] = useState(
    () => readFavorites().length > 0 && !localStorage.getItem(IMPORT_KEY),
  )
  const [favoriteOverrides, setFavoriteOverrides] = useState({})
  const favoriteOverridesRef = useRef(favoriteOverrides)
  const [syncedDeleted, setSyncedDeleted] = useState([])
  const [syncConfig, setSyncConfig] = useState(readSyncConfig)
  const [syncSettingsOpen, setSyncSettingsOpen] = useState(false)
  const syncConfigured = Boolean(syncConfig.url && syncConfig.key)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [toast, setToast] = useState('')

  useEffect(() => {
    const onHash = () => {
      setRoute(currentRoute())
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const refreshData = useCallback(
    () =>
      Promise.all([
        fetchJSON(`data/articles-index.json?v=${DATA_VERSION}`),
        fetchJSON(`data/site-meta.json?v=${DATA_VERSION}`).catch(() => null),
      ]).then(([articles, meta]) => {
        const rows = Array.isArray(articles) ? articles : []
        const topics = Array.isArray(meta?.topics) ? meta.topics : []
        const companies = Array.isArray(meta?.companies) ? meta.companies : []
        const report = meta?.report || null
        setData({
          loading: false,
          error: '',
          articles: rows,
          topics,
          companies,
          report,
        })
        writeCache(INDEX_CACHE_KEY, { v: DATA_VERSION, rows })
        writeCache(META_CACHE_KEY, { v: DATA_VERSION, topics, companies, report })
      }),
    [],
  )

  useEffect(() => {
    let alive = true
    refreshData().catch((error) => {
      if (!alive) return
      setData((prev) =>
        prev.articles.length
          ? { ...prev, loading: false }
          : { ...prev, loading: false, error: error.message },
      )
    })
    return () => {
      alive = false
    }
  }, [refreshData])

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === 'visible') refreshData().catch(() => {})
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [refreshData])

  const ensureDetails = useCallback(() => {
    if (detailsPromise.current) return detailsPromise.current
    const cached = readCache(DETAILS_CACHE_KEY)
    if (cached && Array.isArray(cached.rows)) {
      setDetails(new Map(cached.rows.map((row) => [row.id, row])))
    }
    detailsPromise.current = fetchJSON(`data/articles-details.json?v=${DATA_VERSION}`)
      .then((rows) => {
        const list = Array.isArray(rows) ? rows : []
        setDetails(new Map(list.map((row) => [row.id, row])))
        writeCache(DETAILS_CACHE_KEY, { v: DATA_VERSION, rows: list })
        return list
      })
      .catch(() => {
        detailsPromise.current = null
        return null
      })
    return detailsPromise.current
  }, [])

  useEffect(() => {
    if (data.loading) return undefined
    if (typeof window.requestIdleCallback === 'function') {
      const id = window.requestIdleCallback(() => ensureDetails(), { timeout: 2000 })
      return () => window.cancelIdleCallback(id)
    }
    const id = window.setTimeout(() => ensureDetails(), 1500)
    return () => window.clearTimeout(id)
  }, [data.loading, ensureDetails])

  useEffect(() => {
    localStorage.setItem(FAV_KEY, JSON.stringify(favorites))
  }, [favorites])

  useEffect(() => {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(queue))
  }, [queue])

  useEffect(() => {
    localStorage.setItem(DELETED_QUEUE_KEY, JSON.stringify(deletedQueue))
  }, [deletedQueue])

  useEffect(() => {
    favoriteOverridesRef.current = favoriteOverrides
  }, [favoriteOverrides])

  useEffect(() => {
    try {
      if (syncConfig.url && syncConfig.key) {
        localStorage.setItem(SYNC_CONFIG_KEY, JSON.stringify(syncConfig))
      } else {
        localStorage.removeItem(SYNC_CONFIG_KEY)
      }
    } catch {
      // Ignore storage errors; sync still works for the current session.
    }
  }, [syncConfig])

  useEffect(() => {
    if (data.loading) return
    const known = new Set(data.articles.map((row) => row.id))
    setDeletedQueue((prev) => {
      const next = prev.filter((id) => known.has(id))
      return next.length === prev.length ? prev : next
    })
  }, [data.loading, data.articles])

  useEffect(() => {
    if (data.loading) return
    const byId = new Map(data.articles.map((row) => [row.id, row]))
    setQueue((prev) => {
      let settled = false
      const next = {}
      for (const [id, action] of Object.entries(prev)) {
        const article = byId.get(id)
        const reflected = !article || (action === 'add' ? article.favorite === true : article.favorite !== true)
        if (reflected) settled = true
        else next[id] = action
      }
      return settled ? next : prev
    })
  }, [data.loading, data.articles])

  useEffect(() => {
    if (!toast) return undefined
    const timer = window.setTimeout(() => setToast(''), 2200)
    return () => window.clearTimeout(timer)
  }, [toast])

  const hiddenDeletedIds = useMemo(
    () => new Set([...deletedQueue, ...syncedDeleted]),
    [deletedQueue, syncedDeleted],
  )
  const activeArticles = useMemo(
    () => data.articles.filter((article) => !hiddenDeletedIds.has(article.id)),
    [data.articles, hiddenDeletedIds],
  )

  const favoriteIds = useMemo(() => {
    const ids = new Set()
    for (const article of activeArticles) {
      const favorite = queue[article.id]
        ? queue[article.id] === 'add'
        : Object.prototype.hasOwnProperty.call(favoriteOverrides, article.id)
          ? favoriteOverrides[article.id]
          : article.favorite === true
      if (favorite) ids.add(article.id)
    }
    return ids
  }, [activeArticles, favoriteOverrides, queue])

  const postSync = useCallback(
    async (action, ids) => {
      const base = normalizeSyncUrl(syncConfig.url)
      const controller = new AbortController()
      const timer = window.setTimeout(() => controller.abort(), 20000)
      try {
        const resp = await fetch(`${base}/sync`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Sync-Key': syncConfig.key,
          },
          body: JSON.stringify({ action, ids }),
          signal: controller.signal,
        })
        let payload = null
        try {
          payload = await resp.json()
        } catch {
          payload = null
        }
        if (!resp.ok) {
          const message =
            payload && typeof payload.error === 'string' ? payload.error : `HTTP ${resp.status}`
          throw new Error(message)
        }
        return payload
      } catch (error) {
        if (error && error.name === 'AbortError') throw new Error('请求超时')
        throw error
      } finally {
        window.clearTimeout(timer)
      }
    },
    [syncConfig],
  )

  const toggleFavorite = (id) => {
    if (!syncConfigured) {
      setQueue((prev) => {
        const next = { ...prev }
        if (next[id]) {
          delete next[id]
          return next
        }
        next[id] = favoriteIds.has(id) ? 'remove' : 'add'
        return next
      })
      return
    }

    const article = activeArticles.find((row) => row.id === id)
    if (!article) return
    const queueAction = queue[id] || (favoriteIds.has(id) ? 'remove' : 'add')
    const action = queueAction === 'remove' ? 'favorite_remove' : 'favorite_add'
    const prevOverrides = favoriteOverridesRef.current
    const hadOverride = Object.prototype.hasOwnProperty.call(prevOverrides, id)
    const prevOverride = prevOverrides[id]
    const nextOverride = action === 'favorite_add'
    const updatedOverrides = { ...prevOverrides, [id]: nextOverride }
    favoriteOverridesRef.current = updatedOverrides
    setFavoriteOverrides(updatedOverrides)
    setQueue((prev) => (prev[id] === queueAction ? prev : { ...prev, [id]: queueAction }))

    postSync(action, [id])
      .then(() => {
        setQueue((prev) => {
          if (prev[id] !== queueAction) return prev
          const next = { ...prev }
          delete next[id]
          return next
        })
        setToast(
          action === 'favorite_add'
            ? '已提交收藏，站点约 1 分钟后更新'
            : '已提交取消收藏，站点约 1 分钟后更新',
        )
      })
      .catch((error) => {
        const currentOverrides = favoriteOverridesRef.current
        if (currentOverrides[id] === nextOverride) {
          const next = { ...currentOverrides }
          if (hadOverride) next[id] = prevOverride
          else delete next[id]
          favoriteOverridesRef.current = next
          setFavoriteOverrides(next)
        }
        setToast(`同步失败：${error?.message || '请求失败'}；已保留待提交队列，可用「提交收藏」走 Issue`)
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

  const requestDelete = (article) => {
    setDeleteTarget(article)
  }

  const confirmDelete = () => {
    const article = deleteTarget
    setDeleteTarget(null)
    if (!article) return
    setDeletedQueue((prev) => (prev.includes(article.id) ? prev : [article.id, ...prev]))
    setFavorites((prev) => prev.filter((id) => id !== article.id))
    setQueue((prev) => {
      if (!prev[article.id]) return prev
      const next = { ...prev }
      delete next[article.id]
      return next
    })
    if (!syncConfigured) {
      setToast('已加入待提交删除')
      return
    }
    postSync('delete', [article.id])
      .then(() => {
        setDeletedQueue((prev) => prev.filter((item) => item !== article.id))
        setSyncedDeleted((prev) => (prev.includes(article.id) ? prev : [article.id, ...prev]))
        setToast('已提交删除，站点约 1 分钟后更新')
      })
      .catch((error) => {
        setToast(`同步失败：${error?.message || '请求失败'}；已保留待提交删除，可用「提交删除」走 Issue`)
      })
  }

  const undoDelete = (id) => {
    const targets = new Set(id ? [id] : deletedQueue.slice(0, 1))
    setDeletedQueue((prev) => prev.filter((item) => !targets.has(item)))
    setSyncedDeleted((prev) => prev.filter((item) => !targets.has(item)))
  }

  const deletedItems = useMemo(
    () =>
      deletedQueue.map((id) => ({
        id,
        title: data.articles.find((article) => article.id === id)?.title || id,
      })),
    [deletedQueue, data.articles],
  )

  const deleteIssue = useMemo(() => {
    const ids = deletedQueue.slice(0, MAX_DELETE_BATCH)
    if (!ids.length) return null
    const title = `[删除] 永久删除 ${ids.length} 篇文章`
    const body = ['<!-- deleted-sync -->', `delete: ${ids.join(',')}`].join('\n')
    const href = `https://github.com/${GITHUB_REPO}/issues/new?${new URLSearchParams({ title, body }).toString()}`
    return { ids, title, body, href }
  }, [deletedQueue])

  const importLocalFavorites = () => {
    localStorage.setItem(IMPORT_KEY, 'imported')
    setImportPrompt(false)
    const known = new Map(activeArticles.map((article) => [article.id, article]))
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
      activeArticles
        .filter((article) => favoriteIds.has(article.id))
        .sort((a, b) => (b.published_at || '').localeCompare(a.published_at || '')),
    [activeArticles, favoriteIds],
  )

  const saveSyncConfig = (next) => {
    const clean = {
      url: normalizeSyncUrl(next.url),
      key: String(next.key || '').trim(),
    }
    setSyncConfig(clean)
    setSyncSettingsOpen(false)
    setToast(clean.url && clean.key ? '同步设置已保存' : '同步设置已清除')
  }

  const clearSyncConfig = () => {
    setSyncConfig({ url: '', key: '' })
    setToast('同步设置已清除，已恢复 Issue 流程')
  }

  const companyColors = useMemo(() => {
    const map = {}
    for (const item of data.companies) map[item.name] = item.color
    return map
  }, [data.companies])

  const go = (target) => {
    window.location.hash = target === 'home' ? '#/' : `#/${target}`
  }

  return (
    <div className="app-shell">
      <Header
        route={route}
        onNavigate={go}
        favoriteCount={favoriteIds.size}
        onOpenSyncSettings={() => setSyncSettingsOpen(true)}
        syncConfigured={syncConfigured}
        updatedAt={data.report?.generated_at}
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
        ) : route === 'favorites' ? (
          <Suspense fallback={PAGE_FALLBACK}>
            <FavoritesPage
              articles={favoriteArticles}
              companyColors={companyColors}
              details={details}
              favoriteIds={favoriteIds}
              queue={queue}
              queuedCount={pendingCount}
              favoriteIssue={favoriteIssue}
              deletedItems={deletedItems}
              deleteIssue={deleteIssue}
              syncConfigured={syncConfigured}
              onToggleFavorite={toggleFavorite}
              onDeleteArticle={requestDelete}
              onUndoDelete={undoDelete}
              onNeedDetail={ensureDetails}
              onNavigate={go}
            />
          </Suspense>
        ) : route === 'submit' ? (
          <Suspense fallback={PAGE_FALLBACK}>
            <SubmitPage repo={GITHUB_REPO} onToast={setToast} companies={data.companies} />
          </Suspense>
        ) : (
          <HomePage
            articles={activeArticles}
            topics={data.topics}
            companyColors={companyColors}
            favoriteIds={favoriteIds}
            queue={queue}
            syncConfigured={syncConfigured}
            queuedCount={pendingCount}
            favoriteIssue={favoriteIssue}
            onToggleFavorite={toggleFavorite}
            deletedItems={deletedItems}
            deleteIssue={deleteIssue}
            onDeleteArticle={requestDelete}
            onUndoDelete={undoDelete}
            report={data.report}
            details={details}
            onNeedDetail={ensureDetails}
          />
        )}
      </main>

      <footer className="site-footer">
        <div>
          <div className="footer-brand">
            <strong>AGENTHOT</strong>
            <span className="muted">国内大厂 Agent 技术文章聚合</span>
          </div>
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

      {syncSettingsOpen ? (
        <SyncSettingsDialog
          config={syncConfig}
          onSave={saveSyncConfig}
          onClear={clearSyncConfig}
          onClose={() => setSyncSettingsOpen(false)}
        />
      ) : null}

      {deleteTarget ? (
        <DeleteConfirmDialog
          title={deleteTarget.title || '这篇文章'}
          onConfirm={confirmDelete}
          onCancel={() => setDeleteTarget(null)}
        />
      ) : null}

      {toast ? <div className="toast" role="status">{toast}</div> : null}
    </div>
  )
}
