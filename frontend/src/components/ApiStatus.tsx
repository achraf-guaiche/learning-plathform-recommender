import { useQuery } from '@tanstack/react-query'
import { fetchReadiness, type Readiness } from '../api/health'
import { Button } from './Button'

const SERVICE_NAMES: Record<keyof Readiness['checks'], string> = {
  database: 'Database',
  redis: 'Job queue',
  storage: 'File storage',
}

export function ApiStatus() {
  const { data, isError, isFetching, refetch } = useQuery({
    queryKey: ['readiness'],
    queryFn: fetchReadiness,
    retry: false,
    refetchInterval: 10_000,
  })

  if (isError) {
    return (
      <section className="card" role="alert">
        <p className="status status--error">✕ API unreachable</p>
        <p>Check that the API container is running.</p>
        <Button variant="secondary" onClick={() => void refetch()} disabled={isFetching}>
          {isFetching ? 'Checking…' : 'Check again'}
        </Button>
      </section>
    )
  }

  if (!data) {
    return (
      <section className="card" role="status">
        <p className="status skeleton">Checking the API…</p>
      </section>
    )
  }

  const ready = data.status === 'ready'
  const services = Object.keys(SERVICE_NAMES) as (keyof Readiness['checks'])[]
  return (
    <section className="card" role="status">
      <p className={`status ${ready ? 'status--ok' : 'status--error'}`}>
        {ready ? '✓ API connected' : '! API connected, but a service is down'}
      </p>
      <ul>
        {services.map((service) => (
          <li key={service}>
            <span>{SERVICE_NAMES[service]}</span>
            <span>{data.checks[service] ? 'Working' : 'Down'}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
