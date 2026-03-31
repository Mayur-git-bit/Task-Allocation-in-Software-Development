from __future__ import annotations

import argparse
import json

from .engine import run_optimizer


def main() -> None:
    parser = argparse.ArgumentParser(description="Task allocation optimizer")
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument("--population", type=int, default=50)
    parser.add_argument("--generations", type=int, default=100)
    parser.add_argument("--mutation", type=float, default=0.10)
    parser.add_argument("--mc-runs", type=int, default=50)
    parser.add_argument("--seed", type=int, default=None)

    args = parser.parse_args()

    result = run_optimizer(
        db_path=args.db,
        population_size=args.population,
        generations=args.generations,
        mutation_rate=args.mutation,
        mc_runs=args.mc_runs,
        seed=args.seed,
    )

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
