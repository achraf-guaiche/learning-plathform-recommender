import { type QueryClient, useQuery } from '@tanstack/react-query'
import { ApiError, request, setCsrfToken } from '../api/client'
import type { components } from '../api/schema'
import { forgetSuggestions } from '../content/suggestionCache'
import { flushNow } from '../tracking/tracker'

export type Account = components['schemas']['Account']
export type Credentials = { email: string; password: string }

const ACCOUNT_KEY = ['account']

function remember(account: Account): Account {
  setCsrfToken(account.csrf_token)
  return account
}

async function fetchAccount(): Promise<Account | null> {
  try {
    return remember(await request<Account>('GET', '/auth/me'))
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

/** The logged-in account; null when nobody is logged in. */
export function useAccount() {
  return useQuery({ queryKey: ACCOUNT_KEY, queryFn: fetchAccount, staleTime: 10_000, retry: false })
}

export function setAccount(client: QueryClient, account: Account | null) {
  client.setQueryData(ACCOUNT_KEY, account)
}

async function start(client: QueryClient, path: string, credentials: Credentials) {
  const account = remember(await request<Account>('POST', path, credentials))
  // Nothing from a previous account may remain. The account itself is replaced rather than
  // removed, because the pages on screen are watching it.
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== ACCOUNT_KEY[0] })
  setAccount(client, account)
}

export function logIn(client: QueryClient, credentials: Credentials) {
  return start(client, '/auth/login', credentials)
}

export function register(client: QueryClient, credentials: Credentials) {
  return start(client, '/auth/register', credentials)
}

export async function logOut() {
  // While the session is still open. Does not wait long: logging out matters more.
  await Promise.race([flushNow(), new Promise((done) => setTimeout(done, 1000))])
  try {
    await request('POST', '/auth/logout')
  } catch (error) {
    // An expired session is as good as logged out.
    if (!(error instanceof ApiError && error.status === 401)) throw error
  }
  // A full reload: nothing of the account stays in memory.
  window.location.assign('/login')
}

export async function saveInterests(client: QueryClient, interests: string[]) {
  const account = await request<Account>('PUT', '/auth/me/interests', { interests })
  setAccount(client, remember(account))
  forgetSuggestions(client)
}

export async function saveConsent(client: QueryClient, allow: boolean) {
  const account = await request<Account>('PUT', '/auth/me/consent', { allow })
  setAccount(client, remember(account))
  forgetSuggestions(client)
}

export async function deleteAccount(password: string) {
  await request('DELETE', '/auth/me', { password })
  // As when logging out: nothing of the account stays in memory.
  window.location.assign('/login?account-deleted')
}

/** Staff are not asked: without an answer, nothing is recorded. They can allow it in "Your data". */
export function needsConsent(account: Account) {
  return account.role === 'learner' && account.consent === null
}

export function needsTopics(account: Account) {
  return account.role === 'learner' && !account.onboarded
}
