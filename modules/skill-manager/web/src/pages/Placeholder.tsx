type Props = { title: string; blurb: string }

export function Placeholder({ title, blurb }: Props) {
  return (
    <main className="page">
      <div className="eyebrow">Em breve</div>
      <h1>{title}</h1>
      <div className="placeholder">
        <p className="lead">{blurb}</p>
        <p className="muted">
          Esta rota existe no shell do Skill Manager. A lógica completa entra em issues
          seguintes (learning-skill / evals vs modelo puro).
        </p>
      </div>
    </main>
  )
}
