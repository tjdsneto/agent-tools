import { Link, useParams } from 'react-router-dom'
import { useMemo, useState } from 'react'
import { AgentCallout } from '../components/AgentCallout'
import { DecisionButtons } from '../components/DecisionButtons'
import {
  INVOCATION_LABELS,
  SCOPE_LABELS,
  VALUE_LABELS,
  loadDecisions,
  loadMeta,
  saveDecisions,
} from '../decisions'
import type { AppData, DecisionMeta, Group, Scope, Skill, ValueState } from '../types'

type Props = { data: AppData }

export function SkillDetail({ data }: Props) {
  const { skillId = '' } = useParams()
  const groups = data.functional_groups.groups
  const byGroupId = useMemo(() => new Map(groups.map((g) => [g.id, g])), [groups])
  const [decisions, setDecisions] = useState(loadDecisions)
  const [meta, setMeta] = useState(loadMeta)
  const [savedNote, setSavedNote] = useState('')

  const skill = data.skills.find((s) => s.id === skillId)

  const groupOf = (s: Skill): Group => {
    const override = meta.groups[s.id]
    const id = override || data.functional_groups.by_name[s.name]
    return byGroupId.get(id) || groups[0]
  }

  const persist = (
    nextDecisions: typeof decisions,
    nextMeta: DecisionMeta,
    msg = 'Rascunho salvo (só neste browser).',
  ) => {
    saveDecisions(nextDecisions, nextMeta)
    setSavedNote(msg)
  }

  const setValue = (id: string, state: ValueState | null) => {
    const next = { ...decisions }
    if (!state) delete next[id]
    else next[id] = { state }
    setDecisions(next)
    persist(next, meta)
  }

  const updateMeta = (patch: Partial<DecisionMeta>) => {
    const next = { ...meta, ...patch }
    setMeta(next)
    persist(decisions, next)
  }

  if (!skill) {
    return (
      <main className="page">
        <p className="error-banner">Skill não encontrada neste inventário.</p>
        <Link to="/">← Voltar à lista</Link>
      </main>
    )
  }

  const g = groupOf(skill)
  const d = decisions[skill.id]
  const adjacent = data.skills
    .filter((s) => s.id !== skill.id && groupOf(s).id === g.id)
    .sort((a, b) => a.name.localeCompare(b.name))
  const proposed =
    data.scope_overrides?.[skill.name]?.scope || g.scope_proposal
  const scope =
    meta.scopes[skill.id] || meta.groupScopes[g.id] || ('' as Scope | '')

  return (
    <main className="page skill-detail">
      <p className="crumb">
        <Link to="/">Review</Link>
        <span aria-hidden> / </span>
        <span>{skill.name}</span>
      </p>
      <AgentCallout />
      <div className="eyebrow">Detalhe · rascunho local, sem alterar o disco</div>
      <h1>{skill.name}</h1>
      <p className="lead">{skill.description || 'Sem descrição legível neste inventário.'}</p>

      <div className="badges" style={{ marginBottom: 16 }}>
        {skill.surfaces.map((x) => (
          <span key={x} className="badge">
            {x}
          </span>
        ))}
        {skill.origins.map((x) => (
          <span key={x} className="badge">
            {x}
          </span>
        ))}
        {(skill.invocation_means || []).map((m) => (
          <span key={m} className="badge variant">
            {INVOCATION_LABELS[m] || m}
          </span>
        ))}
        {skill.variants > 1 && (
          <span className="badge variant">{skill.variants} variantes</span>
        )}
        {skill.adapted_fork && <span className="badge variant">fork adaptado</span>}
        {d && <span className="badge">{VALUE_LABELS[d.state]}</span>}
      </div>

      <section className="detail-panel">
        <h2>Intenção</h2>
        <DecisionButtons
          name={skill.name}
          skillId={skill.id}
          state={d?.state}
          onChange={(v) => setValue(skill.id, v)}
        />
        {savedNote && <p className="muted">{savedNote}</p>}
      </section>

      <section className="detail-panel">
        <h2>Grupo e destino</h2>
        <p className="muted">{g.reason}</p>
        <p className="proposal">
          Sugestão: {SCOPE_LABELS[proposed]}
          {data.scope_overrides?.[skill.name]?.reason
            ? ` · ${data.scope_overrides[skill.name].reason}`
            : ' · proposta do grupo'}
        </p>
        <div className="scope-selects">
          <label className="field">
            Funcionalidade
            <select
              value={g.id}
              onChange={(e) => updateMeta({ groups: { ...meta.groups, [skill.id]: e.target.value } })}
            >
              {groups.map((gg) => (
                <option key={gg.id} value={gg.id}>
                  {gg.title}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Seu destino
            <select
              value={meta.scopes[skill.id] || ''}
              onChange={(e) => {
                const scopes = { ...meta.scopes }
                const v = e.target.value as Scope | ''
                if (v) scopes[skill.id] = v
                else delete scopes[skill.id]
                updateMeta({ scopes })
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
          {scope ? `Você indicou: ${SCOPE_LABELS[scope as Scope]}` : 'Destino ainda em aberto.'}
        </p>
        <p className="muted" style={{ fontSize: 13 }}>
          Mudança durável de agrupamento: peça a um agente com a skill <code>skill-manager</code> para
          editar o seed — o select acima é só rascunho neste browser.
        </p>
        <label className="field">
          Nota
          <input
            value={meta.notes[skill.id] || ''}
            maxLength={2000}
            placeholder="Contexto para o agente aplicar depois"
            onChange={(e) => updateMeta({ notes: { ...meta.notes, [skill.id]: e.target.value } })}
          />
        </label>
      </section>

      <section className="detail-panel">
        <h2>Origens ({skill.occurrences.length})</h2>
        {skill.occurrences.map((o) => (
          <div key={`${o.path}-${o.surface}`} className="origin-block">
            <p style={{ fontSize: 13, margin: '0 0 4px' }}>
              {o.surface} · {o.origin} · {o.status}
            </p>
            <div className="path-line">{o.path}</div>
            {o.path !== o.canonical && <div className="path-line muted">Fonte: {o.canonical}</div>}
            {o.excerpt && (
              <pre className="excerpt">
                {o.excerpt}
                {o.excerpt_truncated ? '\n\n[trecho limitado]' : ''}
              </pre>
            )}
          </div>
        ))}
      </section>

      <section className="detail-panel">
        <h2>Adjacentes no grupo “{g.title}”</h2>
        {adjacent.length === 0 ? (
          <p className="muted">Só esta skill neste grupo (com os filtros do inventário atual).</p>
        ) : (
          <ul className="adjacent-list">
            {adjacent.map((s) => (
              <li key={s.id}>
                <Link to={`/skills/${encodeURIComponent(s.id)}`}>{s.name}</Link>
                <span className="muted">
                  {decisions[s.id] ? VALUE_LABELS[decisions[s.id].state] : 'sem decisão'}
                </span>
                {s.description && <span className="skill-one-liner muted">{s.description}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <p>
        <Link to="/">← Voltar à lista</Link>
      </p>
    </main>
  )
}
