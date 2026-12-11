import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { ApiError, request } from '../api/client'
import { setAccount } from '../auth/account'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { check, useForm } from '../components/useForm'

function InvalidLink() {
  return (
    <>
      <Message kind="error">This link is invalid or has expired.</Message>
      <p className="links">
        <Link to="/forgot-password">Ask for a new link</Link>
      </p>
    </>
  )
}

export function ResetPasswordPage() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token'))
  const [invalid, setInvalid] = useState(!token)

  useEffect(() => {
    // Take the token out of the address bar and the browser history.
    window.history.replaceState(window.history.state, '', window.location.pathname)
  }, [])

  const { errors, formError, pending, formProps } = useForm({
    validate: ({ password = '' }) => check.newPassword(password),
    submit: async ({ password = '' }) => {
      try {
        await request('POST', '/auth/password-reset/confirm', { token, password })
      } catch (error) {
        if (error instanceof ApiError && error.status === 400) return setInvalid(true)
        throw error
      }
      setAccount(client, null) // the reset ended every session
      await navigate('/login', { replace: true, state: { passwordChanged: true } })
    },
  })

  return (
    <Page title="Choose a new password">
      {invalid ? (
        <InvalidLink />
      ) : (
        <form {...formProps}>
          {formError && <Message kind="error">{formError}</Message>}
          <Field
            label="New password"
            name="password"
            type="password"
            hint="At least 12 characters"
            autoComplete="new-password"
            error={errors.password}
          />
          <Button type="submit" disabled={pending}>
            {pending ? 'Saving…' : 'Change password'}
          </Button>
        </form>
      )}
    </Page>
  )
}
