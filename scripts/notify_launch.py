"""Разовое письмо о запуске для списка ожидания."""

import argparse
import sys

from app import db, mail


def counts(transport):
    with db.conn() as c:
        return c.execute("""
            SELECT count(*) FILTER (WHERE n.waitlist_id IS NULL) AS pending,
                   count(n.sent_at) AS accepted,
                   count(n.waitlist_id)-count(n.sent_at) AS uncertain
            FROM waitlist w LEFT JOIN waitlist_notifications n
              ON n.waitlist_id=w.id AND n.transport=%s
            WHERE w.consent_at IS NOT NULL""", (transport,)).fetchone()


def claim(transport):
    # Резервируем до SMTP. Сбой после приёма письма сервером не должен привести к дублю.
    with db.conn() as c:
        row = c.execute("""
            SELECT id,email FROM waitlist w WHERE consent_at IS NOT NULL AND NOT EXISTS (
                SELECT FROM waitlist_notifications WHERE waitlist_id=w.id AND transport=%s
            ) ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED""", (transport,)).fetchone()
        if row and c.execute("""
            INSERT INTO waitlist_notifications(waitlist_id,transport)
            VALUES (%s,%s) ON CONFLICT DO NOTHING""", (row["id"], transport)).rowcount:
            return row


def notify(limit):
    transport = mail.mode()
    if transport == "off":
        raise ValueError("Почта отключена")
    mail.validate()
    url = mail.launch_url()
    for _ in range(limit):
        row = claim(transport)
        if not row:
            break
        try:
            mail.send_launch(row["email"], url)
        except (OSError, ValueError) as exc:
            print(f'Заявка {row["id"]}, {type(exc).__name__}. Проверьте статус у провайдера.',
                  file=sys.stderr)
            return False
        with db.conn() as c:
            c.execute("""UPDATE waitlist_notifications SET sent_at=now()
                         WHERE waitlist_id=%s AND transport=%s""", (row["id"], transport))
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--send", action="store_true", help="отправить письма")
    parser.add_argument("--limit", type=int, default=10, help="размер партии, от 1 до 100")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("Укажите от 1 до 100 писем")
    db.init()
    try:
        ok = not args.send or notify(args.limit)
        transport = mail.mode()
        stats = counts("unisender" if transport == "off" else transport)
        print(f'Почта — {transport}. Ожидают — {stats["pending"]}. '
              f'Принято SMTP — {stats["accepted"]}. Требуют проверки — {stats["uncertain"]}.')
        return 0 if ok else 1
    except ValueError as exc:
        parser.error(str(exc))
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
