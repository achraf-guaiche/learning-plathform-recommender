import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useRef, useState } from 'react'
import { ApiError, request } from '../../api/client'
import type { components } from '../../api/schema'
import { useAccount } from '../../auth/account'
import { Button } from '../../components/Button'
import { Message } from '../../components/Message'
import { Page } from '../../components/Page'
import { formatDate } from '../../content/format'

type User = components['schemas']['UserOut']
type UserPage = components['schemas']['UserPage']
type Role = components['schemas']['Role']

const PAGE_SIZE = 20

const ROLES: Record<Role, { label: string; can: string }> = {
  learner: {
    label: 'Learner',
    can: 'They will only see the catalog and their own pages.',
  },
  developer: {
    label: 'Developer',
    can: 'They will be able to train and compare algorithms, but not manage contents or users.',
  },
  admin: {
    label: 'Admin',
    can: 'They will be able to manage contents and users, and to change your role.',
  },
}

const ROLE_OPTIONS = Object.entries(ROLES).map(([value, { label }]) => (
  <option key={value} value={value}>
    {label}
  </option>
))

function UserRow({ user, onChanged }: { user: User; onChanged: (role: Role) => void }) {
  const select = useRef<HTMLSelectElement>(null)
  const [chosen, setChosen] = useState<Role | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const asking = chosen !== null && chosen !== user.role

  function close() {
    setChosen(null)
    // The buttons just used disappear: keep the keyboard here.
    select.current?.focus()
  }

  async function confirm() {
    setPending(true)
    setError('')
    try {
      const path = `/admin/users/${user.id}/role`
      onChanged((await request<User>('PUT', path, { role: chosen })).role)
      setDone(true)
      close()
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong. Try again.')
    } finally {
      setPending(false)
    }
  }

  return (
    <>
      <div className="field">
        <select
          ref={select}
          aria-label={`Role of ${user.email}`}
          value={chosen ?? user.role}
          // Not disabled: a disabled field loses the keyboard focus.
          onChange={(event) => {
            if (pending) return
            setChosen(event.target.value as Role)
            setDone(false)
            setError('')
          }}
        >
          {ROLE_OPTIONS}
        </select>
      </div>
      {asking && (
        <div className="users__confirm">
          <p role="status">
            Change the role of <strong>{user.email}</strong> to {ROLES[chosen].label.toLowerCase()}?{' '}
            {ROLES[chosen].can}
          </p>
          <div className="actions">
            <Button onClick={() => void confirm()} disabled={pending}>
              {pending ? 'Changing…' : `Make ${ROLES[chosen].label.toLowerCase()}`}
            </Button>
            <Button variant="quiet" onClick={close} disabled={pending}>
              Cancel
            </Button>
          </div>
          {error && <Message kind="error">{error}</Message>}
        </div>
      )}
      {done && (
        <div className="users__confirm">
          <Message kind="success">Role changed. It applies from their next page.</Message>
        </div>
      )}
    </>
  )
}

export function UsersPage() {
  const { data: account } = useAccount()
  const client = useQueryClient()
  const [role, setRole] = useState<Role | ''>('')
  const [text, setText] = useState('')
  const [page, setPage] = useState(1)
  const users = useQuery({
    queryKey: ['admin-users', role, text, page],
    queryFn: () =>
      request<UserPage>('POST', '/admin/users/search', {
        text,
        role: role || null,
        page,
        page_size: PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const pages = Math.max(1, Math.ceil((users.data?.total ?? 0) / PAGE_SIZE))

  function onSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const typed = new FormData(event.currentTarget).get('text')
    setText(typeof typed === 'string' ? typed.trim() : '')
    setPage(1)
  }

  /** The row stays in place, even when it no longer matches the role chosen above. */
  function changed(id: string, next: Role) {
    client.setQueryData<UserPage>(
      ['admin-users', role, text, page],
      (data) =>
        data && { ...data, items: data.items.map((u) => (u.id === id ? { ...u, role: next } : u)) },
    )
  }

  return (
    <Page title="Users" intro="Who has an account, and what they may do.">
      <search>
        <form className="filters" onSubmit={onSearch}>
          <div className="field">
            <label htmlFor="users-role">Role</label>
            <select
              id="users-role"
              value={role}
              onChange={(event) => {
                setRole(event.target.value as Role | '')
                setPage(1)
              }}
            >
              <option value="">All</option>
              {ROLE_OPTIONS}
            </select>
          </div>
          <div className="field">
            <label htmlFor="users-text">Email</label>
            <input id="users-text" name="text" type="search" maxLength={320} autoComplete="off" />
          </div>
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
      </search>

      {users.isError && (
        <Message kind="error">
          <p>{users.error.message}</p>
          <Button variant="secondary" onClick={() => void users.refetch()}>
            Try again
          </Button>
        </Message>
      )}
      {users.isPending && (
        <p role="status" className="skeleton">
          Loading users…
        </p>
      )}
      {users.data?.total === 0 && <p className="empty">No account matches these filters.</p>}
      {users.data && users.data.total > 0 && (
        <>
          <ul className="users" aria-label="Users">
            {users.data.items.map((user) => (
              <li key={user.id}>
                <div className="users__who">
                  <span className="users__email">{user.email}</span>
                  <span className="users__details">
                    Joined <time dateTime={user.created_at}>{formatDate(user.created_at)}</time> ·{' '}
                    <span title={user.id}>ID {user.id.slice(0, 8)}</span>
                  </span>
                </div>
                {user.id === account?.id ? (
                  <p className="users__own">
                    <strong>{ROLES[user.role].label}</strong> (you). Only another admin can change
                    your role, so that one always remains.
                  </p>
                ) : (
                  <UserRow user={user} onChanged={(next) => changed(user.id, next)} />
                )}
              </li>
            ))}
          </ul>
          <nav className="pager" aria-label="Pages">
            <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <span>
              Page {page} of {pages} · {users.data.total} in all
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
