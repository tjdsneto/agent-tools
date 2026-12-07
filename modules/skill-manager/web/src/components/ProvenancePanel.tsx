import { useEffect, useMemo, useState } from 'react'
import { loadSkillDiff } from '../api'
import type { Skill } from '../types'
import { ProvenanceBadge } from './ProvenanceBadge'

const STATUS_LABEL: Record<string, string> = {
  current: 'igual à canônica (árvore)',
  partial: 'SKILL.md igual; árvore incompleta/diferente',
  stale: 'SKILL.md diferente da canônica',
  mixed: 'mistura: algumas atuais, outras atrasadas',
  no_canonical: 'sem canônica em agent-tools/skills',
  unknown: 'não comparado',
}

type Props = { skill: Skill }

export function ProvenancePanel({ skill }: Props) {
  const p = skill.provenance
  const canon = p?.proposed_canonical
  const destOptions = useMemo(
    () => (p?.destinations || []).filter((d) => d.vs_canonical !== 'current' || d.file_count !== canon?.file_count),
    [p, canon],
  )
  const defaultDest =
    destOptions.find((d) => d.vs_canonical === 'stale')?.path ||
    destOptions[0]?.path ||
    p?.destinations?.[0]?.path ||
    ''
  const [dest, setDest] = useState(defaultDest)
  const [fileRel, setFileRel] = useState('SKILL.md')
  const [diffText, setDiffText] = useState('')
  const [diffError, setDiffError] = useState('')
  const [identical, setIdentical] = useState(false)
  const [loadingDiff, setLoadingDiff] = useState(false)

  useEffect(() => {
    setDest(defaultDest)
  }, [defaultDest, skill.id])

  useEffect(() => {
    if (!canon?.path || !dest) {
      setDiffText('')
      return
    }
    let cancelled = false
    setLoadingDiff(true)
    setDiffError('')
    void loadSkillDiff(canon.path, dest, fileRel).then((res) => {
      if (cancelled) return
      setLoadingDiff(false)
      if (!res.ok) {
        setDiffText('')
        setDiffError(res.error || 'Falha no diff')
        return
      }
      setIdentical(Boolean(res.identical))
      setDiffText(res.diff || '')
    })
    return () => {
      cancelled = true
    }
  }, [canon?.path, dest, fileRel])

  if (!p) {
    return (
      <p className="muted">
        Proveniência ainda não está neste inventário — rode <code>bash refresh.sh --force</code>.
      </p>
    )
  }

  return (
    <div className="provenance-panel">
      <p className="provenance-status-line">
        <strong>vs canônica:</strong> <ProvenanceBadge skill={skill} />{' '}
        <span className="muted">{STATUS_LABEL[p.vs_canonical] || p.vs_canonical}</span>
      </p>
      {canon ? (
        <div className="provenance-canon">
          <p className="muted" style={{ marginBottom: 6 }}>
            Origem proposta ({canon.kind}) — hipótese, não autorização de overwrite:
          </p>
          <div className="path-line">{canon.path}</div>
          <p className="muted" style={{ fontSize: 12 }}>
            SKILL {canon.skill_sha256?.slice(0, 12)}… · árvore {canon.tree_digest16} ·{' '}
            {canon.file_count ?? '?'} arquivos
          </p>
        </div>
      ) : (
        <p className="muted">
          Não há pasta <code>agent-tools/skills/{skill.name}</code>.
        </p>
      )}

      {canon && p.destinations.length > 0 && (
        <div className="provenance-diff">
          <h3 className="provenance-sub">Diff vs canônica</h3>
          <div className="scope-selects">
            <label className="field">
              Destino
              <select value={dest} onChange={(e) => setDest(e.target.value)}>
                {p.destinations.map((d) => (
                  <option key={d.path} value={d.path}>
                    [{d.vs_canonical}] {d.path}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              Arquivo
              <select value={fileRel} onChange={(e) => setFileRel(e.target.value)}>
                <option value="SKILL.md">SKILL.md</option>
                <option value="CORE.md">CORE.md</option>
              </select>
            </label>
          </div>
          {loadingDiff && <p className="muted">Calculando diff…</p>}
          {diffError && <p className="error-banner">{diffError}</p>}
          {!loadingDiff && !diffError && identical && (
            <p className="muted">Arquivo idêntico à canônica neste destino.</p>
          )}
          {!loadingDiff && !diffError && diffText && !identical && (
            <pre className="excerpt diff-view">{diffText}</pre>
          )}
        </div>
      )}

      <h3 className="provenance-sub">Variantes de SKILL.md</h3>
      <ul className="provenance-variants">
        {p.content_variants.map((v) => (
          <li key={v.skill_sha256}>
            <code>{v.skill_sha256.slice(0, 12)}…</code>
            <span className="muted"> · {v.installations.length} instalação(ões)</span>
            <ul>
              {v.installations.map((lab) => (
                <li key={lab}>{lab}</li>
              ))}
            </ul>
          </li>
        ))}
      </ul>

      <h3 className="provenance-sub">Destinos</h3>
      <ul className="provenance-destinations">
        {p.destinations.map((d) => (
          <li key={d.path} data-status={d.vs_canonical}>
            <div className="path-line">{d.path}</div>
            <p className="muted" style={{ fontSize: 12, margin: '4px 0' }}>
              {STATUS_LABEL[d.vs_canonical] || d.vs_canonical}
              {d.skill_sha256 ? ` · SKILL ${d.skill_sha256.slice(0, 12)}…` : ''}
              {d.tree_digest16 ? ` · árvore ${d.tree_digest16}` : ''}
              {d.file_count != null ? ` · ${d.file_count} arq.` : ''}
            </p>
            <div className="badges">
              {d.surfaces.map((x) => (
                <span key={x} className="badge">
                  {x}
                </span>
              ))}
            </div>
          </li>
        ))}
      </ul>
      {p.note && (
        <p className="muted" style={{ fontSize: 12 }}>
          {p.note}
        </p>
      )}
    </div>
  )
}
