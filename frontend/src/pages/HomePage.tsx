import { Link } from 'react-router'
import { useAccount } from '../auth/account'
import { Page } from '../components/Page'
import { useTopics } from './TopicsPage'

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

export function HomePage() {
  const { data: account } = useAccount()
  return (
    <Page title="Welcome">
      <section className="empty">
        <h2>No courses yet</h2>
        <p>Videos and documents will appear here once they are added.</p>
      </section>
      {account?.role === 'learner' && <LearnerTopics interests={account.interests} />}
    </Page>
  )
}
