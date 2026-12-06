import { NavLink, Route, Routes } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { loadAppData } from './api'
import type { AppData } from './types'
import { Review } from './pages/Review'
import { Placeholder } from './pages/Placeholder'

export default function App() {
  const [data, setData] = useState<AppData | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    loadAppData()
      .then(setData)
      .catch((e: Error) => setError(e.message || String(e)))
  }, [])

  return (
    <div className="app-shell">
      <nav className="topnav" aria-label="Skill manager">
        <span className="brand">Skill Manager</span>
        <NavLink to="/" end className={({ isActive }) => (isActive ? 'active' : undefined)}>
          Review
        </NavLink>
        <NavLink to="/learning" className={({ isActive }) => (isActive ? 'active' : undefined)}>
          Learning
        </NavLink>
        <NavLink to="/evals" className={({ isActive }) => (isActive ? 'active' : undefined)}>
          Evals
        </NavLink>
      </nav>
      {error && (
        <div className="page">
          <div className="error-banner">{error}</div>
        </div>
      )}
      {!error && !data && (
        <div className="page">
          <p className="muted">Carregando inventário…</p>
        </div>
      )}
      {data && (
        <Routes>
          <Route path="/" element={<Review data={data} />} />
          <Route
            path="/learning"
            element={
              <Placeholder
                title="Learning"
                blurb="Estudar uma skill candidata, comparar com as suas e absorver só o que importa — sem instalar o pack inteiro."
              />
            }
          />
          <Route
            path="/evals"
            element={
              <Placeholder
                title="Evals"
                blurb="Comparar a mesma tarefa com e sem skill (e após absorção) à medida que os modelos base melhoram."
              />
            }
          />
        </Routes>
      )}
    </div>
  )
}
