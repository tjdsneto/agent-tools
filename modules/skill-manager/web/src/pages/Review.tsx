import { Link } from 'react-router-dom'
import { useMemo, useState } from 'react'
import { AgentCallout } from '../components/AgentCallout'
import { DecisionButtons } from '../components/DecisionButtons'
import { LifecycleBadge } from '../components/LifecycleBadge'
import { ProvenanceBadge } from '../components/ProvenanceBadge'
import { SkillCard } from '../components/SkillCard'
import {
  INVOCATION_LABELS,
  SCOPE_LABELS,
  VALUE_LABELS,
  VALUE_STATES,
  loadDecisions,
  loadMeta,
  saveDecisions,
} from '../decisions'
import { kindOf, lifecycleLabels } from '../lifecycle'
import type { AppData, DecisionMeta, Group, LifecycleKind, Scope, Skill, ValueState } from '../types'

const PAGE_SIZE = 24

type Props = { data: AppData }

export function Review({ data }: Props) {
  const groups = data.functional_groups.groups
  const byGroupId = useMemo(() => new Map(groups.map((g) => [g.id, g])), [groups])
  const [decisions, setDecisions] = useState(loadDecisions)
  const [meta, setMeta] = useState(loadMeta)
  const [filter, setFilter] = useState<'all' | ValueState | 'pending'>('all')
  const [search, setSearch] = useState('')
  const [groupFilter, setGroupFilter] = useState('')
  const [origin, setOrigin] = useState('')
  const [invocation, setInvocation] = useState('')
  const [surface, setSurface] = useState('')
  const [scopeFilter, setScopeFilter] = useState('')
  const [proposalFilter, setProposalFilter] = useState('')
  const [lifecycleFilter, setLifecycleFilter] = useState<LifecycleKind | ''>('')
  const [summary, setSummary] = useState('')
  const [copyStatus, setCopyStatus] = useState('')
  const [openGroups, setOpenGroups] = useState<Set<string> | null>(null)
  const [viewMode, setViewMode] = useState<'list' | 'cards'>('list')
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  const [page, setPage] = useState(0)

  const persist = (nextDecisions: typeof decisions, nextMeta: DecisionMeta) => {
    saveDecisions(nextDecisions, nextMeta)
    setSummary('')
    setCopyStatus('Rascunho alterado. Prepare o resumo atualizado para o agente.')
  }

  const groupOf = (s: Skill): Group => {
    const override = meta.groups[s.id]
    const id = override || data.functional_groups.by_name[s.name]
    return byGroupId.get(id) || groups[0]
  }

  const proposedScope = (s: Skill): Scope =>
    data.scope_overrides?.[s.name]?.scope || groupOf(s).scope_proposal

  const scopeOf = (s: Skill): Scope | '' => {
    if (meta.scopes[s.id]) return meta.scopes[s.id]
    const g = groupOf(s)
    if (meta.groupScopes[g.id]) return meta.groupScopes[g.id]
    return ''
  }

  const found = useMemo(() => {
    const q = search.toLocaleLowerCase()
    const order = new Map(groups.map((g, i) => [g.id, i]))
    return data.skills
      .filter((s) => {
        const g = groupOf(s)
        if (groupFilter && g.id !== groupFilter) return false
        if (surface && !s.surfaces.includes(surface)) return false
        if (origin && !s.origins.includes(origin)) return false
        if (invocation && !(s.invocation_means || []).includes(invocation)) return false
        if (q && ![s.name, s.description, ...s.origins, ...s.surfaces].join(' ').toLocaleLowerCase().includes(q))
          return false
        const state = decisions[s.id]?.state || 'pending'
        if (filter !== 'all' && state !== filter) return false
        const sc = scopeOf(s)
        if (scopeFilter === 'undecided' && sc) return false
        if (scopeFilter && scopeFilter !== 'undecided' && sc !== scopeFilter) return false
        if (proposalFilter && proposedScope(s) !== proposalFilter) return false
        if (lifecycleFilter && kindOf(s) !== lifecycleFilter) return false
        return true
      })
      .sort((a, b) => order.get(groupOf(a).id)! - order.get(groupOf(b).id)! || a.name.localeCompare(b.name))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data.skills, decisions, meta, filter, search, groupFilter, origin, invocation, surface, scopeFilter, proposalFilter, lifecycleFilter, groups])

  const groupedFound = useMemo(() => {
    const map = new Map<string, { group: Group; skills: Skill[] }>()
    for (const s of found) {
      const g = groupOf(s)
      const row = map.get(g.id)
      if (row) row.skills.push(s)
      else map.set(g.id, { group: g, skills: [s] })
    }
    return [...map.values()]
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [found, meta, groups])

  const effectiveOpenGroups = useMemo(() => {
    if (openGroups) return openGroups
    return new Set(groupedFound.map((row) => row.group.id))
  }, [openGroups, groupedFound])

  const pageCount = Math.max(1, Math.ceil(found.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount - 1)
  const pageItems = found.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE)

  const valueCounts = useMemo(() => {
    const c: Record<'pending' | ValueState, number> = {
      pending: 0,
      enable: 0,
      disable: 0,
      uninstall: 0,
    }
    for (const s of data.skills) c[decisions[s.id]?.state || 'pending']++
    return c
  }, [data.skills, decisions])

  const scopedCount = data.skills.filter((s) => scopeOf(s)).length

  const lifecycleCounts = useMemo(() => {
    const c: Record<LifecycleKind, number> = { scaffold: 0, knowledge: 0, taste: 0, unknown: 0 }
    for (const s of data.skills) c[kindOf(s)]++
    return c
  }, [data.skills])

  const surfaces = useMemo(
    () => [...new Set(data.skills.flatMap((s) => s.surfaces))].sort(),
    [data.skills],
  )
  const origins = useMemo(
    () => [...new Set(data.skills.flatMap((s) => s.origins))].sort((a, b) => a.localeCompare(b)),
    [data.skills],
  )
  const invocations = useMemo(
    () =>
      Object.keys(INVOCATION_LABELS).filter((m) =>
        data.skills.some((s) => (s.invocation_means || []).includes(m)),
      ),
    [data.skills],
  )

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

  const summaryText = () => {
    const lines = [
      'Skills globais — rascunho de intenção para o agente (skill-manager).',
      'NÃO executar desinstalações só com este texto.',
      `Inventário: ${data.created_at}`,
      '',
    ]
    for (const g of groups) {
      const members = data.skills.filter((s) => groupOf(s).id === g.id)
      const touched =
        meta.groupScopes[g.id] ||
        meta.groupNotes[g.id] ||
        members.some((s) => decisions[s.id] || meta.scopes[s.id] || meta.notes[s.id] || meta.groups[s.id])
      if (!touched) continue
      lines.push(`## ${g.title}`)
      if (meta.groupScopes[g.id]) lines.push(`Destino do grupo: ${SCOPE_LABELS[meta.groupScopes[g.id]]}`)
      if (meta.groupNotes[g.id]) lines.push(`Nota do grupo: ${meta.groupNotes[g.id]}`)
      for (const s of members) {
        const d = decisions[s.id]
        if (!d && !meta.scopes[s.id] && !meta.notes[s.id] && !meta.groups[s.id]) continue
        lines.push(
          `- ${s.name}` +
            (d ? ` | intenção: ${VALUE_LABELS[d.state]}` : '') +
            (meta.scopes[s.id] ? ` | destino: ${SCOPE_LABELS[meta.scopes[s.id]]}` : '') +
            (meta.groups[s.id] ? ' | grupo override (rascunho UI)' : '') +
            (meta.notes[s.id] ? ` | ${meta.notes[s.id]}` : ''),
        )
      }
      lines.push('')
    }
    lines.push(`Destinos indicados: ${scopedCount} de ${data.skills.length}.`)
    lines.push('Aplicar via skill skill-manager + actions.py (dry-run → --apply).')
    return lines.join('\n')
  }

  let previousGroup = ''
  const extraFilterCount = [groupFilter, lifecycleFilter, surface, origin, invocation, scopeFilter, proposalFilter].filter(
    Boolean,
  ).length

  return (
    <main className="page">
      <h1>Review de skills</h1>
      <p className="lead">
        Abra uma skill para revisar seu conteúdo. Suas decisões ficam no rascunho para o agente;
        nada muda no disco por esta página.
      </p>

      <div className="stats">
        <div className="stat">
          <strong>{data.skills.length}</strong>
          <span>skills agrupadas</span>
        </div>
        <div className="stat">
          <strong>{groups.length}</strong>
          <span>grupos</span>
        </div>
        <div className="stat">
          <strong>{scopedCount}</strong>
          <span>com destino seu</span>
        </div>
        <div className="stat">
          <strong>{valueCounts.pending}</strong>
          <span>sem decisão</span>
        </div>
      </div>

      <label className="field search-field">
        Buscar skills
        <input
          type="search"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setPage(0)
          }}
          placeholder="Nome, descrição ou origem"
        />
      </label>
      <details className="filter-options">
        <summary>Mais filtros{extraFilterCount > 0 && ` (${extraFilterCount} ${extraFilterCount === 1 ? 'ativo' : 'ativos'})`}</summary>
        <div className="filter-row">
        <label className="field">
          Grupo
          <select
            value={groupFilter}
            onChange={(e) => {
              setGroupFilter(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todos</option>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.title}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Ciclo de vida
          <select
            value={lifecycleFilter}
            onChange={(e) => {
              setLifecycleFilter(e.target.value as LifecycleKind | '')
              setPage(0)
            }}
          >
            <option value="">Todos</option>
            {lifecycleLabels(data).map((k) => (
              <option key={k.id} value={k.id}>
                {k.title} · {lifecycleCounts[k.id] ?? 0}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Harness
          <select
            value={surface}
            onChange={(e) => {
              setSurface(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todas</option>
            {surfaces.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Origem
          <select
            value={origin}
            onChange={(e) => {
              setOrigin(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todas</option>
            {origins.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Invocação
          <select
            value={invocation}
            onChange={(e) => {
              setInvocation(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todas</option>
            {invocations.map((m) => (
              <option key={m} value={m}>
                {INVOCATION_LABELS[m] || m}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Destino indicado
          <select
            value={scopeFilter}
            onChange={(e) => {
              setScopeFilter(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todos</option>
            <option value="undecided">Ainda não indiquei</option>
            <option value="global">Global</option>
            <option value="project">Por projeto</option>
            <option value="on-demand">Sob demanda</option>
          </select>
        </label>
        <label className="field">
          Proposta de destino
          <select
            value={proposalFilter}
            onChange={(e) => {
              setProposalFilter(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todas</option>
            <option value="global">Global</option>
            <option value="project">Por projeto</option>
            <option value="on-demand">Sob demanda</option>
          </select>
        </label>
        </div>
      </details>

      <div className="filters" role="group" aria-label="Filtrar por intenção">
        {(
          [
            ['all', `Todas · ${data.skills.length}`],
            ['pending', `Sem decisão · ${valueCounts.pending}`],
            ...VALUE_STATES.map((v) => [v, `${VALUE_LABELS[v]} · ${valueCounts[v]}`] as const),
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            aria-pressed={filter === k}
            onClick={() => {
              setFilter(k)
              setPage(0)
            }}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="list-toolbar">
        <p className="muted" style={{ margin: 0 }} role="status">
          {found.length} de {data.skills.length} skills
        </p>
        <div className="collapse-actions">
          <a href="#rascunho">Ir ao rascunho</a>
          <div className="view-mode" role="group" aria-label="Modo de visualização">
            <button type="button" aria-pressed={viewMode === 'list'} onClick={() => setViewMode('list')}>
              Lista
            </button>
            <button type="button" aria-pressed={viewMode === 'cards'} onClick={() => setViewMode('cards')}>
              Cards (completo)
            </button>
          </div>
          {viewMode === 'list' ? (
            <>
              <button
                type="button"
                onClick={() => setOpenGroups(new Set(groupedFound.map((row) => row.group.id)))}
                disabled={groupedFound.length === 0}
              >
                Expandir grupos
              </button>
              <button
                type="button"
                onClick={() => setOpenGroups(new Set())}
                disabled={effectiveOpenGroups.size === 0}
              >
                Recolher grupos
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => setExpanded(new Set(pageItems.map((s) => s.id)))}
                disabled={pageItems.length === 0}
              >
                Expandir desta página
              </button>
              <button type="button" onClick={() => setExpanded(new Set())} disabled={expanded.size === 0}>
                Recolher cards
              </button>
            </>
          )}
        </div>
      </div>

      {viewMode === 'list' && (
        <section className="simple-list" aria-label="Lista por grupo">
          {groupedFound.length === 0 && <p className="muted">Nenhuma skill neste filtro.</p>}
          {groupedFound.map(({ group: g, skills: members }) => {
            const open = effectiveOpenGroups.has(g.id)
            return (
              <div key={g.id} className="simple-group">
                <button
                  type="button"
                  className="simple-group-toggle"
                  aria-expanded={open}
                  onClick={() => {
                    const next = new Set(effectiveOpenGroups)
                    if (next.has(g.id)) next.delete(g.id)
                    else next.add(g.id)
                    setOpenGroups(next)
                  }}
                >
                  <span className="chevron" aria-hidden>
                    {open ? '▼' : '▶'}
                  </span>
                  <span className="simple-group-title">{g.title}</span>
                  <span className="badge">{members.length}</span>
                  <span className="badge variant">{SCOPE_LABELS[g.scope_proposal]}</span>
                </button>
                {open && (
                  <>
                    <div className="group-list-meta">
                      <p className="muted" style={{ margin: '8px 0' }}>
                        {g.reason}
                      </p>
                      <div className="scope-selects">
                        <label className="field">
                          Destino do grupo
                          <select
                            value={meta.groupScopes[g.id] || ''}
                            onChange={(e) => {
                              const groupScopes = { ...meta.groupScopes }
                              const v = e.target.value as Scope | ''
                              if (v) groupScopes[g.id] = v
                              else delete groupScopes[g.id]
                              updateMeta({ groupScopes })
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
                          Nota do grupo
                          <input
                            value={meta.groupNotes[g.id] || ''}
                            maxLength={2000}
                            placeholder="O que separar ou preservar?"
                            onChange={(e) =>
                              updateMeta({ groupNotes: { ...meta.groupNotes, [g.id]: e.target.value } })
                            }
                          />
                        </label>
                      </div>
                    </div>
                    <ul className="simple-children">
                      {members.map((s) => {
                        const d = decisions[s.id]
                        const desc = s.description || ''
                        return (
                          <li key={s.id} className="simple-child" data-state={d?.state || 'pending'}>
                          <div className="simple-child-main">
                            <span className="skill-name-row">
                              <Link className="skill-name" to={`/skills/${encodeURIComponent(s.id)}`}>
                                {s.name}
                              </Link>
                              <ProvenanceBadge skill={s} />
                              <LifecycleBadge data={data} skill={s} />
                            </span>
                            {desc && <span className="skill-one-liner muted">{desc}</span>}
                          </div>
                            <DecisionButtons
                              name={s.name}
                              skillId={s.id}
                              state={d?.state}
                              onChange={(v) => setValue(s.id, v)}
                              compact
                            />
                          </li>
                        )
                      })}
                    </ul>
                  </>
                )}
              </div>
            )
          })}
        </section>
      )}

      {viewMode === 'cards' && (
        <>
          <section className="list" aria-label="Cards completos">
            {pageItems.length === 0 && <p className="muted">Nenhuma skill neste filtro.</p>}
            {pageItems.map((s) => {
              const g = groupOf(s)
              const showHeading = g.id !== previousGroup
              previousGroup = g.id
              const isOpen = expanded.has(s.id)
              return (
                <SkillCard
                  key={s.id}
                  skill={s}
                  group={g}
                  data={data}
                  decision={decisions[s.id]?.state}
                  meta={meta}
                  open={isOpen}
                  showGroupHeading={showHeading}
                  onToggle={() => {
                    const next = new Set(expanded)
                    if (next.has(s.id)) next.delete(s.id)
                    else next.add(s.id)
                    setExpanded(next)
                  }}
                  onValue={(v) => setValue(s.id, v)}
                  onMeta={updateMeta}
                  onGroupMeta={updateMeta}
                  proposedScope={proposedScope}
                  scopeOf={scopeOf}
                />
              )
            })}
          </section>
          <div className="pager">
            <button type="button" disabled={safePage === 0} onClick={() => setPage(safePage - 1)}>
              Anterior
            </button>
            <span className="muted">
              {found.length ? `Página ${safePage + 1} de ${pageCount}` : 'Sem resultados'}
            </span>
            <button
              type="button"
              disabled={(safePage + 1) * PAGE_SIZE >= found.length}
              onClick={() => setPage(safePage + 1)}
            >
              Próximas
            </button>
          </div>
        </>
      )}

      <section className="export" id="rascunho">
        <h2 style={{ margin: 0, fontSize: 21 }}>Rascunho para o agente</h2>
        <p>
          Exporte e entregue a um agente com a skill <code>skill-manager</code>. Exportar{' '}
          <strong>não</strong> autoriza uninstall.
        </p>
        <div className="export-actions">
          <button
            type="button"
            className="primary"
            onClick={() => {
              setSummary(summaryText())
              setCopyStatus('Resumo pronto.')
            }}
          >
            Preparar resumo
          </button>
          <button
            type="button"
            disabled={!summary}
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(summary)
                setCopyStatus('Copiado.')
              } catch {
                setCopyStatus('Selecione o texto e copie manualmente.')
              }
            }}
          >
            Copiar resumo
          </button>
          <button
            type="button"
            onClick={() => {
              const blob = new Blob(
                [
                  JSON.stringify(
                    {
                      schema: 4,
                      inventory_created_at: data.created_at,
                      exported_at: new Date().toISOString(),
                      not_authorization_to_uninstall: true,
                      apply_via_skill: 'skill-manager',
                      decisions: Object.entries(decisions).map(([id, d]) => ({
                        id,
                        name: data.skills.find((s) => s.id === id)?.name,
                        ...d,
                      })),
                      metadata: meta,
                    },
                    null,
                    2,
                  ),
                ],
                { type: 'application/json' },
              )
              const a = document.createElement('a')
              a.href = URL.createObjectURL(blob)
              a.download = 'skills-intencoes-rascunho.json'
              a.click()
              URL.revokeObjectURL(a.href)
            }}
          >
            Baixar rascunho JSON
          </button>
        </div>
        {summary && (
          <textarea readOnly value={summary} style={{ minHeight: 180, marginTop: 12, width: '100%' }} />
        )}
        <p style={{ fontWeight: 600 }}>{copyStatus}</p>
      </section>
      <AgentCallout />

      <footer style={{ paddingTop: 24, fontSize: 12, color: 'var(--muted)' }}>
        <p>{data.scope}</p>
        <p>
          Coletado em {new Date(data.created_at).toLocaleString('pt-BR')} · skill-manager · export ≠
          apply
        </p>
      </footer>
    </main>
  )
}
