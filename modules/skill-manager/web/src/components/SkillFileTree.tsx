import { useEffect, useMemo, useState } from 'react'
import { loadMeta, loadSkillFile, loadSkillTree, type SkillTreeFile } from '../api'
import type { Skill } from '../types'

function skillDirCandidates(skill: Skill, repoSkillsRoot?: string): string[] {
  const dirs = skill.occurrences.map((o) => o.path.replace(/\/SKILL\.md$/i, ''))
  const repoGuess = repoSkillsRoot ? `${repoSkillsRoot.replace(/\/$/, '')}/${skill.name}` : ''
  const uniq: string[] = []
  for (const d of [repoGuess, ...dirs]) {
    if (d && !uniq.includes(d)) uniq.push(d)
  }
  // Prefer agent-tools source, then non-import Hermes paths, then the rest.
  return uniq.sort((a, b) => {
    const score = (p: string) => {
      if (repoSkillsRoot && p.startsWith(repoSkillsRoot)) return 0
      if (p.includes('/projects/agent-tools/skills/')) return 0
      if (p.includes('/hermes/skills/') && p.includes('-imports/')) return 3
      if (p.includes('/.claude/skills/')) return 1
      return 2
    }
    return score(a) - score(b) || a.localeCompare(b)
  })
}

type Props = { skill: Skill }

export function SkillFileTree({ skill }: Props) {
  const [repoRoot, setRepoRoot] = useState('')
  const candidates = useMemo(() => skillDirCandidates(skill, repoRoot || undefined), [skill, repoRoot])
  const [root, setRoot] = useState('')
  const [files, setFiles] = useState<SkillTreeFile[]>([])
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [content, setContent] = useState('')
  const [loadingTree, setLoadingTree] = useState(false)
  const [loadingFile, setLoadingFile] = useState(false)

  useEffect(() => {
    void loadMeta().then((m) => setRepoRoot(m.agent_tools_skills || ''))
  }, [])

  useEffect(() => {
    setRoot(candidates[0] || '')
  }, [candidates])

  useEffect(() => {
    if (!root) return
    let cancelled = false
    setLoadingTree(true)
    setError('')
    setSelected(null)
    setContent('')
    void loadSkillTree(root).then((res) => {
      if (cancelled) return
      setLoadingTree(false)
      if (!res.ok) {
        setFiles([])
        setError(res.error || 'Não foi possível listar a pasta')
        return
      }
      setFiles(res.files || [])
      const prefer =
        (res.files || []).find((f) => f.path === 'CORE.md') ||
        (res.files || []).find((f) => f.path === 'SKILL.md')
      if (prefer?.textish) {
        setSelected(prefer.path)
      }
    })
    return () => {
      cancelled = true
    }
  }, [root])

  useEffect(() => {
    if (!root || !selected) return
    let cancelled = false
    setLoadingFile(true)
    void loadSkillFile(root, selected).then((res) => {
      if (cancelled) return
      setLoadingFile(false)
      if (!res.ok) {
        setContent(res.error || 'Falha ao ler arquivo')
        return
      }
      setContent(res.content || '')
    })
    return () => {
      cancelled = true
    }
  }, [root, selected])

  if (!candidates.length) {
    return <p className="muted">Nenhuma pasta de skill resolvida a partir das origens.</p>
  }

  return (
    <div className="file-tree-panel">
      <label className="field">
        Pasta no disco
        <select value={root} onChange={(e) => setRoot(e.target.value)}>
          {candidates.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
      </label>
      <p className="muted" style={{ fontSize: 13 }}>
        Arquivos desta skill (ex. <code>CORE.md</code>, <code>references/</code>) — não as cópias
        por harness do SKILL.md.
      </p>
      {loadingTree && <p className="muted">Listando…</p>}
      {error && <p className="error-banner">{error}</p>}
      <div className="file-tree-layout">
        <ul className="file-tree" aria-label="Arquivos da skill">
          {files.map((f) => (
            <li key={f.path}>
              <button
                type="button"
                className={selected === f.path ? 'active' : undefined}
                disabled={!f.textish}
                onClick={() => setSelected(f.path)}
                title={f.textish ? f.path : 'binário / não texto'}
              >
                {f.path}
                <span className="muted"> {Math.max(1, Math.round(f.size / 1024))}k</span>
              </button>
            </li>
          ))}
          {!loadingTree && files.length === 0 && !error && (
            <li className="muted">Pasta vazia ou inacessível.</li>
          )}
        </ul>
        <div className="file-tree-preview">
          {selected ? (
            <>
              <div className="file-tree-preview-head">
                <strong>{selected}</strong>
                {loadingFile && <span className="muted"> carregando…</span>}
              </div>
              <pre className="excerpt file-preview">{content}</pre>
            </>
          ) : (
            <p className="muted">Selecione um arquivo na árvore.</p>
          )}
        </div>
      </div>
    </div>
  )
}
