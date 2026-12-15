"""LendR worker agent.

Usage:
    python main.py --key <connect key from My Machines> [--api-url http://localhost:8000]

The worker only runs LendR's built-in workloads (maths, image batches, video
encoding, Blender rendering, transcription, ML training). Tasks carry parameters,
never code or commands. Blender and FFmpeg run in the LendR runner container when
Docker is available (LENDR_SANDBOX=auto|docker|native).
"""

import argparse
import asyncio
import os
import sys

from agent import run_worker_agent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LendR worker agent")
    parser.add_argument(
        "--key",
        default=os.getenv("LENDR_CONNECT_KEY", ""),
        help="Connect key shown when you add a machine in My Machines (or LENDR_CONNECT_KEY)",
    )
    parser.add_argument("--api-url", default=None, help="Coordinator URL (default LENDR_API_URL)")
    parser.add_argument("--ws-url", default=None, help="WebSocket URL (default derived from --api-url)")
    parser.add_argument("--max-cpu", type=int, default=None, help="Override max CPU %% before declining tasks")
    parser.add_argument("--max-ram", type=int, default=None, help="Override max RAM %% before declining tasks")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.key.strip():
        print(
            "[LendR] No connect key. In the dashboard open My Machines -> Add machine, "
            "copy the key, then run:  python main.py --key <key>\n"
            "        (Docker: set LENDR_CONNECT_KEY in .env and run `docker compose up -d worker`.)",
            flush=True,
        )
        return 0
    try:
        return asyncio.run(
            run_worker_agent(
                connect_key=args.key,
                api_url=args.api_url,
                ws_url=args.ws_url,
                max_cpu_percent=args.max_cpu,
                max_ram_percent=args.max_ram,
            )
        )
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
