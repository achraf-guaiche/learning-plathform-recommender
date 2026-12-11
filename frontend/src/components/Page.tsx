import { type ReactNode, useEffect } from 'react'

type Props = { title: string; intro?: string; children: ReactNode }

export function Page({ title, intro, children }: Props) {
  useEffect(() => {
    document.title = `${title} · Learning platform`
  }, [title])
  return (
    <>
      <div className="page-head">
        <h1>{title}</h1>
        {intro && <p>{intro}</p>}
      </div>
      {children}
    </>
  )
}
