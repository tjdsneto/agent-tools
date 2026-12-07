import { useMemo, useState } from 'react'
import type { AppData, Group, Scope, Skill, ValueState } from '../types'

const VALUE_LABELS: Record<ValueState | 'pending', string> = {
  pending: 'Sem decisão',
  keep: 'Manter',
  remove: 'Remover',
  reflect: 'Refletir',
}

const SCOPE_LABELS: Record<Scope, string> = {
  global: 'Global',
  project: 'Por projeto',
  'on-demand': 'Sob demanda',
}

const INVOCATION_LABELS: Record<string, string> = {
  'usuário-e-modelo': 'Usuário e modelo',
  'só-usuário': 'Só usuário (slash/menu)',
  'só-modelo': 'Só modelo',
  'plugin-desabilitado': 'Plugin instalado, não habilitado',
}

const VALUE_KEY = 'skill-manager-value-v1'
const META_KEY = 'skill-manager-meta-v2'
const PAGE_SIZE = 24

type Meta = {
  groups: Record<string, string>
  scopes: Record<string, Scope>
  groupScopes: Record<string, Scope>
  notes: Record<string, string>
  groupNotes: Record<string, string>
}

type Props = { data: AppData }

function loadDecisions(): Record<string, { state: ValueState }> {
  try {
    const raw = JSON.parse(localStorage.getItem(VALUE_KEY) || '{}') as Record<string, { state?: string }>
    const out: Record<string, { state: ValueState }> = {}
    for (const [id, d] of Object.entries(raw)) {
      if (d?.state === 'keep' || d?.state === 'remove' || d?.state === 'reflect') out[id] = { state: d.state }
    }
    return out
  } catch {
    return {}
  }
}

function loadMeta(): Meta {
  const empty: Meta = { groups: {}, scopes: {}, groupScopes: {}, notes: {}, groupNotes: {} }
  try {
    const raw = JSON.parse(localStorage.getItem(META_KEY) || '{}') as Partial<Meta>
    return {
      groups: raw.groups || {},
      scopes: (raw.scopes || {}) as Record<string, Scope>,
      groupScopes: (raw.groupScopes || {}) as Record<string, Scope>,
      notes: raw.notes || {},
      groupNotes: raw.groupNotes || {},
    }
  } catch {
    return empty
  }
}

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
  const [page, setPage] = useState(0)
  const [summary, setSummary] = useState('')
  const [copyStatus, setCopyStatus] = useState('')
  /** Skill ids expanded in cards mode; default collapsed. */
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  /** View: paginated cards vs all skills under group accordions. */
  const [viewMode, setViewMode] = useState<'cards' | 'simple'>('simple')
  /** Group ids open in simple mode. */
  const [openGroups, setOpenGroups] = useState<Set<string> | null>(null)

  const persist = (nextDecisions: typeof decisions, nextMeta: Meta) => {
    localStorage.setItem(VALUE_KEY, JSON.stringify(nextDecisions))
    localStorage.setItem(META_KEY, JSON.stringify(nextMeta))
    setSummary('')
    setCopyStatus('Rascunho alterado. Prepare o resumo atualizado para registrar.')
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
        return true
      })
      .sort((a, b) => order.get(groupOf(a).id)! - order.get(groupOf(b).id)! || a.name.localeCompare(b.name))
    // eslint-disable-next-line react-hooks/exhaustive-deps -- groupOf/scopeOf close over meta
  }, [data.skills, decisions, meta, filter, search, groupFilter, origin, invocation, surface, scopeFilter, proposalFilter, groups])

  const pageCount = Math.max(1, Math.ceil(found.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount - 1)
  const pageItems = found.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE)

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

  const valueCounts = useMemo(() => {
    const c = { pending: 0, keep: 0, remove: 0, reflect: 0 }
    for (const s of data.skills) c[decisions[s.id]?.state || 'pending']++
    return c
  }, [data.skills, decisions])

  const scopedCount = data.skills.filter((s) => scopeOf(s)).length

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

  const updateMeta = (patch: Partial<Meta>) => {
    const next = { ...meta, ...patch }
    setMeta(next)
    persist(decisions, next)
  }

  const summaryText = () => {
    const lines = [
      'Skills globais — feedback sobre funcionalidades e escopo.',
      'Rascunho; não executar desinstalações com este texto.',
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
      if (meta.groupScopes[g.id]) lines.push(`Meu destino para o grupo: ${SCOPE_LABELS[meta.groupScopes[g.id]]}`)
      if (meta.groupNotes[g.id]) lines.push(`Feedback do grupo: ${meta.groupNotes[g.id]}`)
      for (const s of members) {
        const d = decisions[s.id]
        if (!d && !meta.scopes[s.id] && !meta.notes[s.id] && !meta.groups[s.id]) continue
        lines.push(
          `- ${s.name}` +
            (d ? ` | valor: ${VALUE_LABELS[d.state]}` : '') +
            (meta.scopes[s.id] ? ` | exceção de destino: ${SCOPE_LABELS[meta.scopes[s.id]]}` : '') +
            (meta.groups[s.id] ? ' | movida para esta funcionalidade' : '') +
            (meta.notes[s.id] ? ` | ${meta.notes[s.id]}` : ''),
        )
      }
      lines.push('')
    }
    lines.push(`Destinos indicados por mim: ${scopedCount} de ${data.skills.length}.`)
    return lines.join('\n')
  }

  let previousGroup = ''

  return (
    <main className="page">
      <div className="eyebrow">Revisão de skills · nenhuma instalação será alterada</div>
      <h1>Avaliar skills instaladas</h1>
      <p className="lead">
        Filtre por meio de invocação, fonte e grupo; marque valor, funcionalidade e destino. Nada é
        instalado ou removido por esta página.
      </p>
      <p className="muted">
        “Por projeto” significa tirar da exposição global depois de concordarmos e termos um caminho
        de instalação local. Não significa apagar a fonte da skill.
      </p>

      <div className="stats">
        <div className="stat">
          <strong>{data.skills.length}</strong>
          <span>skills agrupadas</span>
        </div>
        <div className="stat">
          <strong>{groups.length}</strong>
          <span>funcionalidades propostas</span>
        </div>
        <div className="stat">
          <strong>{data.skills.filter((s) => scopeOf(s) === 'project').length}</strong>
          <span>por projeto · suas escolhas</span>
        </div>
        <div className="stat">
          <strong>{scopedCount}</strong>
          <span>com destino indicado por você</span>
        </div>
      </div>

      <div className="notice">
        {data.export_disclaimer ||
          'Exportar o resumo não autoriza uninstall. Rascunho neste navegador; envie o resumo para registrar.'}
      </div>

      <div className="tools">
        <label className="field">
          Buscar skill ou descrição
          <input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(0)
            }}
            placeholder="Nome, uso, pacote ou caminho…"
          />
        </label>
        <label className="field">
          Grupo semântico
          <select
            value={groupFilter}
            onChange={(e) => {
              setGroupFilter(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todos os grupos</option>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.title} ({g.skills.length})
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Meio de invocação
          <select
            value={invocation}
            onChange={(e) => {
              setInvocation(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todos os meios</option>
            {invocations.map((m) => (
              <option key={m} value={m}>
                {INVOCATION_LABELS[m] || m}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Fonte / origem
          <select
            value={origin}
            onChange={(e) => {
              setOrigin(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todas as fontes</option>
            {origins.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="filter-row">
        <label className="field">
          Superfície (agente)
          <select
            value={surface}
            onChange={(e) => {
              setSurface(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todas as superfícies</option>
            {surfaces.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Destino que você indicou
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
          Minha proposta de destino
          <select
            value={proposalFilter}
            onChange={(e) => {
              setProposalFilter(e.target.value)
              setPage(0)
            }}
          >
            <option value="">Todas as sugestões</option>
            <option value="global">Global</option>
            <option value="project">Por projeto</option>
            <option value="on-demand">Sob demanda</option>
          </select>
        </label>
      </div>

      <div className="filters" role="group" aria-label="Filtrar por valor">
        {(
          [
            ['all', `Todos os valores · ${data.skills.length}`],
            ['pending', `Sem decisão · ${valueCounts.pending}`],
            ['keep', `Manter · ${valueCounts.keep}`],
            ['remove', `Remover · ${valueCounts.remove}`],
            ['reflect', `Refletir · ${valueCounts.reflect}`],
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
        <p className="muted" style={{ margin: 0 }}>
          {found.length} skills neste filtro · propostas de escopo não contam como decisões suas
        </p>
        <div className="collapse-actions">
          <div className="view-mode" role="group" aria-label="Modo de visualização">
            <button
              type="button"
              aria-pressed={viewMode === 'simple'}
              onClick={() => setViewMode('simple')}
            >
              Simples (todas)
            </button>
            <button
              type="button"
              aria-pressed={viewMode === 'cards'}
              onClick={() => setViewMode('cards')}
            >
              Cards (páginas)
            </button>
          </div>
          {viewMode === 'cards' ? (
            <>
              <button
                type="button"
                onClick={() => setExpanded(new Set(pageItems.map((s) => s.id)))}
                disabled={pageItems.length === 0}
              >
                Expandir desta página
              </button>
              <button
                type="button"
                onClick={() => setExpanded(new Set())}
                disabled={expanded.size === 0}
              >
                Recolher todas
              </button>
            </>
          ) : (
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
          )}
        </div>
      </div>

      {viewMode === 'simple' && (
        <section className="simple-list" aria-label="Lista simples por grupo">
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
                  <ul className="simple-children">
                    {members.map((s) => {
                      const d = decisions[s.id]
                      const desc = s.description || ''
                      return (
                        <li key={s.id} className="simple-child" data-state={d?.state || 'pending'}>
                          <div className="simple-child-main">
                            <span className="skill-name">{s.name}</span>
                            {desc && <span className="skill-one-liner muted">{desc}</span>}
                          </div>
                          <div className="decisions" role="group" aria-label={`Valor de ${s.name}`}>
                            {(['keep', 'remove', 'reflect'] as ValueState[]).map((v) => (
                              <button
                                key={v}
                                type="button"
                                data-value={v}
                                aria-pressed={d?.state === v}
                                onClick={() => setValue(s.id, v)}
                              >
                                {VALUE_LABELS[v]}
                              </button>
                            ))}
                            {d && (
                              <button type="button" onClick={() => setValue(s.id, null)}>
                                Limpar
                              </button>
                            )}
                          </div>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            )
          })}
        </section>
      )}

      {viewMode === 'cards' && (
      <section className="list" aria-label="Lista agrupada de skills">
        {pageItems.length === 0 && <p className="muted">Nenhuma skill neste filtro.</p>}
        {pageItems.map((s) => {
          const g = groupOf(s)
          const showHeading = g.id !== previousGroup
          previousGroup = g.id
          const d = decisions[s.id]
          const isOpen = expanded.has(s.id)
          const desc = s.description || 'Sem descrição legível; veja os trechos e avisos.'
          return (
            <div key={s.id}>
              {showHeading && (
                <div className="group-heading">
                  <h2>{g.title}</h2>
                  <p>{g.reason}</p>
                  <p className="proposal">
                    Sugestão de Hermes: {SCOPE_LABELS[g.scope_proposal]} — não confirmada por você.
                  </p>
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
                      Feedback sobre o grupo
                      <input
                        value={meta.groupNotes[g.id] || ''}
                        maxLength={2000}
                        placeholder="O que separar, preservar ou discutir?"
                        onChange={(e) =>
                          updateMeta({ groupNotes: { ...meta.groupNotes, [g.id]: e.target.value } })
                        }
                      />
                    </label>
                  </div>
                </div>
              )}
              <article className={`skill${isOpen ? '' : ' is-collapsed'}`} data-state={d?.state || 'pending'}>
                <div className="skill-summary">
                  <button
                    type="button"
                    className="skill-toggle"
                    aria-expanded={isOpen}
                    aria-controls={`skill-body-${s.id}`}
                    onClick={() => {
                      const next = new Set(expanded)
                      if (next.has(s.id)) next.delete(s.id)
                      else next.add(s.id)
                      setExpanded(next)
                    }}
                  >
                    <span className="chevron" aria-hidden>
                      {isOpen ? '▼' : '▶'}
                    </span>
                    <span className="skill-summary-main">
                      <span className="group-title">{g.title}</span>
                      <span className="skill-name">{s.name}</span>
                      {!isOpen && (
                        <span className="skill-one-liner muted">{desc}</span>
                      )}
                    </span>
                  </button>
                  <div className="decisions skill-summary-actions" role="group" aria-label={`Valor de ${s.name}`}>
                    {(['keep', 'remove', 'reflect'] as ValueState[]).map((v) => (
                      <button
                        key={v}
                        type="button"
                        data-value={v}
                        aria-pressed={d?.state === v}
                        onClick={() => setValue(s.id, v)}
                      >
                        {VALUE_LABELS[v]}
                      </button>
                    ))}
                    {d && (
                      <button type="button" onClick={() => setValue(s.id, null)}>
                        Limpar
                      </button>
                    )}
                  </div>
                </div>
                {isOpen && (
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
                    </div>
                    <p>{desc}</p>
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
                            onChange={(e) =>
                              updateMeta({ groups: { ...meta.groups, [s.id]: e.target.value } })
                            }
                          >
                            {groups.map((gg) => (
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
                          onChange={(e) =>
                            updateMeta({ notes: { ...meta.notes, [s.id]: e.target.value } })
                          }
                        />
                      </label>
                    </div>
                    <details>
                      <summary style={{ cursor: 'pointer', color: 'var(--muted)', padding: '12px 0' }}>
                        {s.occurrences.length} origens · ler instruções
                      </summary>
                      {s.occurrences.map((o) => (
                        <div
                          key={`${o.path}-${o.surface}`}
                          style={{ borderTop: '1px solid var(--line)', padding: '10px 0' }}
                        >
                          <p style={{ fontSize: 13 }}>
                            {o.surface} · {o.origin} · {o.status}
                          </p>
                          <div style={{ fontFamily: 'ui-monospace, monospace', fontSize: 11 }}>{o.path}</div>
                          {o.excerpt && (
                            <pre
                              style={{
                                whiteSpace: 'pre-wrap',
                                background: '#f6f7f3',
                                border: '1px solid var(--line)',
                                borderRadius: 5,
                                padding: 12,
                                fontSize: 11,
                                maxHeight: 280,
                                overflow: 'auto',
                              }}
                            >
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
        })}
      </section>
      )}

      {viewMode === 'cards' && (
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
      )}

      <section className="export">
        <h2 style={{ margin: 0, fontSize: 21 }}>Registrar seu feedback</h2>
        <p>
          Gere o resumo, copie e cole onde for registrar. Exportar <strong>não</strong> autoriza
          uninstall. Nenhuma remoção será executada por esta página.
        </p>
        <div className="export-actions">
          <button
            type="button"
            className="primary"
            onClick={() => {
              setSummary(summaryText())
              setCopyStatus('Resumo pronto. Copie para registrar.')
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
                      schema: 2,
                      inventory_created_at: data.created_at,
                      exported_at: new Date().toISOString(),
                      not_authorization_to_uninstall: true,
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
              a.download = 'skills-funcionalidades-rascunho.json'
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

      <footer style={{ paddingTop: 24, fontSize: 12, color: 'var(--muted)' }}>
        <p>{data.scope}</p>
        <p>
          Coletado em {new Date(data.created_at).toLocaleString('pt-BR')} · UI React · export ≠
          uninstall
        </p>
      </footer>
    </main>
  )
}
