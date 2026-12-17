#!/usr/bin/env python3
"""Build app-data.json (+ markdown listing) under out/. Proposals only — no install changes.

The React app (web/) is the primary UI. Legacy review.html is no longer generated.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import lifecycle

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
LIFECYCLE = lifecycle.DATA


def merge_payload() -> dict:
    inventory_path = OUT / "inventory.json"
    taxonomy_path = OUT / "functional-groups.json"
    if not inventory_path.is_file() or not taxonomy_path.is_file():
        raise FileNotFoundError("run inventory.py then classify.py first")

    inventory = json.loads(inventory_path.read_text())
    taxonomy = json.loads(taxonomy_path.read_text())
    inventory["functional_groups"] = taxonomy
    # Lifecycle kind (scaffold / knowledge / taste); `unknown` when data/lifecycle.json has no entry.
    inventory["lifecycle_not_present"] = lifecycle.annotate(
        inventory["skills"], lifecycle.load(LIFECYCLE)
    )
    inventory["lifecycle_kinds"] = lifecycle.LABELS

    overrides = {
        "conversation": {
            "scope": "global",
            "reason": "Convenção transversal de conversa; candidata ao núcleo pequeno.",
        },
        "decide": {
            "scope": "global",
            "reason": "Roteador pequeno de decisões; especialistas ficam sob demanda.",
        },
        "code": {
            "scope": "global",
            "reason": "Entrada fina para convenções de código e encaminhamento ao processo do projeto.",
        },
        "design": {
            "scope": "global",
            "reason": "Entrada fina para escolher o método visual adequado, sem carregar todos os pacotes.",
        },
        "sentry": {
            "scope": "on-demand",
            "reason": "A integração pode atender mais de um projeto; credenciais e contexto dependem do alvo.",
        },
        "sdlc-review": {
            "scope": "project",
            "reason": "Fluxo de handoff e revisão específico dos projetos que adotarem esse SDLC.",
        },
        "todo-create": {
            "scope": "project",
            "reason": "Depende de adotar o sistema de tarefas em arquivos no projeto.",
        },
        "todo-resolve": {
            "scope": "project",
            "reason": "Depende do sistema de tarefas e suas regras locais.",
        },
        "todo-triage": {
            "scope": "project",
            "reason": "Triagem do sistema de tarefas habilitado no projeto.",
        },
        "needs-a-look": {
            "scope": "on-demand",
            "reason": "Consulta administrativa de execuções Ana, não rotina de qualquer repositório.",
        },
    }
    for s in inventory["skills"]:
        gid = taxonomy["by_name"][s["name"]]
        if gid in {"conversation", "sessions"} and s["name"] not in overrides:
            overrides[s["name"]] = {
                "scope": "on-demand",
                "reason": (
                    "Auxiliar transversal; habilitar quando a tarefa ou a superfície precisar, "
                    "sem presumir núcleo sempre exposto."
                ),
            }
    for name in ["agent-inbox", "inbox", "agent-registry"]:
        overrides[name] = {
            "scope": "global",
            "reason": "Parte da coordenação transversal existente, respeitando suporte e canal do agente.",
        }
    inventory["scope_overrides"] = overrides
    inventory["export_disclaimer"] = (
        "Exportar ou copiar o resumo NÃO autoriza uninstall. É só feedback humano. "
        "Ações reais passam por actions.py com --apply e um alvo nomeado."
    )
    return inventory


def main() -> int:
    try:
        inventory = merge_payload()
    except (FileNotFoundError, lifecycle.LifecycleError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    taxonomy = inventory["functional_groups"]
    overrides = inventory["scope_overrides"]
    all_names = [n for g in taxonomy["groups"] for n in g["skills"]]
    if len(all_names) != len(set(all_names)) or set(all_names) != {s["name"] for s in inventory["skills"]}:
        print("error: taxonomy/inventory name mismatch after classify", file=sys.stderr)
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    payload_path = OUT / "app-data.json"
    payload_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2))

    by_name = {s["name"]: s for s in inventory["skills"]}
    lines = [
        "# Skills globais por funcionalidade",
        "",
        f"Coleta: {inventory['created_at']}",
        "",
        f"{len(inventory['skills'])} nomes, {len(taxonomy['groups'])} funcionalidades propostas. "
        "Nenhuma instalação modificada. Export ≠ autorização de uninstall.",
        "",
        "## Escopo da coleta",
        "",
        inventory["scope"],
        "",
    ]
    for g in taxonomy["groups"]:
        lines += [
            f"## {g['title']} ({len(g['skills'])})",
            "",
            f"**Sugestão de destino:** {taxonomy['scope_labels'][g['scope_proposal']]}. {g['reason']}",
            "",
        ]
        for name in sorted(g["skills"], key=str.casefold):
            s = by_name[name]
            sc = overrides.get(name, {}).get("scope", g["scope_proposal"])
            kind = s["lifecycle"]["kind"]
            kind_note = f" Ciclo de vida: **{kind}**." if kind != lifecycle.UNKNOWN else ""
            lines += [
                f"- **`{name}`** — proposta: **{taxonomy['scope_labels'][sc]}**.{kind_note} "
                f"{s['description'] or 'Sem descrição legível; conferir o arquivo original.'}"
            ]
        lines += [""]
    (OUT / "skills-agrupadas.md").write_text("\n".join(lines))

    # Drop legacy monolithic HTML if present (React app is primary).
    for legacy in ("review.html", "check.js"):
        p = OUT / legacy
        if p.is_file():
            p.unlink()

    scope_proposals = Counter(
        overrides.get(s["name"], {}).get(
            "scope",
            next(g["scope_proposal"] for g in taxonomy["groups"] if g["id"] == taxonomy["by_name"][s["name"]]),
        )
        for s in inventory["skills"]
    )
    print(
        json.dumps(
            {
                "skills": len(all_names),
                "groups": len(taxonomy["groups"]),
                "app_data": str(payload_path),
                "scope_proposals": dict(scope_proposals),
                "lifecycle": dict(Counter(s["lifecycle"]["kind"] for s in inventory["skills"])),
                "lifecycle_not_present": inventory["lifecycle_not_present"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
