"""CLI entrypoint for the LendR Python worker agent."""

import argparse
import asyncio
import os
import sys

from agent import run_worker_agent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LendR Distributed Compute Worker Agent")
    parser.add_argument(
        "--email",
        default=os.getenv("LENDR_EMAIL", "worker@lendr.dev"),
        help="Account email to authenticate the worker node",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("LENDR_PASSWORD", "LendrDemo123!"),
        help="Account password (auto-registers in dev if user does not exist)",
    )
    parser.add_argument("--worker-name", default=None, help="Device name shown in dashboard")
    parser.add_argument("--api-url", default=None, help="Coordinator HTTP base URL")
    parser.add_argument("--ws-url", default=None, help="Coordinator WebSocket base URL")
    parser.add_argument(
        "--max-cpu", type=int, default=None,
        help="Max CPU percent guardrail (overrides dashboard Settings when given)",
    )
    parser.add_argument(
        "--max-ram", type=int, default=None,
        help="Max RAM percent guardrail (overrides dashboard Settings when given)",
    )
    parser.add_argument("--heartbeat", type=int, default=None, help="Heartbeat interval seconds")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        asyncio.run(
            run_worker_agent(
                email=args.email,
                password=args.password,
                worker_name=args.worker_name,
                api_url=args.api_url,
                ws_url=args.ws_url,
                max_cpu_percent=args.max_cpu,
                max_ram_percent=args.max_ram,
                heartbeat_interval=args.heartbeat,
            )
        )
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

