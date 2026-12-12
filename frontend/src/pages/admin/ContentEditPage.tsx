import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ChangeEvent, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { ApiError, request } from '../../api/client'
import type { components } from '../../api/schema'
import { uploadFile } from '../../api/upload'
import { Button } from '../../components/Button'
import { Field, SelectField, TextAreaField } from '../../components/Field'
import { Message } from '../../components/Message'
import { Page } from '../../components/Page'
import { type Errors, FieldErrors, useForm } from '../../components/useForm'
import {
  formatBytes,
  formatDate,
  formatDuration,
  LANGUAGES,
  LEVEL_LABELS,
  parseDuration,
  STATUS_LABELS,
  TYPE_LABELS,
} from '../../content/format'

type AdminContent = components['schemas']['AdminContent']
type ContentInput = components['schemas']['ContentInput']
type Label = components['schemas']['Label']

// The API checks again; these only spare a long upload that would be refused.
const LIMITS = {
  video: { bytes: 500 * 1024 * 1024, accept: '.mp4,video/mp4', noun: 'an MP4 video' },
  pdf: { bytes: 50 * 1024 * 1024, accept: '.pdf,application/pdf', noun: 'a PDF document' },
}

function useLabels(path: string) {
  return useQuery({
    queryKey: [path],
    queryFn: () => request<Label[]>('GET', path),
    staleTime: Infinity,
    retry: false,
  })
}

function useSaveContent() {
  const client = useQueryClient()
  return (saved: AdminContent) => {
    client.setQueryData(['admin-content', saved.id], saved)
    void client.invalidateQueries({ queryKey: ['admin-contents'] })
  }
}

export function ContentEditPage() {
  const { id } = useParams()
  const content = useQuery({
    queryKey: ['admin-content', id],
    queryFn: () => request<AdminContent>('GET', `/admin/contents/${id}`),
    enabled: id !== undefined,
    retry: false,
  })
  const categories = useLabels('/categories')
  const tags = useLabels('/topics')
  const failed = [content, categories, tags].find((query) => query.isError)
  const loading = (id !== undefined && content.isPending) || categories.isPending || tags.isPending

  return (
    <Page
      title={id === undefined ? 'Add content' : (content.data?.title ?? 'Edit content')}
      intro={id === undefined ? 'Save the details first; the file comes next.' : undefined}
    >
      <Link to="/admin/contents">← All contents</Link>
      {failed?.error && (
        <Message kind="error">
          <p>
            {failed.error instanceof ApiError && failed.error.status === 404
              ? 'This content does not exist. It may have been deleted.'
              : failed.error.message}
          </p>
          <Button variant="secondary" onClick={() => void failed.refetch()}>
            Try again
          </Button>
        </Message>
      )}
      {loading && !failed && (
        <p role="status" className="skeleton">
          Loading…
        </p>
      )}
      {!loading && !failed && categories.data && tags.data && (
        <>
          {content.data && <Publication content={content.data} />}
          {content.data && <FileSection content={content.data} />}
          <DetailsForm
            key={content.data?.id ?? 'new'}
            content={content.data}
            categories={categories.data}
            tags={tags.data}
          />
          {content.data && <DeleteSection content={content.data} />}
        </>
      )}
    </Page>
  )
}

function DetailsForm({
  content,
  categories,
  tags,
}: {
  content: AdminContent | undefined
  categories: Label[]
  tags: Label[]
}) {
  const navigate = useNavigate()
  const save = useSaveContent()
  const [selectedTags, setSelectedTags] = useState(
    () => new Set(content?.tags.map((tag) => tag.id)),
  )
  const [saved, setSaved] = useState(false)
  const { errors, formError, pending, formProps } = useForm({
    validate: (values) => {
      const found: Errors = {}
      if (!values.title?.trim()) found.title = 'Enter a title.'
      if (!values.category_id) found.category_id = 'Choose a category.'
      if (parseDuration(values.duration ?? '') === undefined) {
        found.duration = 'Use minutes and seconds, such as 12:34, or hours too, such as 1:02:34.'
      }
      return found
    },
    submit: async (values) => {
      setSaved(false)
      const body: ContentInput = {
        type: (values.type ?? content?.type) as ContentInput['type'],
        title: values.title ?? '',
        description: values.description ?? '',
        transcript: values.transcript || null,
        level: values.level as ContentInput['level'],
        language: values.language ?? 'en',
        category_id: values.category_id ?? '',
        tag_ids: [...selectedTags],
        duration_s: parseDuration(values.duration ?? '') ?? null,
      }
      try {
        const result = content
          ? await request<AdminContent>('PUT', `/admin/contents/${content.id}`, body)
          : await request<AdminContent>('POST', '/admin/contents', body)
        save(result)
        if (content) setSaved(true)
        else await navigate(`/admin/contents/${result.id}`, { state: { created: true } })
      } catch (error) {
        if (error instanceof ApiError && error.fields.includes('tag_ids')) {
          throw new FieldErrors({ tags: 'Choose topics from the list.' })
        }
        throw error
      }
    },
  })

  function toggle(tagId: string) {
    const next = new Set(selectedTags)
    if (!next.delete(tagId)) next.add(tagId)
    setSelectedTags(next)
  }

  const fixedType = content?.has_file === true
  return (
    <section aria-labelledby="details-title" className="panel">
      <h2 id="details-title">Details</h2>
      <form {...formProps}>
        <fieldset className="field">
          <legend>Type</legend>
          {fixedType && (
            <p className="field__hint">Fixed while a file is attached: the file must match.</p>
          )}
          <div className="chips">
            {(['video', 'pdf'] as const).map((type) => (
              <label key={type} className="chip">
                <input
                  type="radio"
                  name="type"
                  value={type}
                  defaultChecked={(content?.type ?? 'video') === type}
                  disabled={fixedType}
                />
                {TYPE_LABELS[type]}
              </label>
            ))}
          </div>
        </fieldset>
        <Field
          label="Title"
          name="title"
          defaultValue={content?.title}
          maxLength={200}
          required
          error={errors.title}
        />
        <TextAreaField
          label="Description"
          name="description"
          defaultValue={content?.description}
          maxLength={5000}
          rows={4}
          error={errors.description}
        />
        <div className="field-row">
          <SelectField
            label="Level"
            name="level"
            defaultValue={content?.level ?? 'beginner'}
            options={Object.entries(LEVEL_LABELS).map(([value, label]) => ({ value, label }))}
          />
          <SelectField
            label="Language"
            name="language"
            defaultValue={content?.language ?? 'en'}
            options={LANGUAGES}
            error={errors.language}
          />
          <SelectField
            label="Category"
            name="category_id"
            defaultValue={content?.category.id ?? ''}
            options={[
              { value: '', label: 'Choose…' },
              ...categories.map((c) => ({ value: c.id, label: c.label })),
            ]}
            error={errors.category_id}
          />
          <Field
            label="Duration"
            name="duration"
            hint="Videos only, such as 12:34"
            defaultValue={formatDuration(content?.duration_s ?? null)}
            inputMode="numeric"
            error={errors.duration}
          />
        </div>
        <fieldset className="field">
          <legend>Topics</legend>
          <p className="field__hint">They decide who sees this content in suggestions.</p>
          <div className="chips">
            {tags.map((tag) => (
              <label key={tag.id} className="chip">
                <input
                  type="checkbox"
                  checked={selectedTags.has(tag.id)}
                  onChange={() => toggle(tag.id)}
                />
                {tag.label}
              </label>
            ))}
          </div>
          {errors.tags && <p className="field__error">{errors.tags}</p>}
        </fieldset>
        <TextAreaField
          label="Transcript"
          name="transcript"
          hint="Optional. Used for search and for content-based suggestions."
          defaultValue={content?.transcript ?? ''}
          maxLength={200000}
          rows={6}
          error={errors.transcript}
        />
        {formError && <Message kind="error">{formError}</Message>}
        {saved && <Message kind="success">Changes saved.</Message>}
        <div className="actions">
          <Button type="submit" disabled={pending}>
            {pending ? 'Saving…' : content ? 'Save changes' : 'Save draft'}
          </Button>
        </div>
      </form>
    </section>
  )
}

function FileSection({ content }: { content: AdminContent }) {
  const save = useSaveContent()
  const location = useLocation()
  const created = (location.state as { created?: boolean } | null)?.created === true
  const [progress, setProgress] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const limit = LIMITS[content.type]

  async function onChoose(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget
    const file = input.files?.[0]
    input.value = ''
    if (!file) return
    setError('')
    setDone(false)
    if (file.size > limit.bytes) {
      setError(`This file is larger than the ${formatBytes(limit.bytes)} limit.`)
      return
    }
    abort.current = new AbortController()
    setProgress(0)
    try {
      const result = await uploadFile<AdminContent>(
        `/admin/contents/${content.id}/file`,
        file,
        setProgress,
        abort.current.signal,
      )
      save(result)
      setDone(true)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The upload failed. Try again.')
    } finally {
      setProgress(null)
      abort.current = null
    }
  }

  const percent = progress === null ? 0 : Math.round(progress * 100)
  return (
    <section aria-labelledby="file-title" className="panel">
      <h2 id="file-title">File</h2>
      {created && !content.has_file && progress === null && (
        <Message kind="success">Draft saved. Now add its file.</Message>
      )}
      <p>
        {content.has_file && content.file_size_bytes !== null
          ? `${TYPE_LABELS[content.type]} file attached, ${formatBytes(content.file_size_bytes)}.`
          : `No file yet. Upload ${limit.noun}, up to ${formatBytes(limit.bytes)}.`}
      </p>
      {progress !== null ? (
        <div className="upload">
          <label htmlFor="upload-progress">Uploading… {percent}%</label>
          <progress id="upload-progress" max={100} value={percent} />
          <Button variant="secondary" onClick={() => abort.current?.abort()}>
            Cancel upload
          </Button>
        </div>
      ) : (
        <div className="upload">
          <label className="button button--secondary upload__choose">
            {content.has_file ? 'Replace the file' : 'Choose a file'}
            <input
              type="file"
              accept={limit.accept}
              className="visually-hidden"
              onChange={(event) => void onChoose(event)}
            />
          </label>
        </div>
      )}
      {error && <Message kind="error">{error}</Message>}
      {done && <Message kind="success">File uploaded.</Message>}
    </section>
  )
}

function Publication({ content }: { content: AdminContent }) {
  const save = useSaveContent()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function act(action: 'publish' | 'hide') {
    setPending(true)
    setError('')
    try {
      save(await request<AdminContent>('POST', `/admin/contents/${content.id}/${action}`))
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong. Try again.')
    } finally {
      setPending(false)
    }
  }

  const description = {
    draft: 'Learners do not see it yet.',
    published: `Learners see it in the catalog since ${content.published_at ? formatDate(content.published_at) : ''}.`,
    hidden: 'Learners no longer see it. Publishing it again keeps its first publication date.',
  }[content.status]

  return (
    <section aria-labelledby="publication-title" className="panel">
      <h2 id="publication-title">
        Status:{' '}
        <span className={`badge badge--${content.status}`}>{STATUS_LABELS[content.status]}</span>
      </h2>
      <p>{description}</p>
      <div className="actions">
        {content.status !== 'published' && (
          <Button onClick={() => void act('publish')} disabled={pending || !content.has_file}>
            {content.status === 'hidden' ? 'Publish again' : 'Publish'}
          </Button>
        )}
        {content.status === 'published' && (
          <Button variant="secondary" onClick={() => void act('hide')} disabled={pending}>
            Hide from learners
          </Button>
        )}
      </div>
      {!content.has_file && content.status !== 'published' && (
        <p className="field__hint">Add the file before publishing.</p>
      )}
      {error && <Message kind="error">{error}</Message>}
    </section>
  )
}

function DeleteSection({ content }: { content: AdminContent }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const [confirming, setConfirming] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function remove() {
    setPending(true)
    setError('')
    try {
      await request('DELETE', `/admin/contents/${content.id}`)
      client.removeQueries({ queryKey: ['admin-content', content.id] })
      await client.invalidateQueries({ queryKey: ['admin-contents'] })
      await navigate('/admin/contents')
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Something went wrong. Try again.')
      setPending(false)
    }
  }

  return (
    <section aria-labelledby="delete-title" className="panel panel--danger">
      <h2 id="delete-title">Delete</h2>
      {confirming ? (
        <>
          <p>
            Delete “{content.title}” and its file for good? This cannot be undone. To only take it
            away from learners, hide it instead.
          </p>
          <div className="actions">
            <Button className="button--danger" onClick={() => void remove()} disabled={pending}>
              {pending ? 'Deleting…' : 'Delete for good'}
            </Button>
            <Button variant="quiet" onClick={() => setConfirming(false)} disabled={pending}>
              Keep it
            </Button>
          </div>
        </>
      ) : (
        <Button variant="secondary" onClick={() => setConfirming(true)}>
          Delete this content
        </Button>
      )}
      {error && <Message kind="error">{error}</Message>}
    </section>
  )
}
