import { cpSync, existsSync, mkdirSync, rmSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { writeArticleData } from './build-articles.mjs'
import { writeSiteMeta } from './build-site-meta.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const webRoot = resolve(here, '..')
const projectRoot = resolve(webRoot, '..')
const outDir = resolve(webRoot, 'public', 'data')
mkdirSync(outDir, { recursive: true })

const files = [
  ['config/tags.json', 'tags.json'],
  ['config/sources.json', 'sources.json'],
  ['data/crawl-report.json', 'crawl-report.json'],
]

for (const [from, to] of files) {
  const source = resolve(projectRoot, from)
  if (!existsSync(source)) {
    console.warn(`[sync-data] missing ${from}, skipped`)
    continue
  }
  cpSync(source, resolve(outDir, to))
  console.log(`[sync-data] ${from} -> public/data/${to}`)
}

const { count } = writeArticleData(outDir)
const meta = writeSiteMeta(outDir)
rmSync(resolve(outDir, 'articles.json'), { force: true })
rmSync(resolve(outDir, 'tags-history.json'), { force: true })
console.log(`[sync-data] data/articles.json -> public/data/articles-index.json + articles-details.json (${count} articles)`)
console.log(`[sync-data] site meta -> public/data/site-meta.json (${meta.topics.length} topics, ${meta.companies.length} companies)`)
