"""CLI for headless use of the same production pipeline."""
import argparse
import asyncio
from pathlib import Path
from .credits import Ledger
from .mcp_client import connect
from .mix import load_assets
from .produce import acquire, read_plan, render_plan


def main():
    parser = argparse.ArgumentParser(description="Produce a GameBlamer audio drama")
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, default=Path("cache/pilot"))
    parser.add_argument("--budget", default="3000")
    parser.add_argument("--local-assets", type=Path)
    args = parser.parse_args()
    plan = read_plan(args.plan)
    if args.local_assets:
        assets = {k: str(v) for k, v in load_assets(args.local_assets).items()}
    else:
        async def run():
            with Ledger(args.cache, args.budget) as ledger:
                async with connect() as provider:
                    return await acquire(plan, ledger, provider,
                                         approve=lambda amount: input(
                                             f"{amount:.3f} Credits freigeben? [j/N] ").strip().lower() == "j")
        assets = asyncio.run(run())
    render_plan(plan, assets, args.output)


if __name__ == "__main__":
    main()
