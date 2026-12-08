type Props = { title: string; blurb: string }

export function Placeholder({ title, blurb }: Props) {
  return (
    <main className="page">
      <h1>{title}</h1>
      <p className="lead">{blurb}</p>
      <div className="placeholder">
        <strong>Em breve</strong>
        <p className="muted">Esta área ainda não está disponível.</p>
      </div>
    </main>
  )
}
