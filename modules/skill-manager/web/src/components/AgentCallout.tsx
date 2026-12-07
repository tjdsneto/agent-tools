export function AgentCallout() {
  return (
    <aside className="agent-callout" aria-label="Como gerenciar de verdade">
      <strong>Agentes aplicam; esta UI só marca intenção.</strong>
      <p>
        Use a skill <code>skill-manager</code> num agente (Claude / Cursor / Codex) para regenerar o
        inventário, mudar agrupamentos em <code>group-seed.json</code>, localizar skills nos
        harnesses e planejar habilitar / desabilitar / desinstalar — dry-run primeiro,{' '}
        <code>--apply</code> só com alvo nomeado. O que você marca aqui vira rascunho para esse
        fluxo; nada no disco muda pelo browser.
      </p>
    </aside>
  )
}
