import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { ApiError } from '../api/client'
import { register } from '../auth/account'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { check, FieldErrors, useForm } from '../components/useForm'

export function RegisterPage() {
  const client = useQueryClient()
  const { errors, formError, pending, formProps } = useForm({
    validate: ({ email = '', password = '' }) => ({
      ...check.email(email),
      ...check.newPassword(password),
    }),
    submit: async ({ email = '', password = '' }) => {
      try {
        await register(client, { email, password })
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) {
          throw new FieldErrors({
            email: 'An account already uses this email. Log in, or use another one.',
          })
        }
        throw error
      }
    },
  })
  return (
    <Page title="Create an account">
      <form {...formProps}>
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
          hint="At least 12 characters"
          autoComplete="new-password"
          error={errors.password}
        />
        <Button type="submit" disabled={pending}>
          {pending ? 'Creating your account…' : 'Create account'}
        </Button>
      </form>
      <p className="links">
        <span>
          Already have an account? <Link to="/login">Log in</Link>
        </span>
      </p>
    </Page>
  )
}
