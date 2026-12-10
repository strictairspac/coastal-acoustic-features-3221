"""展映统计子域的命令行入口，可独立运行，不影响主声档服务。

示例：
  python3 -m app.screening.cli seed --db /tmp/screening.sqlite3
  python3 -m app.screening.cli report --db /tmp/screening.sqlite3
  python3 -m app.screening.cli register --db ... --actor east --key k1 \
      --body examples/screening/register.json
  python3 -m app.screening.cli complete --db ... --actor west --key k2 \
      --body examples/screening/complete.json
  python3 -m app.screening.cli weekend
"""

import argparse
import sys
import tempfile
from pathlib import Path

from app.errors import BusinessError
from app.jsoncodec import MAX_BODY, dump, load, object_value
from app.screening.decision import recommend
from app.screening.demo import WEEKEND_OBSERVED, seed_friday
from app.screening.ledger import ScreeningLedger
from app.screening.store import ScreeningStore


def _read_body(path):
    if path == "-":
        raw = sys.stdin.buffer.read(MAX_BODY + 1)
    else:
        raw = Path(path).read_bytes()
    return object_value(load(raw))


def _actor(value):
    if value not in ("east", "west"):
        raise BusinessError("actor must be 'east' or 'west' (the hall account)")
    return value


def build_parser():
    parser = argparse.ArgumentParser(prog="app.screening")
    parser.add_argument("--db", default=None,
                        help="SQLite 文件路径；缺省使用临时库（seed 后即弃）")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed", help="写入周五五版演示数据")
    sub.add_parser("report", help="输出各版实际完播率与固定权重换版变化")
    sub.add_parser("weekend", help="输出周末特殊排期的续排意见")

    for name in ("register", "complete"):
        item = sub.add_parser(name)
        item.add_argument("--actor", required=True, choices=("east", "west"))
        item.add_argument("--key", required=True, help="幂等键，断线重试复用同一键")
        item.add_argument("--body", required=True, help="JSON 文件，- 表示标准输入")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "weekend":
            print(dump(recommend(WEEKEND_OBSERVED)))
            return 0

        if args.db is None:
            if args.command != "seed":
                raise BusinessError("--db is required unless seeding a temporary database")
            temporary = tempfile.TemporaryDirectory(prefix="screening-")
            db_path = Path(temporary.name) / "screening.sqlite3"
        else:
            db_path = Path(args.db)
        ledger = ScreeningLedger(ScreeningStore(db_path))

        if args.command == "seed":
            seed_friday(ledger)
            print(dump({"seeded": True, "db": str(db_path),
                        "report": ledger.report()}))
        elif args.command == "report":
            print(dump({"db": str(db_path), "versions": ledger.report()}))
        elif args.command in ("register", "complete"):
            payload = _read_body(args.body)
            actor = _actor(args.actor)
            action = ledger.register if args.command == "register" else ledger.complete
            print(dump(action(actor, payload, args.key)))
    except BusinessError as error:
        print(dump(error.body()), file=sys.stderr)
        return 2
    except (ValueError, OSError) as error:
        print(dump({"error": "configuration", "message": str(error)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
