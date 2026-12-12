import { type ReactNode, useEffect } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { startTracking } from '../tracking/tracker'
import { type Account, needsConsent, needsTopics, useAccount } from './account'

function Waiting() {
  const { isError, isFetching, refetch } = useAccount()
  return (
    <div className="waiting">
      {isError ? (
        <Message kind="error">
          <p>The server cannot be reached.</p>
          <Button variant="secondary" onClick={() => void refetch()} disabled={isFetching}>
            {isFetching ? 'Trying…' : 'Try again'}
          </Button>
        </Message>
      ) : (
        <p role="status" className="skeleton">
          Loading…
        </p>
      )}
    </div>
  )
}

export function RequireAccount() {
  const { data: account } = useAccount()
  const location = useLocation()
  const tracked = account?.consent ? account.id : null
  useEffect(() => (tracked ? startTracking(tracked) : undefined), [tracked])
  if (account === undefined) return <Waiting />
  if (account === null) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (needsTopics(account) && location.pathname !== '/topics') {
    return <Navigate to="/topics" replace />
  }
  if (!needsTopics(account) && needsConsent(account) && location.pathname !== '/consent') {
    return <Navigate to="/consent" replace />
  }
  return <Outlet />
}

/** For the login and registration pages: whoever is logged in continues to their page. */
export function GuestOnly() {
  const { data: account } = useAccount()
  const location = useLocation()
  if (account === undefined) return <Waiting />
  if (account) {
    const from = (location.state as { from?: string } | null)?.from
    return <Navigate to={from ?? '/'} replace />
  }
  return <Outlet />
}

/** Hides a page. The server checks the role again for the data itself. */
export function RequireRole({
  roles,
  children,
}: {
  roles: Account['role'][]
  children: ReactNode
}) {
  const { data: account } = useAccount()
  if (account && roles.includes(account.role)) return children
  return (
    <Page title="No access">
      <p>Your account does not give access to this page.</p>
    </Page>
  )
}
