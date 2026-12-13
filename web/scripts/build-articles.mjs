import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
export const projectRoot = resolve(here, '..', '..')

export const SOURCE_PATH = resolve(projectRoot, 'data', 'articles.json')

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
  'confidence',
]

export function readArticles(sourcePath = SOURCE_PATH) {
  return JSON.parse(readFileSync(sourcePath, 'utf8'))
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

export function articleDataVersion(sourcePath = SOURCE_PATH) {
  return createHash('sha1').update(readFileSync(sourcePath)).digest('hex').slice(0, 10)
}

function writeJSON(target, value) {
  writeFileSync(target, `${JSON.stringify(value)}\n`, 'utf8')
}

export function writeArticleData(outDir, sourcePath = SOURCE_PATH) {
  if (!existsSync(sourcePath)) throw new Error(`missing ${sourcePath}`)
  const rows = readArticles(sourcePath)
  if (!Array.isArray(rows)) throw new Error('articles.json is not an array')
  const { index, details } = splitArticles(rows)
  mkdirSync(outDir, { recursive: true })
  writeJSON(resolve(outDir, 'articles-index.json'), index)
  writeJSON(resolve(outDir, 'articles-details.json'), details)
  return { count: rows.length, index, details }
}

const invokedDirectly = process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url

if (invokedDirectly) {
  const outIndex = process.argv.indexOf('--out')
  const outDir = outIndex > -1 ? resolve(process.argv[outIndex + 1]) : resolve(projectRoot, 'web', 'public', 'data')
  const { count } = writeArticleData(outDir)
  console.log(`[build-articles] ${count} articles -> ${outDir}`)
}
