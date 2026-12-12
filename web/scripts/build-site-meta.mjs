import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
export const projectRoot = resolve(here, '..', '..')

function readJSON(path, fallback) {
  try {
    return existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : fallback
  } catch {
    return fallback
  }
}

export function writeSiteMeta(outDir, root = projectRoot) {
  const tags = readJSON(resolve(root, 'config', 'tags.json'), {})
  const sources = readJSON(resolve(root, 'config', 'sources.json'), {})
  const report = readJSON(resolve(root, 'data', 'crawl-report.json'), null)
  const tagHistory = readJSON(resolve(root, 'data', 'tags-history.json'), [])
  const meta = {
    topics: Array.isArray(tags.topics) ? tags.topics : [],
    companies: Array.isArray(sources.companies) ? sources.companies : [],
    report,
    tagHistory: Array.isArray(tagHistory) ? tagHistory : [],
  }
  mkdirSync(outDir, { recursive: true })
  writeFileSync(resolve(outDir, 'site-meta.json'), `${JSON.stringify(meta)}\n`, 'utf8')
  return meta
}

const invokedDirectly = process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url

if (invokedDirectly) {
  const outIndex = process.argv.indexOf('--out')
  const outDir = outIndex > -1 ? resolve(process.argv[outIndex + 1]) : resolve(projectRoot, 'web', 'public', 'data')
  const meta = writeSiteMeta(outDir)
  console.log(
    `[build-site-meta] ${meta.topics.length} topics, ${meta.companies.length} companies -> ${outDir}`,
  )
}
