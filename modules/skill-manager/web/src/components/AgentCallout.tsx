export function AgentCallout() {
  return (
    <aside className="agent-callout" aria-label="Esta página não altera o disco">
      <strong>Só rascunho aqui — o disco não muda pelo browser.</strong>
      <p>
        Marcações nesta UI são intenção. Para regenerar inventário, mudar agrupamentos ou
        planejar habilitar / desabilitar / desinstalar, use a skill <code>skill-manager</code> num
        chat (Claude / Cursor / Codex): dry-run primeiro, <code>--apply</code> só com alvo nomeado.
      </p>
    </aside>
  )
}
