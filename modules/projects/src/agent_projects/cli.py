"""agt projects — list, show, add, change and seed the project registry."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from agent_projects import seed as seed_mod
from agent_projects.home import store_path
from agent_projects.lookup import project_for_cwd
from agent_projects.store import (
	RegistryError,
	add_project,
	change_project,
	load,
	resolve_project,
	save,
)


def _print_project(project: dict, *, json_mode: bool = False) -> None:
	if json_mode:
		print(json.dumps(project, indent=2, ensure_ascii=False))
		return
	icon = project.get("icon") or "-"
	colour = project.get("colour") or "-"
	roots = ", ".join(project.get("roots") or [])
	print(f"{project['code']}  {project['name']}")
	print(f"  roots:  {roots}")
	print(f"  icon:   {icon}")
	print(f"  colour: {colour}")


def cmd_list(args: argparse.Namespace) -> int:
	data = load()
	projects = data.get("projects") or []
	if args.json:
		print(json.dumps(projects, indent=2, ensure_ascii=False))
		return 0
	if not projects:
		print(f"projects: empty registry at {store_path()}")
		return 0
	for project in sorted(projects, key=lambda p: str(p.get("code") or "")):
		icon = f"  {project['icon']}" if project.get("icon") else ""
		print(f"{project['code']}\t{project['name']}{icon}")
		for root in project.get("roots") or []:
			print(f"\t{root}")
	return 0


def cmd_show(args: argparse.Namespace) -> int:
	data = load()
	try:
		project = resolve_project(data, args.key)
	except RegistryError as exc:
		print(f"projects: {exc}", file=sys.stderr)
		return 1
	_print_project(project, json_mode=args.json)
	return 0


def cmd_add(args: argparse.Namespace) -> int:
	data = load()
	try:
		entry = add_project(
			data,
			name=args.name,
			code=args.code,
			roots=list(args.root),
			icon=args.icon,
			colour=args.colour,
		)
		save(data)
	except RegistryError as exc:
		print(f"projects: {exc}", file=sys.stderr)
		return 1
	print(f"added {entry['code']} ({entry['name']})")
	return 0


def cmd_change(args: argparse.Namespace) -> int:
	data = load()
	try:
		entry = change_project(
			data,
			args.key,
			name=args.name,
			code=args.code,
			add_roots=list(args.add_root or []),
			remove_roots=list(args.remove_root or []),
			icon=args.icon,
			clear_icon=args.clear_icon,
			colour=args.colour,
			clear_colour=args.clear_colour,
		)
		save(data)
	except RegistryError as exc:
		print(f"projects: {exc}", file=sys.stderr)
		return 1
	print(f"updated {entry['code']} ({entry['name']})")
	return 0


def cmd_lookup(args: argparse.Namespace) -> int:
	data = load()
	project = project_for_cwd(args.cwd, data)
	if project is None:
		if args.json:
			print("null")
		else:
			print("projects: no project for that path", file=sys.stderr)
		return 1
	_print_project(project, json_mode=args.json)
	return 0


def cmd_seed(args: argparse.Namespace) -> int:
	ana = Path(args.ana_registry).expanduser() if args.ana_registry else seed_mod.DEFAULT_ANA_REGISTRY
	data = load()
	proposals = seed_mod.propose(
		ana_registry=ana,
		inbox_dsn=args.inbox_dsn,
		existing=data,
	)
	if args.json:
		print(json.dumps(proposals, indent=2, ensure_ascii=False))
	else:
		if not proposals:
			print("projects seed: nothing new to add")
		else:
			print("projects seed: proposed entries")
			for row in proposals:
				sources = ",".join(row.get("sources") or [])
				print(f"  {row['code']}\t{row['name']}\t{row['roots'][0]}\t({sources})")
	if not args.apply:
		if proposals and not args.json:
			print("Dry run only. Pass --apply to write them.")
		return 0
	if not proposals:
		return 0
	try:
		seed_mod.apply_proposals(proposals, existing=data)
	except RegistryError as exc:
		print(f"projects: {exc}", file=sys.stderr)
		return 1
	print(f"projects seed: wrote {len(proposals)} project(s) to {store_path()}")
	return 0


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="agt projects",
		description="agent-tools project registry: short codes, roots, icons.",
	)
	sub = parser.add_subparsers(dest="command", required=True)

	p_list = sub.add_parser("list", help="List registered projects")
	p_list.add_argument("--json", action="store_true")
	p_list.set_defaults(func=cmd_list)

	p_show = sub.add_parser("show", help="Show one project by code or name")
	p_show.add_argument("key")
	p_show.add_argument("--json", action="store_true")
	p_show.set_defaults(func=cmd_show)

	p_add = sub.add_parser("add", help="Add a project")
	p_add.add_argument("--name", required=True)
	p_add.add_argument("--code", required=True, help="2 or 3 lowercase letters; x is reserved")
	p_add.add_argument("--root", action="append", required=True, help="Repeatable root path")
	p_add.add_argument("--icon", default=None, help="Emoji or image path")
	p_add.add_argument("--colour", default=None)
	p_add.set_defaults(func=cmd_add)

	p_change = sub.add_parser("change", help="Change a project")
	p_change.add_argument("key", help="Current code or name")
	p_change.add_argument("--name")
	p_change.add_argument("--code", help="New short code")
	p_change.add_argument("--add-root", action="append", default=[])
	p_change.add_argument("--remove-root", action="append", default=[])
	p_change.add_argument("--icon")
	p_change.add_argument("--clear-icon", action="store_true")
	p_change.add_argument("--colour")
	p_change.add_argument("--clear-colour", action="store_true")
	p_change.set_defaults(func=cmd_change)

	p_lookup = sub.add_parser("lookup", help="Map a cwd to its project")
	p_lookup.add_argument("cwd")
	p_lookup.add_argument("--json", action="store_true")
	p_lookup.set_defaults(func=cmd_lookup)

	p_seed = sub.add_parser("seed", help="Propose projects from ana + inbox")
	p_seed.add_argument("--apply", action="store_true", help="Write the proposals")
	p_seed.add_argument(
		"--ana-registry",
		default=None,
		help=f"ana registry.json (default: {seed_mod.DEFAULT_ANA_REGISTRY})",
	)
	p_seed.add_argument("--inbox-dsn", default=None, help="Override AGENT_INBOX_DSN")
	p_seed.add_argument("--json", action="store_true")
	p_seed.set_defaults(func=cmd_seed)

	return parser


def main(argv: list[str] | None = None) -> int:
	parser = build_parser()
	args = parser.parse_args(argv)
	return args.func(args)


if __name__ == "__main__":
	sys.exit(main())
