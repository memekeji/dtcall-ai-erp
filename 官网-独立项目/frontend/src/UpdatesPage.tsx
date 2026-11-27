import type { Release, PublicData } from './api'
import './updates-page.css'

export function UpdatesPage({ data }: { data: PublicData }) {
  const releases = [...data.releases].sort((left, right) => Date.parse(right.publishedAt) - Date.parse(left.publishedAt))

  return (
    <main id="main-content" className="public-site public-inner-page updates-page" tabIndex={-1}>
      <section className="inner-opening updates-opening">
        <div className="section-shell">
          <h1>更新日志</h1>
          <p>DT 企业智能管理系统正式发布的版本记录、功能变化与安装包信息。</p>
        </div>
      </section>

      <section id="release-packages" className="section-shell updates-list-section" aria-label="DT 企业智能管理系统版本记录">
        <header className="listing-heading">
          <h2>版本记录</h2>
          <p>在线升级请在已部署的 DT 系统内发起；此处提供已发布版本说明及可用的离线更新包。</p>
        </header>

        {releases.length ? (
          <ol className="updates-list">
            {releases.map((release) => <ReleaseEntry key={release.id || `${release.version}-${release.publishedAt}`} release={release} />)}
          </ol>
        ) : <p className="updates-empty">暂无已发布版本。</p>}
      </section>
    </main>
  )
}

function ReleaseEntry({ release }: { release: Release }) {
  const publishedDate = release.publishedAt ? release.publishedAt.slice(0, 10) : ''
  const notes = release.releaseNotesMarkdown?.trim() || release.highlights.join('\n') || release.summary

  return (
    <li className="update-entry">
      <aside className="update-identity">
        <span className="version-pill">{release.version}</span>
        {publishedDate && <time dateTime={release.publishedAt}>{publishedDate}</time>}
      </aside>
      <article className="update-content">
        <h2>{release.title || `DT 企业智能管理系统 ${release.version}`}</h2>
        <p className="update-summary">{release.summary}</p>
        {notes && <div className="release-notes" aria-label={`${release.version} 更新内容`}>
          {notes.split(/\r?\n/).map((line, index) => {
            const content = line.trim()
            if (!content) return null
            const heading = content.match(/^#{1,3}\s+(.+)$/)
            const bullet = content.match(/^[-*]\s+(.+)$/)
            if (heading) return <h3 key={index}>{heading[1]}</h3>
            if (bullet) return <p className="release-note-item" key={index}>{bullet[1]}</p>
            return <p key={index}>{content}</p>
          })}
        </div>}

        <dl className="update-facts">
          {release.channel && <div><dt>发布渠道</dt><dd>{release.channel}</dd></div>}
          {release.platform && <div><dt>目标平台</dt><dd>{release.platform}</dd></div>}
          {release.build && <div><dt>构建号</dt><dd>{release.build}</dd></div>}
          {release.packageSize ? <div><dt>安装包大小</dt><dd>{formatPackageSize(release.packageSize)}</dd></div> : null}
        </dl>

        {release.checksum && <div className="update-checksum"><span>{(release.checksumType || 'SHA-256').toUpperCase()}</span><code>{release.checksum}</code></div>}
        {release.packageUrl ? <a className="primary-action update-download" href={release.packageUrl}>
          获取更新包 <i className="site-arrow down" aria-hidden="true" />
        </a> : <p className="package-unavailable">暂未提供更新包</p>}
      </article>
    </li>
  )
}

function formatPackageSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}
