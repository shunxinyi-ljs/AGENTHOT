import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
export const projectRoot = resolve(here, '..', '..')

export const SOURCE_PATH = resolve(projectRoot, 'data', 'articles.json')
export const DELETED_PATH = resolve(projectRoot, 'data', 'deleted.json')

export const INDEX_FIELDS = [
  'id',
  'company',
  'source',
  'title',
  'url',
  'published_at',
  'summary',
  'tags',
  'collected_at',
  'tag_status',
]

const TRACKING_PARAMS = new Set([
  'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
  'spm', 'from', 'frompage', 'traceid', 'policyid', 'scene', 'srcid',
  'sharer_sharetime', 'sharer_shareid', 'share_token', 'wxshare',
])

function keepParam(host, key) {
  const low = key.toLowerCase()
  if (host === 'mp.weixin.qq.com') return ['__biz', 'mid', 'idx', 'sn'].includes(key)
  if (host.endsWith('infoq.cn')) return !low.startsWith('utm_')
  if (host.endsWith('cloud.tencent.com')) {
    return !['policyid', 'traceid', 'frompage', 'from'].includes(low)
  }
  return !TRACKING_PARAMS.has(low)
}

export function canonicalUrl(value) {
  let raw = String(value || '').trim()
  if (!raw) return ''
  if (raw.startsWith('//')) raw = `https:${raw}`
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(raw)) return raw
  let parsed
  try {
    parsed = new URL(raw)
  } catch {
    return raw
  }
  const host = parsed.hostname.toLowerCase()
  let path = parsed.pathname || '/'
  let params = []
  for (const [key, value] of parsed.searchParams) {
    if (keepParam(host, key)) params.push([key, value])
  }
  if (host.endsWith('tech.dewu.com')) params = params.filter(([key]) => key === 'id')
  if (host.endsWith('ant-ling.com')) path = path.replace(/\/+$/, '') || '/'
  if (path !== '/' && path.endsWith('/')) path = path.replace(/\/+$/, '')
  const search = new URLSearchParams(params).toString()
  return `${parsed.protocol}//${parsed.host}${path}${search ? `?${search}` : ''}`
}

export function readArticles(sourcePath = SOURCE_PATH) {
  return JSON.parse(readFileSync(sourcePath, 'utf8'))
}

export function readDeleted(deletedPath = DELETED_PATH) {
  if (!deletedPath || !existsSync(deletedPath)) return []
  try {
    const data = JSON.parse(readFileSync(deletedPath, 'utf8'))
    return Array.isArray(data) ? data : []
  } catch {
    return []
  }
}

export function filterDeleted(rows, deleted = []) {
  if (!deleted.length) return rows
  const ids = new Set()
  const urls = new Set()
  for (const entry of deleted) {
    if (entry && entry.id) ids.add(String(entry.id))
    const url = canonicalUrl(entry && entry.url)
    if (url) urls.add(url)
  }
  return rows.filter((row) => !ids.has(String(row.id)) && !urls.has(canonicalUrl(row.url)))
}

export function splitArticles(rows) {
  const index = []
  const details = []
  for (const row of rows) {
    const card = {}
    for (const field of INDEX_FIELDS) {
      if (row[field] !== undefined) card[field] = row[field]
    }
    if (row.favorite === true) card.favorite = true
    if (row.is_agent === false) card.is_agent = false
    index.push(card)

    const detail = { id: row.id }
    if (row.intro) detail.intro = row.intro
    if (Array.isArray(row.outline) && row.outline.length) detail.outline = row.outline
    details.push(detail)
  }
  return { index, details }
}

export function articleDataVersion(sourcePath = SOURCE_PATH, deletedPath = DELETED_PATH) {
  const hash = createHash('sha1').update(readFileSync(sourcePath))
  if (deletedPath && existsSync(deletedPath)) hash.update(readFileSync(deletedPath))
  return hash.digest('hex').slice(0, 10)
}

function writeJSON(target, value) {
  writeFileSync(target, `${JSON.stringify(value)}\n`, 'utf8')
}

export function writeArticleData(outDir, sourcePath = SOURCE_PATH, deletedPath = DELETED_PATH) {
  if (!existsSync(sourcePath)) throw new Error(`missing ${sourcePath}`)
  const allRows = readArticles(sourcePath)
  if (!Array.isArray(allRows)) throw new Error('articles.json is not an array')
  const rows = filterDeleted(allRows, readDeleted(deletedPath))
  const { index, details } = splitArticles(rows)
  mkdirSync(outDir, { recursive: true })
  writeJSON(resolve(outDir, 'articles-index.json'), index)
  writeJSON(resolve(outDir, 'articles-details.json'), details)
  return { count: rows.length, removed: allRows.length - rows.length, index, details }
}

const invokedDirectly = process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url

if (invokedDirectly) {
  const outIndex = process.argv.indexOf('--out')
  const outDir = outIndex > -1 ? resolve(process.argv[outIndex + 1]) : resolve(projectRoot, 'web', 'public', 'data')
  const sourceIndex = process.argv.indexOf('--source')
  const sourcePath = sourceIndex > -1 ? resolve(process.argv[sourceIndex + 1]) : SOURCE_PATH
  const deletedIndex = process.argv.indexOf('--deleted')
  const deletedPath = deletedIndex > -1 ? resolve(process.argv[deletedIndex + 1]) : DELETED_PATH
  const { count, removed } = writeArticleData(outDir, sourcePath, deletedPath)
  console.log(`[build-articles] ${count} articles (${removed} deleted) -> ${outDir}`)
}
