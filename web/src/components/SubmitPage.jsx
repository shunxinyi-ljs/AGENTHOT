import React, { useMemo, useState } from 'react'

const SOURCE_HINTS = [
  { test: /meituan\.com/i, name: '美团技术团队' },
  { test: /dewu\.com/i, name: '得物技术' },
  { test: /antgroup\.com|antllm|ant\.com/i, name: '蚂蚁百灵' },
  { test: /hunyuan\.tencent\.com|tencent\.com/i, name: '腾讯混元 / 腾讯技术' },
  { test: /aliyun\.com/i, name: '阿里云开发者社区' },
  { test: /cloud\.tencent\.com/i, name: '腾讯云开发者社区' },
  { test: /infoq\.cn/i, name: 'InfoQ 中文站' },
  { test: /bilibili\.com/i, name: '哔哩哔哩技术' },
  { test: /bytedance\.com|byteDance|jinritemai/i, name: '字节跳动技术' },
  { test: /mp\.weixin\.qq\.com/i, name: '微信公众号（单条入库）' },
]

function extractUrl(text) {
  const match = String(text).match(/https?:\/\/[^\s<>"']+/i)
  return match ? match[0].replace(/[),.;，。；]+$/, '') : ''
}

function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return ''
  }
}

function hintFor(url) {
  const hit = SOURCE_HINTS.find((item) => item.test.test(url))
  return hit ? hit.name : ''
}

export default function SubmitPage({ repo, onToast, companies }) {
  const [rawUrl, setRawUrl] = useState('')
  const [company, setCompany] = useState('')
  const [articleTitle, setArticleTitle] = useState('')
  const [note, setNote] = useState('')

  const url = extractUrl(rawUrl)
  const host = hostOf(url)
  const hint = hintFor(url)
  const isWechat = /mp\.weixin\.qq\.com/i.test(url)
  const repoReady = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo || '')
  const companyNames = useMemo(
    () => (companies || []).map((item) => item.name).filter(Boolean),
    [companies],
  )

  const issue = useMemo(() => {
    if (!url) return null
    const title = `[补录] ${company || hint || host || '新文章'} · ${url.slice(0, 80)}`
    const body = [
      `<!-- AGENTHOT_URL: ${url} -->`,
      articleTitle.trim() ? `AGENTHOT_TITLE: ${articleTitle.trim()}` : '',
      '',
      '## AGENTHOT 补录请求',
      '',
      `- 文章链接：${url}`,
      `- 建议公司：${company || hint || '待自动判断'}`,
      `- 备注：${note.trim() || '无'}`,
      '',
      '> 由 AGENTHOT「贴链接」页生成。Actions 会抓取标题、发布时间与 h2/h3 大纲，不保存正文。微信链接仅单条抓取。',
    ].join('\n')
    const base = `https://github.com/${repo}/issues/new`
    const params = new URLSearchParams({ title, body })
    return { title, body, href: `${base}?${params.toString()}` }
  }, [url, company, hint, host, note, articleTitle, repo])

  const copyIssueLink = async () => {
    if (!issue) {
      onToast('请先粘贴一个有效链接')
      return
    }
    try {
      await navigator.clipboard.writeText(issue.href)
      onToast('Issue 链接已复制')
    } catch {
      onToast('复制失败，请手动复制')
    }
  }

  return (
    <div className="submit-page">
      <section className="submit-hero">
        <div>
          <h1>把下一篇，带进来。</h1>
          <p>贴一个链接，给这份文章集添一点新的。标题、公司和备注，都可以稍后再填。</p>
        </div>
        <div className="collection-note">
          <span>文章补录</span>
          <p>只需要一个公开可访问的链接</p>
          <span>生成预填 Issue，由你确认提交</span>
        </div>
      </section>

      <div className="submit-grid">
        <section className="submit-card">
          <label className="field field--link">
            <span>先贴一个文章链接</span>
            <input
              type="text"
              value={rawUrl}
              onChange={(event) => setRawUrl(event.target.value)}
              placeholder="https://tech.meituan.com/2026/..."
              spellCheck="false"
              autoFocus
            />
          </label>
          {rawUrl && !url ? <p className="field-warn">没有识别到 http(s) 链接，请检查粘贴内容。</p> : null}
          {url ? (
            <p className="field-ok">
              识别到 <code>{host}</code>
              {hint ? ` · 推测来源：${hint}` : ''}
            </p>
          ) : null}
          {isWechat ? (
            <p className="field-ok">
              微信链接现在可以提交：Actions 只对这一条链接尝试抓取标题、公众号、发布时间与首段摘录，
              不做批量、不递归。若被风控拦截，会保留链接并标为「待补全」。
            </p>
          ) : null}

          <details className="optional-fields">
            <summary>补充一点信息（可选）</summary>
            <div className="optional-fields-body">
          <label className="field">
            <span>文章标题（可选，解析失败时使用）</span>
            <input
              type="text"
              value={articleTitle}
              onChange={(event) => setArticleTitle(event.target.value.slice(0, 120))}
              placeholder="留空则自动从页面解析"
              spellCheck="false"
            />
          </label>

          <label className="field">
            <span>建议公司（可选）</span>
            <input
              type="text"
              value={company}
              onChange={(event) => setCompany(event.target.value)}
              placeholder={hint || '例如：美团技术团队'}
              list="company-options"
            />
            <datalist id="company-options">
              {companyNames.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          </label>

          <label className="field">
            <span>备注（可选）</span>
            <textarea
              value={note}
              onChange={(event) => setNote(event.target.value.slice(0, 500))}
              rows={3}
              placeholder="例如：这是 Agent 评测系列的第 3 篇；或补充真实发布时间。"
            />
            <em className="field-count">{note.length}/500</em>
          </label>
            </div>
          </details>

          <p className="submit-helper">本站无需登录或 token。这里只生成预填好的 GitHub Issue，不会自动提交；由你在 GitHub 确认后，Actions 才会抓取并入库。</p>

          {!repoReady ? (
            <p className="field-warn">
              当前仓库地址无效 <code>{repo || '（空）'}</code>。部署前请在 <code>web/.env</code> 里设置
              <code>VITE_GITHUB_REPO=用户名/AGENTHOT</code> 并重新构建。
            </p>
          ) : null}

          <div className="submit-actions">
            {issue ? (
              <a className="primary-btn" href={issue.href} target="_blank" rel="noopener noreferrer">
                打开 GitHub Issue
                <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
                  <path
                    d="M7 17 17 7M9 7h8v8"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </a>
            ) : (
              <button className="primary-btn" disabled>
                打开 GitHub Issue
              </button>
            )}
            <button className="ghost-btn" onClick={copyIssueLink} disabled={!issue}>
              复制 Issue 链接
            </button>
          </div>
        </section>

        <aside className="submit-side">
          <div className="side-card">
            <h3>它会怎么处理？</h3>
            <ol className="side-steps">
              <li>
                <strong>创建 Issue</strong>
                <span>预填链接、公司与备注，你确认后提交。</span>
              </li>
              <li>
                <strong>Actions 抓取</strong>
                <span>只读标题、发布时间、URL、首段与 h2/h3，不存正文；微信仅单条。</span>
              </li>
              <li>
                <strong>自动入库</strong>
                <span>去重后写入 articles.json，下次构建上线。</span>
              </li>
            </ol>
          </div>

          <div className="side-card">
            <h3>提交前检查</h3>
            <ul className="side-list">
              <li>链接可公开访问，不需要登录或付费。</li>
              <li>文章发布时间在近一年窗口内。</li>
              <li>内容与 Agent / LLM 应用相关，而非纯产品营销。</li>
              <li>优先官方技术博客、官方公众号、技术社区官方号。</li>
            </ul>
          </div>

          {issue ? (
            <div className="side-card side-card--preview">
              <h3>Issue 预览</h3>
              <p className="preview-title">{issue.title}</p>
              <pre>{issue.body}</pre>
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  )
}
