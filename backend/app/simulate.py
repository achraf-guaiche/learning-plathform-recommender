"""Create or delete simulated learners: python -m app.simulate --help"""

import argparse
import sys
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from datetime import time as day_time

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.services import simulator


def _between(low: int, high: int) -> Callable[[str], int]:
    def parse(text: str) -> int:
        value = int(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return value

    return parse


def _past_day(text: str) -> date:
    day = date.fromisoformat(text)
    if day > datetime.now(UTC).date():
        raise argparse.ArgumentTypeError("must not be in the future")
    return day


def parse(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="simulate", description="Create simulated learners, replacing the previous ones."
    )
    parser.add_argument("--learners", type=_between(1, 10_000), default=300)
    parser.add_argument("--days", type=_between(7, 365), default=60, help="length of the history")
    parser.add_argument("--seed", type=_between(0, 2**31), default=1)
    parser.add_argument(
        "--end",
        type=_past_day,
        default=datetime.now(UTC).date(),
        metavar="YYYY-MM-DD",
        help="the history stops before this day (default: today)",
    )
    parser.add_argument("--delete", action="store_true", help="only delete the simulated learners")
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> None:
    options = parse(arguments)
    if options.delete:
        with Session(get_engine()) as db:
            print(f"{simulator.remove(db)} simulated learners deleted, with all their activity")
        return
    if get_settings().environment == "production":
        sys.exit("Refused: simulated learners must not mix with real ones in production.")
    started = time.monotonic()
    with Session(get_engine()) as db:
        try:
            summary = simulator.generate(
                db,
                learners=options.learners,
                days=options.days,
                seed=options.seed,
                end=datetime.combine(options.end, day_time(), UTC),
            )
        except simulator.NoContent:
            sys.exit("No published content with a topic. Run scripts/demo-catalog.sh first.")
    print(
        f"{summary.learners} simulated learners and {summary.events} events "
        f"in {time.monotonic() - started:.1f} s "
        f"(seed {options.seed}, {options.days} days before {options.end})"
    )


if __name__ == "__main__":
    main()
