import { useId, useMemo, useState, type KeyboardEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { AppData, Skill } from '../types'

type Entry = { skill: Skill; copies: Skill['occurrences'] }

export function Harnesses({ data }: { data: AppData }) {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState('')
  const tabsId = useId()
  const byHarness = useMemo(() => {
    const result = new Map<string, Entry[]>((data.supported_surfaces ?? []).map((name) => [name, []]))
    for (const { surface } of data.roots ?? []) result.set(surface, [])
    for (const skill of data.skills) {
      const copiesByHarness = new Map<string, Skill['occurrences']>()
      for (const copy of skill.occurrences) {
        const copies = copiesByHarness.get(copy.surface) ?? []
        copies.push(copy)
        copiesByHarness.set(copy.surface, copies)
      }
      for (const [surface, copies] of copiesByHarness) {
        const entries = result.get(surface) ?? []
        entries.push({ skill, copies })
        result.set(surface, entries)
      }
    }
    for (const entries of result.values()) {
      entries.sort((a, b) => a.skill.name.localeCompare(b.skill.name))
    }
    return result
  }, [data.roots, data.skills, data.supported_surfaces])

  const names = [...byHarness.keys()].sort((a, b) => a.localeCompare(b))
  const requested = params.get('harness')
  const selected = requested && byHarness.has(requested) ? requested : names[0] ?? ''
  const selectedIndex = names.indexOf(selected)
  const tabId = (index: number) => `${tabsId}-tab-${index}`
  const panelId = `${tabsId}-panel`
  const selectHarness = (name: string) => setParams({ harness: name })
  const onTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let next: number
    switch (event.key) {
      case 'ArrowLeft': next = (index + names.length - 1) % names.length; break
      case 'ArrowRight': next = (index + 1) % names.length; break
      case 'Home': next = 0; break
      case 'End': next = names.length - 1; break
      default: return
    }
    event.preventDefault()
    event.currentTarget.ownerDocument.getElementById(tabId(next))?.focus()
    if (next !== index) selectHarness(names[next])
  }
  const roots = data.roots?.filter(({ surface }) => surface === selected)
  const entries = byHarness.get(selected) ?? []
  const query = search.trim().toLocaleLowerCase()
  const visible = entries.filter(({ skill, copies }) =>
    [skill.name, ...copies.flatMap(({ origin, path }) => [origin, path])]
      .some((text) => text.toLocaleLowerCase().includes(query)),
  )

  return (
    <main className="page">
      <h1>Skills por harness</h1>
      <p className="lead">
        Veja as skills detectadas na coleta mais recente. Presença no inventário não significa
        que a skill esteja habilitada ou em uso.
      </p>
      {names.length === 0 ? (
        <p>Nenhum harness detectado neste inventário.</p>
      ) : (
        <>
          <div className="harness-tabs" role="tablist" aria-label="Harnesses">
            {names.map((name, index) => (
              <button
                key={name}
                type="button"
                role="tab"
                id={tabId(index)}
                aria-controls={panelId}
                aria-selected={name === selected}
                tabIndex={name === selected ? 0 : -1}
                className={name === selected ? 'active' : undefined}
                onClick={() => selectHarness(name)}
                onKeyDown={(event) => onTabKeyDown(event, index)}
              >
                {name}<span className="tab-count">{' '}{byHarness.get(name)?.length}</span>
              </button>
            ))}
          </div>
          <div id={panelId} role="tabpanel" aria-labelledby={tabId(selectedIndex)}>
            <label className="field search-field">
              Buscar neste harness
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Nome, origem ou caminho" />
            </label>
            {roots && roots.length > 0 && (
              <details className="filter-options" key={selected}>
                <summary>Diretórios coletados ({roots.length})</summary>
                <ul>
                  {roots.map(({ origin, path }) => (
                    <li className="path-line" key={JSON.stringify([origin, path])}>{path}</li>
                  ))}
                </ul>
              </details>
            )}
            <p className="muted" aria-live="polite">{visible.length} de {entries.length} skills · {selected}</p>
            {visible.length === 0 && (
              <p>{entries.length
                ? 'Nenhuma skill corresponde à busca.'
                : roots?.length === 0
                  ? 'Nenhum diretório de skills detectado neste harness.'
                  : 'Nenhuma skill detectada neste harness.'}</p>
            )}
            <ul className="simple-children">
              {visible.map(({ skill, copies }) => (
                <li key={skill.id} className="simple-child">
                  <div className="simple-child-main">
                    <div>
                      <Link className="skill-name" to={`/skills/${encodeURIComponent(skill.id)}`}>{skill.name}</Link>
                      {copies.some(({ is_symlink }) => is_symlink) && (
                        <> <span className="badge">
                          {copies.every(({ is_symlink }) => is_symlink) ? 'Symlink' : 'Inclui symlink'}
                        </span></>
                      )}
                    </div>
                    <details key={selected}>
                      <summary>{copies.length === 1 ? copies[0].origin : `${copies.length} origens neste harness`}</summary>
                      {copies.map((copy) => (
                        <div className="origin-block" key={JSON.stringify([copy.origin, copy.path])}>
                          <span>{copy.origin} · {copy.status}{copy.is_symlink && ' · Symlink'}</span>
                          <div className="path-line">{copy.path}</div>
                          {copy.is_symlink && copy.canonical !== copy.path && (
                            <div className="path-line">Destino: {copy.canonical}</div>
                          )}
                        </div>
                      ))}
                    </details>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </main>
  )
}
