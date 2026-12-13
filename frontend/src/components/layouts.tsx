import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { ApiError } from '../api/client'
import { type Account, logOut, needsConsent, needsTopics, useAccount } from '../auth/account'
import { Button } from './Button'
import { Message } from './Message'

const NAVIGATION: { to: string; label: string; roles: Account['role'][] }[] = [
  { to: '/', label: 'Home', roles: ['learner', 'developer', 'admin'] },
  { to: '/catalog', label: 'Catalog', roles: ['learner', 'developer', 'admin'] },
  { to: '/topics', label: 'Your topics', roles: ['learner'] },
  { to: '/system', label: 'System status', roles: ['developer', 'admin'] },
  { to: '/admin/contents', label: 'Contents', roles: ['admin'] },
  { to: '/admin/users', label: 'Users', roles: ['admin'] },
  { to: '/activity', label: 'Activity log', roles: ['admin'] },
  { to: '/your-data', label: 'Your data', roles: ['learner', 'developer', 'admin'] },
]

function Wordmark() {
  return (
    <span className="wordmark">
      <span className="wordmark__mark">Learning</span> platform
    </span>
  )
}

/** Keyboard and screen-reader users start at the new page's content after a navigation. */
function useFocusOnNavigation() {
  const main = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  const previous = useRef(pathname)
  useEffect(() => {
    if (previous.current === pathname) return
    previous.current = pathname
    window.scrollTo(0, 0)
    main.current?.focus()
  }, [pathname])
  return main
}

function LogOut() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function onClick() {
    setPending(true)
    setError('')
    try {
      await logOut()
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'You are still logged in. Try again.')
      setPending(false)
    }
  }
  return (
    <>
      <Button variant="secondary" onClick={() => void onClick()} disabled={pending}>
        {pending ? 'Logging out…' : 'Log out'}
      </Button>
      {error && <Message kind="error">{error}</Message>}
    </>
  )
}

export function AppLayout() {
  const { data: account } = useAccount()
  const main = useFocusOnNavigation()
  if (!account) return null
  const links =
    needsTopics(account) || needsConsent(account)
      ? []
      : NAVIGATION.filter((link) => link.roles.includes(account.role))
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="header">
        <div className="header__inner">
          <Link to="/" className="header__home">
            <Wordmark />
          </Link>
          {links.length > 0 && (
            <nav aria-label="Main">
              {links.map((link) => (
                <NavLink key={link.to} to={link.to} end={link.to === '/'}>
                  {link.label}
                </NavLink>
              ))}
            </nav>
          )}
          <div className="header__account">
            <span className="header__email">{account.email}</span>
            <LogOut />
          </div>
        </div>
      </header>
      <main id="main" ref={main} tabIndex={-1} className="main">
        <Outlet />
      </main>
    </>
  )
}

export function GuestLayout() {
  const main = useFocusOnNavigation()
  return (
    <div className="guest">
      <header>
        <Link to="/login" className="header__home">
          <Wordmark />
        </Link>
      </header>
      <main ref={main} tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  )
}
