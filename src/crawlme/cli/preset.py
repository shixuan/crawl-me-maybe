"""Manage named crawl presets without loading a crawl pipeline."""

import argparse
import json

from crawlme.config import Settings, presets


async def cmd_preset(args: argparse.Namespace) -> None:
    try:
        if args.action == "list":
            print("\n".join(presets.names()) or "No presets yet.")
        elif args.action == "show":
            print(json.dumps(presets.load(args.name), ensure_ascii=False, indent=2))
        elif args.action == "save":
            from crawlme.checkpoint import load_settings

            settings = await load_settings(args.result_dir or Settings().result_dir, args.from_task)
            path = presets.save(args.name, settings)
            print(f"Saved preset {args.name} to {path}")
        elif args.action == "delete":
            presets.delete(args.name)
            print(f"Deleted preset {args.name}")
    except OSError as exc:
        raise ValueError(f"Cannot {args.action} preset: {exc}") from exc
