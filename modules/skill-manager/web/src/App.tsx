import { NavLink, Route, Routes } from 'react-router-dom'
import { useCallback, useEffect, useState } from 'react'
import { loadAppData, refreshInventory } from './api'
import type { AppData } from './types'
import { Harnesses } from './pages/Harnesses'
import { Review } from './pages/Review'
import { SkillDetail } from './pages/SkillDetail'
import { Placeholder } from './pages/Placeholder'

export default function App() {
  const [data, setData] = useState<AppData | null>(null)
  const [error, setError] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [refreshNote, setRefreshNote] = useState('')

  const reload = useCallback(() => {
    setError('')
    return loadAppData()
      .then(setData)
      .catch((e: Error) => setError(e.message || String(e)))
  }, [])

  useEffect(() => {
    void reload()
  }, [reload])

  // Pick up WatchPaths / interval refreshes without a full page reload.
  useEffect(() => {
    const id = window.setInterval(() => {
      if (refreshing) return
      void loadAppData()
        .then((next) => {
          setData((prev) => (prev?.created_at === next.created_at ? prev : next))
        })
        .catch(() => {})
    }, 60_000)
    return () => window.clearInterval(id)
  }, [refreshing])

  const onRefresh = async () => {
    setRefreshing(true)
    setRefreshNote('Atualizando inventário…')
    const result = await refreshInventory()
    if (!result.ok) {
      setRefreshNote(result.error || 'Falha ao atualizar')
      setRefreshing(false)
      return
    }
    await reload()
    setRefreshNote(
      result.created_at
        ? `Inventário atualizado · ${new Date(result.created_at).toLocaleString('pt-BR')}`
        : 'Inventário atualizado',
    )
    setRefreshing(false)
  }

  return (
    <div className="app-shell">
      <nav className="topnav" aria-label="Skill manager">
        <span className="brand">Skill Manager</span>
        <NavLink to="/" end className={({ isActive }) => (isActive ? 'active' : undefined)}>
          Review
        </NavLink>
        <NavLink to="/harnesses" className={({ isActive }) => (isActive ? 'active' : undefined)}>
          Harnesses
        </NavLink>
        <NavLink to="/learning" className={({ isActive }) => (isActive ? 'active' : undefined)}>
          Learning
        </NavLink>
        <NavLink to="/evals" className={({ isActive }) => (isActive ? 'active' : undefined)}>
          Evals
        </NavLink>
        <span className="nav-spacer" />
        <button type="button" className="nav-refresh" disabled={refreshing} onClick={() => void onRefresh()}>
          {refreshing ? 'Atualizando…' : 'Atualizar inventário'}
        </button>
        {data?.created_at && (
          <span className="nav-stamp muted">
            coleta {new Date(data.created_at).toLocaleString('pt-BR')}
          </span>
        )}
      </nav>
      {refreshNote && <div className="refresh-banner">{refreshNote}</div>}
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
          <Route path="/harnesses" element={<Harnesses data={data} />} />
          <Route path="/skills/:skillId" element={<SkillDetail data={data} />} />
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
