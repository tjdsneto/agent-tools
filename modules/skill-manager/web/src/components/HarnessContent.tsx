import { useMemo, useState } from 'react'
import type { Skill } from '../types'

type Occ = Skill['occurrences'][number]

type Variant = {
  hash: string
  excerpt?: string
  excerpt_truncated?: boolean
  harnesses: Occ[]
}

function groupVariants(occs: Occ[]): Variant[] {
  const map = new Map<string, Variant>()
  for (const o of occs) {
    const hash = (o as Occ & { hash?: string }).hash || o.canonical || o.path
    const row = map.get(hash)
    if (row) {
      row.harnesses.push(o)
      if (!row.excerpt && o.excerpt) {
        row.excerpt = o.excerpt
        row.excerpt_truncated = o.excerpt_truncated
      }
    } else {
      map.set(hash, {
        hash,
        excerpt: o.excerpt,
        excerpt_truncated: o.excerpt_truncated,
        harnesses: [o],
      })
    }
  }
  return [...map.values()].sort((a, b) => b.harnesses.length - a.harnesses.length)
}

type Props = { skill: Skill }

export function HarnessContent({ skill }: Props) {
  const variants = useMemo(() => groupVariants(skill.occurrences), [skill.occurrences])
  const [variantIdx, setVariantIdx] = useState(0)
  const safeIdx = Math.min(variantIdx, Math.max(0, variants.length - 1))
  const current = variants[safeIdx]

  if (!current) {
    return <p className="muted">Sem conteúdo de SKILL.md neste inventário.</p>
  }

  const multi = variants.length > 1

  return (
    <div className="harness-content">
      {multi ? (
        <p className="muted" style={{ marginTop: 0 }}>
          {variants.length} variantes de conteúdo — escolha a aba. Harnesses com o mesmo hash
          compartilham o texto.
        </p>
      ) : (
        <p className="muted" style={{ marginTop: 0 }}>
          Mesmo conteúdo em {current.harnesses.length} instalação
          {current.harnesses.length === 1 ? '' : 'ões'} — sem duplicar o texto.
        </p>
      )}

      {multi && (
        <div className="harness-tabs" role="tablist" aria-label="Variantes de conteúdo">
          {variants.map((v, i) => (
            <button
              key={v.hash}
              type="button"
              role="tab"
              aria-selected={i === safeIdx}
              className={i === safeIdx ? 'active' : undefined}
              onClick={() => setVariantIdx(i)}
            >
              Variante {i + 1}
              <span className="tab-count">{v.harnesses.length}</span>
            </button>
          ))}
        </div>
      )}

      <div className="harness-badges">
        {current.harnesses.map((o) => (
          <span key={`${o.surface}-${o.path}`} className="badge" title={o.path}>
            {o.surface}
            {o.is_symlink ? ' · link' : ''}
          </span>
        ))}
      </div>

      <ul className="harness-paths muted">
        {current.harnesses.map((o) => (
          <li key={o.path}>
            <code>{o.path}</code>
            {o.path !== o.canonical && (
              <>
                {' '}
                → <code>{o.canonical}</code>
              </>
            )}
          </li>
        ))}
      </ul>

      {current.excerpt ? (
        <pre className="excerpt">
          {current.excerpt}
          {current.excerpt_truncated ? '\n\n[trecho limitado no inventário — abra o arquivo na árvore]' : ''}
        </pre>
      ) : (
        <p className="muted">
          Trecho não embutido nesta variante (mesmo hash de outra). Use a árvore de arquivos para
          abrir <code>SKILL.md</code>.
        </p>
      )}
    </div>
  )
}
