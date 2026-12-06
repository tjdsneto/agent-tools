#!/usr/bin/env python3
"""Build the static review UI under out/. Proposals only — no install changes."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"


def main() -> int:
    inventory_path = OUT / "inventory.json"
    taxonomy_path = OUT / "functional-groups.json"
    if not inventory_path.is_file() or not taxonomy_path.is_file():
        print("error: run inventory.py then classify.py first", file=sys.stderr)
        return 1

    inventory = json.loads(inventory_path.read_text())
    taxonomy = json.loads(taxonomy_path.read_text())
    inventory["functional_groups"] = taxonomy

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

    style_match = re.search(r"<style>(.*?)</style>", (ROOT / "template.html").read_text(), re.S)
    assert style_match is not None
    style = style_match.group(1)
    data = (
        json.dumps(inventory, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    html = (
        (ROOT / "template-grouped.html")
        .read_text()
        .replace("__BASE_STYLE__", style)
        .replace("__INVENTORY__", data)
    )
    # Point browser storage at the permanent manager keys.
    html = html.replace("global-skills-review-v1", "skill-manager-value-v1")
    html = html.replace("global-skills-functional-review-v2", "skill-manager-meta-v2")
    # Stronger export disclaimer in the export section.
    html = html.replace(
        "Nenhuma remoção será executada.",
        "Exportar o resumo não autoriza uninstall. Nenhuma remoção será executada por esta página.",
    )
    if len(html.encode()) >= 2 * 1024 * 1024:
        print("error: review.html would exceed 2 MiB", file=sys.stderr)
        return 1

    all_names = [n for g in taxonomy["groups"] for n in g["skills"]]
    if len(all_names) != len(set(all_names)) or set(all_names) != {s["name"] for s in inventory["skills"]}:
        print("error: taxonomy/inventory name mismatch after classify", file=sys.stderr)
        return 1

    (OUT / "review.html").write_text(html)
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if scripts:
        (OUT / "check.js").write_text(scripts[0])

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
            lines += [
                f"- **`{name}`** — proposta: **{taxonomy['scope_labels'][sc]}**. "
                f"{s['description'] or 'Sem descrição legível; conferir o arquivo original.'}"
            ]
        lines += [""]
    (OUT / "skills-agrupadas.md").write_text("\n".join(lines))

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
                "html_bytes": len(html.encode()),
                "out": str(OUT / "review.html"),
                "scope_proposals": dict(scope_proposals),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
