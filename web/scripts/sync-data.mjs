import { cpSync, existsSync, mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const webRoot = resolve(here, '..')
const projectRoot = resolve(webRoot, '..')
const outDir = resolve(webRoot, 'public', 'data')
mkdirSync(outDir, { recursive: true })

const files = [
  ['data/articles.json', 'articles.json'],
  ['config/tags.json', 'tags.json'],
  ['config/sources.json', 'sources.json'],
  ['data/crawl-report.json', 'crawl-report.json'],
  ['data/tags-history.json', 'tags-history.json'],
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
