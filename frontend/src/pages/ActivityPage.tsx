import { useInfiniteQuery } from '@tanstack/react-query'
import { request } from '../api/client'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import { Message } from '../components/Message'
import { Page } from '../components/Page'

type Entry = components['schemas']['AuditEntryOut']
type AuditPage = components['schemas']['AuditPage']

const ACTIONS: Record<string, string> = {
  'user.role_changed': 'Role changed',
  'user.deleted': 'Account deleted',
  'content.published': 'Content published',
  'content.hidden': 'Content hidden',
  'content.deleted': 'Content deleted',
  'config.published': 'Algorithm published',
}

function describe({ details }: Entry) {
  return details.from && details.to ? `${details.from} → ${details.to}` : ''
}

export function ActivityPage() {
  const log = useInfiniteQuery({
    queryKey: ['audit-log'],
    queryFn: ({ pageParam }) =>
      request<AuditPage>('GET', `/admin/audit-log${pageParam ? `?before=${pageParam}` : ''}`),
    initialPageParam: 0,
    getNextPageParam: (page) => page.next_before,
    retry: false,
  })
  const entries = log.data?.pages.flatMap((page) => page.items) ?? []
  return (
    <Page title="Activity log" intro="Sensitive actions, newest first. Entries cannot be changed.">
      {log.isError && (
        <Message kind="error">
          <p>{log.error.message}</p>
          <Button variant="secondary" onClick={() => void log.refetch()}>
            Try again
          </Button>
        </Message>
      )}
      {log.isPending && (
        <p role="status" className="skeleton">
          Loading the log…
        </p>
      )}
      {log.data && entries.length === 0 && <p className="empty">Nothing recorded yet.</p>}
      {entries.length > 0 && (
        // A table that scrolls sideways must be reachable with the keyboard (axe rule
        // scrollable-region-focusable).
        // biome-ignore lint/a11y/noNoninteractiveTabindex: see above
        <section className="table-scroll" tabIndex={0} aria-label="Activity log">
          <table>
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Action</th>
                <th scope="col">Change</th>
                <th scope="col">Target</th>
                <th scope="col">Done by</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id}>
                  <td>
                    <time dateTime={entry.occurred_at}>
                      {new Date(entry.occurred_at).toLocaleString('en-GB', {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </time>
                  </td>
                  <td>{ACTIONS[entry.action] ?? entry.action}</td>
                  <td>{describe(entry)}</td>
                  <td title={entry.target_id}>{entry.target_id.slice(0, 8)}</td>
                  <td title={entry.actor_id ?? undefined}>
                    {entry.actor_id?.slice(0, 8) ?? 'Terminal'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {log.hasNextPage && (
        <Button
          variant="secondary"
          onClick={() => void log.fetchNextPage()}
          disabled={log.isFetchingNextPage}
        >
          {log.isFetchingNextPage ? 'Loading…' : 'Show older entries'}
        </Button>
      )}
    </Page>
  )
}
