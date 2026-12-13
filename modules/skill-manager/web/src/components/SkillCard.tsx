import { Link } from 'react-router-dom'
import { DecisionButtons } from './DecisionButtons'
import { LifecycleBadge } from './LifecycleBadge'
import { ProvenanceBadge } from './ProvenanceBadge'
import { INVOCATION_LABELS, SCOPE_LABELS } from '../decisions'
import type { AppData, DecisionMeta, Group, Scope, Skill, ValueState } from '../types'

type Props = {
  skill: Skill
  group: Group
  data: AppData
  decision?: ValueState
  meta: DecisionMeta
  open: boolean
  onToggle: () => void
  onValue: (state: ValueState | null) => void
  onMeta: (patch: Partial<DecisionMeta>) => void
  proposedScope: (s: Skill) => Scope
  scopeOf: (s: Skill) => Scope | ''
  showGroupHeading?: boolean
  onGroupMeta?: (patch: Partial<DecisionMeta>) => void
}

export function SkillCard({
  skill: s,
  group: g,
  data,
  decision,
  meta,
  open,
  onToggle,
  onValue,
  onMeta,
  proposedScope,
  scopeOf,
  showGroupHeading,
  onGroupMeta,
}: Props) {
  const desc = s.description || 'Sem descrição legível; veja os trechos e avisos.'
  return (
    <div>
      {showGroupHeading && (
        <div className="group-heading">
          <h2>{g.title}</h2>
          <p>{g.reason}</p>
          <p className="proposal">
            Sugestão: {SCOPE_LABELS[g.scope_proposal]} — não confirmada por você.
          </p>
          {onGroupMeta && (
            <div className="scope-selects" style={{ marginTop: 12 }}>
              <label className="field">
                Seu destino para este grupo
                <select
                  value={meta.groupScopes[g.id] || ''}
                  onChange={(e) => {
                    const groupScopes = { ...meta.groupScopes }
                    const v = e.target.value as Scope | ''
                    if (v) groupScopes[g.id] = v
                    else delete groupScopes[g.id]
                    onGroupMeta({ groupScopes })
                  }}
                >
                  <option value="">Ainda não decidi</option>
                  {(Object.keys(SCOPE_LABELS) as Scope[]).map((k) => (
                    <option key={k} value={k}>
                      {SCOPE_LABELS[k]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                Feedback sobre o grupo
                <input
                  value={meta.groupNotes[g.id] || ''}
                  maxLength={2000}
                  placeholder="O que separar, preservar ou discutir?"
                  onChange={(e) =>
                    onGroupMeta({ groupNotes: { ...meta.groupNotes, [g.id]: e.target.value } })
                  }
                />
              </label>
            </div>
          )}
        </div>
      )}
      <article className={`skill${open ? '' : ' is-collapsed'}`} data-state={decision || 'pending'}>
        <div className="skill-summary">
          <button
            type="button"
            className="skill-toggle"
            aria-expanded={open}
            aria-controls={`skill-body-${s.id}`}
            onClick={onToggle}
          >
            <span className="chevron" aria-hidden>
              {open ? '▼' : '▶'}
            </span>
            <span className="skill-summary-main">
              <span className="group-title">{g.title}</span>
              <span className="skill-name-row">
                <span className="skill-name">{s.name}</span>
                <ProvenanceBadge skill={s} />
                <LifecycleBadge data={data} skill={s} />
              </span>
              {!open && <span className="skill-one-liner muted">{desc}</span>}
            </span>
          </button>
          <DecisionButtons
            name={s.name}
            skillId={s.id}
            state={decision}
            onChange={onValue}
            compact
          />
        </div>
        {open && (
          <div className="skill-body" id={`skill-body-${s.id}`}>
            <div className="badges">
              {s.surfaces.map((x) => (
                <span key={x} className="badge">
                  {x}
                </span>
              ))}
              {s.origins.map((x) => (
                <span key={x} className="badge">
                  {x}
                </span>
              ))}
              {(s.invocation_means || []).map((m) => (
                <span key={m} className="badge variant">
                  {INVOCATION_LABELS[m] || m}
                </span>
              ))}
              {s.variants > 1 && (
                <span className="badge variant">{s.variants} variantes de conteúdo</span>
              )}
              {s.adapted_fork && <span className="badge variant">fork adaptado</span>}
            </div>
            <p>{desc}</p>
            <p>
              <Link to={`/skills/${encodeURIComponent(s.id)}`}>Abrir página de revisão completa →</Link>
            </p>
            <div className="scope-choice">
              <p className="proposal">
                Sugestão de destino: {SCOPE_LABELS[proposedScope(s)]}
                {data.scope_overrides?.[s.name]?.reason
                  ? ` · ${data.scope_overrides[s.name].reason}`
                  : ' · proposta do grupo'}
              </p>
              <div className="scope-selects">
                <label className="field">
                  Funcionalidade
                  <select
                    value={g.id}
                    onChange={(e) => onMeta({ groups: { ...meta.groups, [s.id]: e.target.value } })}
                  >
                    {data.functional_groups.groups.map((gg) => (
                      <option key={gg.id} value={gg.id}>
                        {gg.title}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  Seu destino para esta skill
                  <select
                    value={meta.scopes[s.id] || ''}
                    onChange={(e) => {
                      const scopes = { ...meta.scopes }
                      const v = e.target.value as Scope | ''
                      if (v) scopes[s.id] = v
                      else delete scopes[s.id]
                      onMeta({ scopes })
                    }}
                  >
                    <option value="">Usar escolha do grupo / ainda não decidi</option>
                    {(Object.keys(SCOPE_LABELS) as Scope[]).map((k) => (
                      <option key={k} value={k}>
                        {SCOPE_LABELS[k]}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <p style={{ color: 'var(--green)', fontSize: 13 }}>
                {scopeOf(s)
                  ? `Você indicou: ${SCOPE_LABELS[scopeOf(s) as Scope]}`
                  : 'Você ainda não indicou um destino para esta skill.'}
              </p>
              <label className="field">
                Feedback desta skill
                <input
                  value={meta.notes[s.id] || ''}
                  maxLength={2000}
                  placeholder="Ex.: só em projetos com convenções"
                  onChange={(e) => onMeta({ notes: { ...meta.notes, [s.id]: e.target.value } })}
                />
              </label>
            </div>
            <details>
              <summary style={{ cursor: 'pointer', color: 'var(--muted)', padding: '12px 0' }}>
                {s.occurrences.length} origens · ler instruções
              </summary>
              {s.occurrences.map((o) => (
                <div key={`${o.path}-${o.surface}`} className="origin-block">
                  <p style={{ fontSize: 13, margin: '0 0 4px' }}>
                    {o.surface} · {o.origin} · {o.status}
                  </p>
                  <div className="path-line">{o.path}</div>
                  {o.excerpt && (
                    <pre className="excerpt">
                      {o.excerpt}
                      {o.excerpt_truncated ? '\n[trecho limitado]' : ''}
                    </pre>
                  )}
                </div>
              ))}
            </details>
          </div>
        )}
      </article>
    </div>
  )
}
