import type { Skill } from '../types'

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
  if (!p) {
    return (
      <p className="muted">
        Proveniência ainda não está neste inventário — rode <code>bash refresh.sh --force</code>.
      </p>
    )
  }

  const canon = p.proposed_canonical

  return (
    <div className="provenance-panel">
      <p>
        <strong>vs canônica:</strong> {STATUS_LABEL[p.vs_canonical] || p.vs_canonical}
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
        <p className="muted">Não há pasta <code>agent-tools/skills/{skill.name}</code>.</p>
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
