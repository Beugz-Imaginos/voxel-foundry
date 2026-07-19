"""Offline administration commands for the persistent shared world."""

import argparse
import json
import os
import random
import sys

from server.config import WORLD_DB_PATH, WORLD_SEED
from server.storage import WorldStorage, reset_database


def _server_running():
    pid_path = os.path.join(os.path.dirname(WORLD_DB_PATH), "server.pid")
    if not os.path.exists(pid_path):
        return False
    try:
        with open(pid_path, encoding="ascii") as handle:
            pid = int(handle.read().strip())
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        try:
            os.remove(pid_path)
        except FileNotFoundError:
            pass
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description="Voxel Foundry world administration")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="show persistent world statistics")
    snapshot = sub.add_parser("snapshot", help="create a consistent database snapshot")
    snapshot.add_argument("--label", default="manual")
    reset = sub.add_parser("reset", help="archive then reset the world (server stopped)")
    reset.add_argument("--seed", type=int)
    args = parser.parse_args(argv)

    if args.command == "status":
        storage = WorldStorage(WORLD_DB_PATH)
        try:
            print(json.dumps(storage.stats(), indent=2, ensure_ascii=False))
        finally:
            storage.close()
        return 0

    if args.command == "snapshot":
        storage = WorldStorage(WORLD_DB_PATH)
        try:
            print(storage.snapshot(args.label))
        finally:
            storage.close()
        return 0

    if _server_running():
        print("Le serveur doit être arrêté avant un reset.", file=sys.stderr)
        return 2
    seed = args.seed if args.seed is not None else random.SystemRandom().randint(1, 2**31 - 1)
    snapshot_path = reset_database(WORLD_DB_PATH, seed)
    print(json.dumps({"seed": seed, "snapshot": snapshot_path}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
