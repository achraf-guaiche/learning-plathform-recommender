import {
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
  useId,
  useState,
} from 'react'

type Common = { label: string; name: string; hint?: string; error?: string }

type ControlProps = { id: string; 'aria-invalid'?: true; 'aria-describedby'?: string }

/** Label, hint and error around any control, linked for screen readers. */
function FieldShell({
  label,
  hint,
  error,
  children,
}: Omit<Common, 'name'> & { children: (props: ControlProps) => ReactNode }) {
  const id = useId()
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ')
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p id={`${id}-hint`} className="field__hint">
          {hint}
        </p>
      )}
      <div className="field__control">
        {children({
          id,
          'aria-invalid': error ? true : undefined,
          'aria-describedby': described || undefined,
        })}
      </div>
      {error && (
        <p id={`${id}-error`} className="field__error">
          {error}
        </p>
      )}
    </div>
  )
}

export function Field({
  label,
  hint,
  error,
  type = 'text',
  ...rest
}: Common & InputHTMLAttributes<HTMLInputElement>) {
  const [visible, setVisible] = useState(false)
  const isPassword = type === 'password'
  return (
    <FieldShell label={label} hint={hint} error={error}>
      {(control) => (
        <>
          <input {...control} type={isPassword && visible ? 'text' : type} {...rest} />
          {isPassword && (
            <button
              type="button"
              className="field__toggle"
              aria-label={`${visible ? 'Hide' : 'Show'} password`}
              onClick={() => setVisible(!visible)}
            >
              {visible ? 'Hide' : 'Show'}
            </button>
          )}
        </>
      )}
    </FieldShell>
  )
}

export function TextAreaField({
  label,
  hint,
  error,
  ...rest
}: Common & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <FieldShell label={label} hint={hint} error={error}>
      {(control) => <textarea {...control} {...rest} />}
    </FieldShell>
  )
}

export function SelectField({
  label,
  hint,
  error,
  options,
  ...rest
}: Common &
  SelectHTMLAttributes<HTMLSelectElement> & { options: { value: string; label: string }[] }) {
  return (
    <FieldShell label={label} hint={hint} error={error}>
      {(control) => (
        <select {...control} {...rest}>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </FieldShell>
  )
}
