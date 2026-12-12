import { useQueryClient } from '@tanstack/react-query'
import { Link, useLocation } from 'react-router'
import { logIn } from '../auth/account'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { check, useForm } from '../components/useForm'

export function LoginPage() {
  const client = useQueryClient()
  const location = useLocation()
  const state = location.state as { passwordChanged?: boolean } | null
  // Once logged in, GuestOnly sends the visitor to their page.
  const { errors, formError, pending, formProps } = useForm({
    validate: ({ email = '', password = '' }) => ({
      ...check.email(email),
      ...(password ? {} : { password: 'Enter your password.' }),
    }),
    submit: ({ email = '', password = '' }) => logIn(client, { email, password }),
  })
  return (
    <Page title="Log in">
      <form {...formProps}>
        {state?.passwordChanged && !formError && (
          <Message kind="success">Your password has been changed. Log in with the new one.</Message>
        )}
        {new URLSearchParams(location.search).has('account-deleted') && !formError && (
          <Message kind="success">Your account and everything saved with it are deleted.</Message>
        )}
        {formError && <Message kind="error">{formError}</Message>}
        <Field
          label="Email"
          name="email"
          type="email"
          autoComplete="username"
          error={errors.email}
        />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          error={errors.password}
        />
        <Button type="submit" disabled={pending}>
          {pending ? 'Logging in…' : 'Log in'}
        </Button>
      </form>
      <p className="links">
        <Link to="/forgot-password">Forgot your password?</Link>
        <span>
          New here?{' '}
          <Link to="/register" state={location.state}>
            Create an account
          </Link>
        </span>
      </p>
    </Page>
  )
}
