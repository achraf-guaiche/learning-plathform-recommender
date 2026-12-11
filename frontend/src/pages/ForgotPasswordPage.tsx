import { useState } from 'react'
import { Link } from 'react-router'
import { request } from '../api/client'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { Message } from '../components/Message'
import { Page } from '../components/Page'
import { check, useForm } from '../components/useForm'

export function ForgotPasswordPage() {
  const [sentTo, setSentTo] = useState('')
  const { errors, formError, pending, formProps } = useForm({
    validate: ({ email = '' }) => check.email(email),
    submit: async ({ email = '' }) => {
      await request('POST', '/auth/password-reset/request', { email })
      setSentTo(email)
    },
  })
  return (
    <Page title="Reset your password">
      {sentTo ? (
        <Message kind="success">
          If an account uses <b>{sentTo}</b>, a link is on its way. It works for 30 minutes.
        </Message>
      ) : (
        <form {...formProps}>
          {formError && <Message kind="error">{formError}</Message>}
          <Field
            label="Email"
            name="email"
            type="email"
            hint="We will send you a link to choose a new password."
            autoComplete="username"
            error={errors.email}
          />
          <Button type="submit" disabled={pending}>
            {pending ? 'Sending…' : 'Send reset link'}
          </Button>
        </form>
      )}
      <p className="links">
        <Link to="/login">Back to log in</Link>
      </p>
    </Page>
  )
}
