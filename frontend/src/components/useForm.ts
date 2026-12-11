import { useState, type FormEvent } from 'react'
import { ApiError } from '../api/client'

export type Errors = Record<string, string>

/** Thrown by `submit` to show an error next to a field. */
export class FieldErrors extends Error {
  constructor(readonly errors: Errors) {
    super('Invalid fields')
  }
}

const REFUSED: Errors = {
  email: 'Enter a valid email address, such as name@example.com.',
  password: 'Use 12 to 128 characters.',
}

export const check = {
  email: (value: string): Errors =>
    /^\S+@\S+\.\S+$/.test(value) ? {} : { email: REFUSED.email as string },
  newPassword: (value: string): Errors =>
    value.length >= 12 && value.length <= 128 ? {} : { password: REFUSED.password as string },
}

type Values = Record<string, string>

type Options = {
  validate: (values: Values) => Errors
  submit: (values: Values) => Promise<void>
}

/** Inputs stay uncontrolled, so what was typed is kept after an error. */
export function useForm({ validate, submit }: Options) {
  const [errors, setErrors] = useState<Errors>({})
  const [formError, setFormError] = useState('')
  const [pending, setPending] = useState(false)

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const form = event.currentTarget

    const show = (found: Errors) => {
      setErrors(found)
      const first = Object.keys(found)[0]
      if (first) form.querySelector<HTMLInputElement>(`[name="${first}"]`)?.focus()
    }

    const values: Values = {}
    new FormData(form).forEach((value, name) => {
      // Passwords keep their spaces; emails do not.
      if (typeof value === 'string') values[name] = name === 'email' ? value.trim() : value
    })

    setFormError('')
    const invalid = validate(values)
    show(invalid)
    if (Object.keys(invalid).length > 0) return

    setPending(true)
    try {
      await submit(values)
    } catch (error) {
      if (error instanceof FieldErrors) show(error.errors)
      else if (error instanceof ApiError && error.status === 422) {
        const known = error.fields.filter((name) => form.querySelector(`[name="${name}"]`))
        show(Object.fromEntries(known.map((name) => [name, REFUSED[name] ?? 'Check this value.'])))
        if (known.length === 0) setFormError(error.message)
      } else {
        setFormError(error instanceof ApiError ? error.message : 'Something went wrong. Try again.')
      }
    } finally {
      setPending(false)
    }
  }

  return { errors, formError, pending, formProps: { onSubmit, noValidate: true } }
}
