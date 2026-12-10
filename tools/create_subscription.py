"""Управление веб-подписками TradeSphere.

Примеры:
    python tools/create_subscription.py --email user@mail.ru --plan pro --days 30
    python tools/create_subscription.py --requests
    python tools/create_subscription.py --issue-request 1
    python tools/create_subscription.py --list
    python tools/create_subscription.py --revoke 2
    python tools/create_subscription.py --extend 2 --days 30
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, OSError):
    pass

import subscriptions as subs


def _print_sub(sub: dict) -> None:
    status = "ACTIVE" if sub.get("active") else "INACTIVE"
    print(
        f"#{sub['id']}  {sub['plan_name']:<7}  {sub['email'] or '-':<28}  "
        f"until {sub['expires_at_iso'][:10]}  "
        f"{sub['days_left']} d  {status}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="TradeSphere subscriptions")
    parser.add_argument("--email", default="", help="email клиента")
    parser.add_argument(
        "--plan", choices=sorted(subs.PLANS), default="pro", help="тариф"
    )
    parser.add_argument("--days", type=int, default=None, help="срок в днях")
    parser.add_argument("--note", default="", help="комментарий")
    parser.add_argument("--list", action="store_true", help="все подписки")
    parser.add_argument("--requests", action="store_true", help="заявки с сайта")
    parser.add_argument(
        "--issue-request", type=int, default=None, metavar="ID",
        help="выдать ключ по заявке",
    )
    parser.add_argument("--revoke", type=int, default=None, metavar="ID")
    parser.add_argument("--extend", type=int, default=None, metavar="ID")
    args = parser.parse_args()

    subs.init_subscriptions_db()

    if args.list:
        items = subs.list_subscriptions()
        if not items:
            print("Подписок нет.")
            return
        for item in items:
            _print_sub(item)
        return

    if args.requests:
        items = subs.list_requests()
        if not items:
            print("Заявок нет.")
            return
        for item in items:
            print(
                f"#{item['id']}  {item['created_at']}  {item['plan']:<7}  "
                f"{item['email']:<28}  {item['status']}"
            )
            if item.get("note"):
                print(f"    note: {item['note']}")
        return

    if args.issue_request is not None:
        key, sub = subs.issue_request(args.issue_request, days=args.days)
        print(f"Ключ: {key}")
        print("Сохраните его — повторно он не показывается.")
        _print_sub(sub)
        return

    if args.revoke is not None:
        if subs.revoke_subscription(args.revoke):
            print(f"Подписка #{args.revoke} отозвана.")
        else:
            print(f"Подписка #{args.revoke} не найдена.")
        return

    if args.extend is not None:
        if args.days is None:
            parser.error("для --extend укажите --days")
        sub = subs.extend_subscription(args.extend, args.days)
        if sub is None:
            print(f"Подписка #{args.extend} не найдена.")
        else:
            print(f"Подписка #{args.extend} продлена.")
            _print_sub(sub)
        return

    key, sub = subs.create_subscription(
        args.email, args.plan, days=args.days, note=args.note
    )
    print(f"Ключ: {key}")
    print("Сохраните его — повторно он не показывается.")
    _print_sub(sub)


if __name__ == "__main__":
    main()
