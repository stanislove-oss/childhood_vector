"""Очередь сверки московского каталога. Запускается через python -m scripts.review_venues."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
import sys

import httpx
from pydantic import ValidationError

from vector.catalog import DATA, duplicate_review_ids, reviewed_records, venue_hold_path, venue_is_held
from vector.filters import moscow_now, review_record_problem
from vector.schema import Card


class PageText(HTMLParser):
    """Текст страницы без скриптов, стилей и зачёркнутых фрагментов."""
    ignored = {"script", "style", "s", "del", "strike", "template"}

    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.ignored:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in self.ignored:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def source_problems(card: Card, client: httpx.Client, pages: dict) -> list[str]:
    problems = []
    for field in ("source_url", "terms_url"):
        url = getattr(card, field)
        if url not in pages:
            try:
                response = client.get(url)
                response.raise_for_status()
                parser = PageText()
                parser.feed(response.text)
                pages[url] = (normalize(" ".join(parser.parts)), None)
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                pages[url] = ("", f"источник недоступен ({exc})")
        page, error = pages[url]
        if error:
            problems.append(f"{field} — {error}")
            continue
        fragments = card.source_checks.get(field, [])
        if not fragments:
            problems.append(f"{field} — нужны контрольные фрагменты страницы")
        if field == "source_url":
            for alert in card.source_alerts:
                if normalize(alert) and normalize(alert) in page:
                    problems.append(f"{field} — организатор опубликовал «{alert}»")
        for fragment in fragments:
            if not normalize(fragment) or normalize(fragment) not in page:
                problems.append(f"{field} — проверьте фрагмент «{fragment}»")
    return problems


def report(records: list, now: datetime, client: httpx.Client | None = None, hold: bool = False) -> int:
    duplicates = duplicate_review_ids(records)
    pages = {}
    attention = False
    for record in records:
        try:
            card = Card.model_validate(record)
        except ValidationError as exc:
            key = record.get("id", "?") if isinstance(record, dict) else "?"
            print(f"{key} — некорректная запись: {exc.errors()[0]['msg']}")
            attention = True
            continue
        if card.id in duplicates or card.is_demo or card.kind == "home":
            print(f"{card.id} — конфликт ID или неподходящий тип записи")
            attention = True
            continue
        problem = review_record_problem(card, now)
        messages = []
        if problem:
            messages.append(problem)
            if problem not in {"снято с публикации", "сеанс начался"}:
                attention = True
        else:
            until = date.fromisoformat(card.valid_until)
            if card.event_date and card.event_date > until:
                messages.append("срок сверки не покрывает дату сеанса")
                attention = True
            if until <= now.date() + timedelta(days=2):
                messages.append(f"пора перепроверить, срок до {until}")
                attention = True
            if client is not None:
                issues = source_problems(card, client, pages)
                messages.extend(issues)
                if issues:
                    attention = True
                    if hold:
                        path = venue_hold_path(card.id)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(card.id + "\n", encoding="utf-8")
        if venue_is_held(card.id):
            messages.append("показ заблокирован до решения редактора")
            attention = True
        print(f"{card.id} — " + "; ".join(messages or [f"проверено до {card.valid_until}"]))
        if messages and card.source_url:
            print(f"  {card.source_url}  {card.terms_url or ''}")
    return int(attention)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DATA / "reviewed_venues.json")
    parser.add_argument("--check-sources", action="store_true", help="проверить страницы организаторов и контрольные фрагменты")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--hold-on-error", action="store_true", help="проверить источники и снять сомнительные карточки с показа")
    actions.add_argument("--release", metavar="ID", help="снять блокировку источника после ручной сверки карточки")
    args = parser.parse_args(argv)
    try:
        records = reviewed_records(args.catalog)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"Невозможно прочитать каталог: {exc}", file=sys.stderr)
        return 2
    if args.release:
        if args.check_sources:
            parser.error("--release запускается отдельно от проверки источников")
        if not any(isinstance(r, dict) and r.get("id") == args.release for r in records):
            parser.error("ID отсутствует в каталоге")
        venue_hold_path(args.release).unlink(missing_ok=True)
        print(f"{args.release} — блокировка источника снята, действуют обычные фильтры")
        return 0
    if args.check_sources or args.hold_on_error:
        with httpx.Client(timeout=8, follow_redirects=True, headers={"User-Agent": "ChildhoodVector-Review/1.0"}) as client:
            return report(records, moscow_now(), client, hold=args.hold_on_error)
    return report(records, moscow_now())


if __name__ == "__main__":
    sys.exit(main())
