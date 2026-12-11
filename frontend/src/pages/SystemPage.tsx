import { ApiStatus } from '../components/ApiStatus'
import { Page } from '../components/Page'

export function SystemPage() {
  return (
    <Page title="System status" intro="Checked every 10 seconds.">
      <ApiStatus />
    </Page>
  )
}
