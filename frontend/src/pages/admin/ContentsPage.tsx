import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'
import { request } from '../../api/client'
import type { components } from '../../api/schema'
import { Button } from '../../components/Button'
import { Message } from '../../components/Message'
import { Page } from '../../components/Page'
import { formatBytes, formatDate, STATUS_LABELS, TYPE_LABELS } from '../../content/format'

type ContentPage = components['schemas']['AdminContentPage']
type Status = components['schemas']['Status']

const PAGE_SIZE = 20

export function ContentsPage() {
  const [status, setStatus] = useState<Status | ''>('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
  if (status) params.set('status', status)
  if (search) params.set('q', search)
  const contents = useQuery({
    queryKey: ['admin-contents', status, search, page],
    queryFn: () => request<ContentPage>('GET', `/admin/contents?${params}`),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const pages = Math.max(1, Math.ceil((contents.data?.total ?? 0) / PAGE_SIZE))

  function onSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = new FormData(event.currentTarget).get('q')
    setSearch(typeof text === 'string' ? text.trim().slice(0, 100) : '')
    setPage(1)
  }

  return (
    <Page title="Contents" intro="Every video and PDF, including drafts and hidden ones.">
      <div className="actions">
        <Link className="button button--primary" to="/admin/contents/new">
          Add content
        </Link>
      </div>
      <search>
        <form className="filters" onSubmit={onSearch}>
          <div className="field">
            <label htmlFor="contents-status">Status</label>
            <select
              id="contents-status"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value as Status | '')
                setPage(1)
              }}
            >
              <option value="">All</option>
              {Object.entries(STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="contents-q">Title</label>
            <input id="contents-q" name="q" type="search" maxLength={100} />
          </div>
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
      </search>

      {contents.isError && (
        <Message kind="error">
          <p>{contents.error.message}</p>
          <Button variant="secondary" onClick={() => void contents.refetch()}>
            Try again
          </Button>
        </Message>
      )}
      {contents.isPending && (
        <p role="status" className="skeleton">
          Loading contents…
        </p>
      )}
      {contents.data?.total === 0 && (
        <div className="empty">
          <p>
            {status || search
              ? 'No content matches these filters.'
              : 'No content yet. Add the first one.'}
          </p>
        </div>
      )}
      {contents.data && contents.data.total > 0 && (
        <>
          {/* biome-ignore lint/a11y/noNoninteractiveTabindex: a table that scrolls sideways must be reachable with the keyboard */}
          <section className="table-scroll" tabIndex={0} aria-label="Contents">
            <table>
              <thead>
                <tr>
                  <th scope="col">Title</th>
                  <th scope="col">Type</th>
                  <th scope="col">Status</th>
                  <th scope="col">File</th>
                  <th scope="col">Last change</th>
                </tr>
              </thead>
              <tbody>
                {contents.data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="cell-title">
                      <Link to={`/admin/contents/${item.id}`}>{item.title}</Link>
                    </td>
                    <td>{TYPE_LABELS[item.type]}</td>
                    <td>
                      <span className={`badge badge--${item.status}`}>
                        {STATUS_LABELS[item.status]}
                      </span>
                    </td>
                    <td>
                      {item.file_size_bytes === null ? 'None' : formatBytes(item.file_size_bytes)}
                    </td>
                    <td>
                      <time dateTime={item.updated_at}>{formatDate(item.updated_at)}</time>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <nav className="pager" aria-label="Pages">
            <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <span>
              Page {page} of {pages} · {contents.data.total} in all
            </span>
            <Button variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </nav>
        </>
      )}
    </Page>
  )
}
