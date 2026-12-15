import { Link, useParams } from 'react-router-dom'
import { useMemo, useState } from 'react'
import { AgentCallout } from '../components/AgentCallout'
import { DecisionButtons } from '../components/DecisionButtons'
import { HarnessContent } from '../components/HarnessContent'
import { LifecycleBadge } from '../components/LifecycleBadge'
import { ProvenanceBadge } from '../components/ProvenanceBadge'
import { ProvenancePanel } from '../components/ProvenancePanel'
import { SkillFileTree } from '../components/SkillFileTree'
import {
  INVOCATION_LABELS,
  SCOPE_LABELS,
  VALUE_LABELS,
  loadDecisions,
  loadMeta,
  saveDecisions,
} from '../decisions'
import { kindOf, lifecycleLabel } from '../lifecycle'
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
  const related = data.skills
    .filter((s) => s.id !== skill.id && groupOf(s).id === g.id)
    .sort((a, b) => a.name.localeCompare(b.name))
  const proposed = data.scope_overrides?.[skill.name]?.scope || g.scope_proposal
  const scope = meta.scopes[skill.id] || meta.groupScopes[g.id] || ('' as Scope | '')
  const kind = kindOf(skill)
  const life = lifecycleLabel(data, kind)

  return (
    <main className="page skill-detail">
      <p className="crumb">
        <Link to="/">Review</Link>
        <span aria-hidden> / </span>
        <span>{skill.name}</span>
      </p>
      <h1 className="skill-detail-title">
        {skill.name} <ProvenanceBadge skill={skill} />
      </h1>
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
          <span className="badge variant">{skill.variants} variantes de conteúdo</span>
        )}
        {skill.adapted_fork && <span className="badge variant">fork adaptado</span>}
        {d && <span className="badge">{VALUE_LABELS[d.state]}</span>}
      </div>

      <section className="detail-panel">
        <h2>Intenção</h2>
        <p className="muted">Suas decisões ficam no rascunho local, sem alterar o disco.</p>
        <DecisionButtons
          name={skill.name}
          skillId={skill.id}
          state={d?.state}
          onChange={(v) => setValue(skill.id, v)}
        />
        {savedNote && <p className="muted">{savedNote}</p>}
      </section>

      <section className="detail-panel">
        <h2>Ciclo de vida</h2>
        <p className="life-line">
          <LifecycleBadge data={data} skill={skill} showUnknown />
          <span className="muted">{kind === 'unknown' ? life.description : `Expira ${life.expires}.`}</span>
        </p>
        {skill.lifecycle?.why ? (
          <p className="life-why">{skill.lifecycle.why}</p>
        ) : (
          <p className="muted">
            Um agente com a skill <code>skill-manager</code> registra o tipo e o porquê.
          </p>
        )}
      </section>

      <section className="detail-panel">
        <h2>Proveniência</h2>
        <ProvenancePanel skill={skill} />
      </section>

      <section className="detail-panel">
        <h2>Conteúdo (SKILL.md)</h2>
        <HarnessContent skill={skill} />
      </section>

      <section className="detail-panel">
        <h2>Arquivos da skill</h2>
        <SkillFileTree skill={skill} />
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
        <h2>Skills relacionadas (grupo “{g.title}”)</h2>
        {related.length === 0 ? (
          <p className="muted">Só esta skill neste grupo.</p>
        ) : (
          <ul className="adjacent-list">
            {related.map((s) => (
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

      <AgentCallout />
      <p>
        <Link to="/">← Voltar à lista</Link>
      </p>
    </main>
  )
}
