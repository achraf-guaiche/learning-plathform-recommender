import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { request } from '../api/client'
import type { components } from '../api/schema'
import { useAccount } from '../auth/account'
import { Page } from '../components/Page'
import { ContentCard } from '../content/ContentCard'
import { Suggestions } from '../content/Suggestions'
import { useTopics } from './TopicsPage'

type ContentPage = components['schemas']['ContentPage']

function LearnerTopics({ interests }: { interests: string[] }) {
  const { data: topics } = useTopics()
  if (!topics) return null
  const labels = topics.filter((topic) => interests.includes(topic.id)).map((t) => t.label)
  return (
    <section>
      <h2>Your topics</h2>
      {labels.length > 0 ? (
        <ul className="tags">
          {labels.map((label) => (
            <li key={label}>{label}</li>
          ))}
        </ul>
      ) : (
        <p>You have not chosen any topic yet.</p>
      )}
      <Link to="/topics">{labels.length > 0 ? 'Change topics' : 'Choose topics'}</Link>
    </section>
  )
}

function Newest() {
  const newest = useQuery({
    queryKey: ['catalog', 'newest'],
    queryFn: () => request<ContentPage>('GET', '/contents?page_size=4'),
    retry: false,
  })
  if (newest.isError || newest.data?.total === 0) {
    return (
      <section className="empty">
        <h2>Nothing to show yet</h2>
        <p>Videos and documents will appear here once they are published.</p>
      </section>
    )
  }
  return (
    <section aria-labelledby="newest-title">
      <div className="section-head">
        <h2 id="newest-title">New in the catalog</h2>
        <Link to="/catalog">Browse the whole catalog</Link>
      </div>
      {newest.data ? (
        <ul className="cards">
          {newest.data.items.map((item) => (
            <li key={item.id}>
              <ContentCard content={item} />
            </li>
          ))}
        </ul>
      ) : (
        <p role="status" className="skeleton">
          Loading…
        </p>
      )}
    </section>
  )
}

export function HomePage() {
  const { data: account } = useAccount()
  return (
    <Page title="Welcome">
      {account?.role === 'learner' && (
        <>
          <Suggestions
            title="Recommended for you"
            path="/recommendations"
            empty="Nothing to suggest for now. New content will appear here."
          />
          <LearnerTopics interests={account.interests} />
        </>
      )}
      <Newest />
    </Page>
  )
}
