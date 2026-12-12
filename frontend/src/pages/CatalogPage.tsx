import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { type FormEvent, startTransition, useId, useOptimistic } from 'react'
import { useLocation, useSearchParams } from 'react-router'
import { ApiError, request } from '../api/client'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { ContentCard } from '../content/ContentCard'
import { LANGUAGES, LEVEL_LABELS, TYPE_LABELS } from '../content/format'
import { track } from '../tracking/tracker'
import { useTopics } from './TopicsPage'

type ContentPage = components['schemas']['ContentPage']
type Label = components['schemas']['Label']

const PAGE_SIZE = 12
const FILTERS = ['type', 'level', 'language', 'category', 'tag'] as const
type Filter = (typeof FILTERS)[number]

const entries = (labels: Record<string, string>) =>
  Object.entries(labels).map(([id, label]) => ({ id, label }))

function useCategories() {
  return useQuery({
    queryKey: ['/categories'],
    queryFn: () => request<Label[]>('GET', '/categories'),
    staleTime: Infinity,
    retry: false,
  })
}

function FilterGroup({
  legend,
  name,
  options,
  selected,
  onToggle,
}: {
  legend: string
  name: Filter
  options: { id: string; label: string }[]
  selected: string[]
  onToggle: (name: Filter, value: string) => void
}) {
  return (
    <fieldset className="filter-group">
      <legend>{legend}</legend>
      <div className="chips chips--small">
        {options.map((option) => (
          <label key={option.id} className="chip">
            <input
              type="checkbox"
              checked={selected.includes(option.id)}
              onChange={() => onToggle(name, option.id)}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

export function CatalogPage() {
  const [params, setParams] = useSearchParams()
  // The router applies a new address in a transition: until then, checkboxes would snap back.
  const [shown, show] = useOptimistic(params)
  const location = useLocation()
  const searchId = useId()
  const topics = useTopics()
  const categories = useCategories()
  const page = Math.max(1, Number(params.get('page')) || 1)
  const q = params.get('q') ?? ''
  const active = FILTERS.reduce((count, name) => count + shown.getAll(name).length, 0)

  const query = new URLSearchParams(params)
  query.set('page', String(page))
  query.set('page_size', String(PAGE_SIZE))
  const results = useQuery({
    queryKey: ['catalog', query.toString()],
    queryFn: () => request<ContentPage>('GET', `/contents?${query}`),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const pages = Math.max(1, Math.ceil((results.data?.total ?? 0) / PAGE_SIZE))

  // Every change goes into the address: reload, back and shared links keep the search.
  function navigate(next: URLSearchParams) {
    startTransition(() => {
      show(next)
      setParams(next)
    })
  }

  function update(change: (next: URLSearchParams) => void) {
    const next = new URLSearchParams(shown)
    change(next)
    next.delete('page')
    navigate(next)
  }

  function toggle(name: Filter, value: string) {
    update((next) => {
      const values = next.getAll(name)
      next.delete(name)
      for (const v of values.includes(value)
        ? values.filter((x) => x !== value)
        : [...values, value]) {
        next.append(name, v)
      }
    })
  }

  function onSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = new FormData(event.currentTarget).get('q')
    const value = typeof text === 'string' ? text.trim().slice(0, 100) : ''
    // Here and not when the address changes: going back or reloading is not a new search.
    if (value) track({ type: 'search', value })
    update((next) => (value ? next.set('q', value) : next.delete('q')))
  }

  function goTo(target: number) {
    const next = new URLSearchParams(shown)
    next.set('page', String(target))
    navigate(next)
    window.scrollTo(0, 0)
  }

  const clear = () => navigate(new URLSearchParams())
  const total = results.data?.total

  return (
    <Page title="Catalog" intro="Videos and documents to learn from.">
      <search className="catalog-search">
        <form onSubmit={onSearch}>
          <label htmlFor={searchId}>Search by title</label>
          <div className="catalog-search__row">
            <input
              id={searchId}
              name="q"
              type="search"
              key={q}
              defaultValue={q}
              maxLength={100}
              placeholder="Python, statistics, écoute…"
            />
            <Button type="submit">Search</Button>
          </div>
        </form>
      </search>

      <details className="filters-panel" open={active > 0 || undefined}>
        <summary>
          Filters{active > 0 && <span className="filters-panel__count"> ({active} chosen)</span>}
        </summary>
        <div className="filters-panel__body">
          <FilterGroup
            legend="Type"
            name="type"
            options={entries(TYPE_LABELS)}
            selected={shown.getAll('type')}
            onToggle={toggle}
          />
          <FilterGroup
            legend="Level"
            name="level"
            options={entries(LEVEL_LABELS)}
            selected={shown.getAll('level')}
            onToggle={toggle}
          />
          <FilterGroup
            legend="Language"
            name="language"
            options={LANGUAGES.map(({ value, label }) => ({ id: value, label }))}
            selected={shown.getAll('language')}
            onToggle={toggle}
          />
          {categories.data && (
            <FilterGroup
              legend="Category"
              name="category"
              options={categories.data}
              selected={shown.getAll('category')}
              onToggle={toggle}
            />
          )}
          {topics.data && (
            <FilterGroup
              legend="Topics"
              name="tag"
              options={topics.data}
              selected={shown.getAll('tag')}
              onToggle={toggle}
            />
          )}
        </div>
      </details>

      <div className="results-head">
        <p role="status" aria-live="polite">
          {total === undefined ? '' : total === 1 ? '1 result' : `${total} results`}
          {q && total !== undefined && ` for “${q}”`}
        </p>
        {(active > 0 || q) && (
          <Button variant="quiet" onClick={clear}>
            Clear search and filters
          </Button>
        )}
      </div>

      {results.isError &&
        (results.error instanceof ApiError && results.error.status === 422 ? (
          <Message kind="error">
            <p>This search address contains values that do not exist.</p>
            <Button variant="secondary" onClick={clear}>
              Clear search and filters
            </Button>
          </Message>
        ) : (
          <Message kind="error">
            <p>The catalog could not be loaded.</p>
            <Button variant="secondary" onClick={() => void results.refetch()}>
              Try again
            </Button>
          </Message>
        ))}
      {results.isPending && (
        <ul className="cards" aria-hidden="true">
          {Array.from({ length: 6 }, (_, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: placeholders have no identity
            <li key={i} className="content-card content-card--placeholder" />
          ))}
        </ul>
      )}
      {total === 0 && (
        <div className="empty">
          <p>Nothing matches this search. Try fewer filters or another word.</p>
          <Button variant="secondary" onClick={clear}>
            Clear search and filters
          </Button>
        </div>
      )}
      {results.data && results.data.items.length > 0 && (
        <>
          <ul className="cards" aria-busy={results.isFetching}>
            {results.data.items.map((item) => (
              <li key={item.id}>
                <ContentCard content={item} from={location.search} />
              </li>
            ))}
          </ul>
          {pages > 1 && (
            <nav className="pager" aria-label="Pages">
              <Button variant="secondary" disabled={page <= 1} onClick={() => goTo(page - 1)}>
                Previous
              </Button>
              <span>
                Page {page} of {pages}
              </span>
              <Button variant="secondary" disabled={page >= pages} onClick={() => goTo(page + 1)}>
                Next
              </Button>
            </nav>
          )}
        </>
      )}
    </Page>
  )
}
