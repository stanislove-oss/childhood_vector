"""Письма семейного аккаунта и уведомление о запуске."""

import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formataddr, formatdate, make_msgid
from html import escape
from urllib.parse import urlsplit

from pydantic import EmailStr, TypeAdapter

CODE_MINUTES = 10
HOSTS = {"smtp.go1.unisender.ru", "smtp.go2.unisender.ru"}


def mode() -> str:
    value = os.getenv("MAIL_MODE", "off").strip().lower()
    if value not in {"off", "mailpit", "unisender"}:
        raise ValueError("MAIL_MODE должен быть off, mailpit или unisender")
    return value


def validate():
    if mode() == "unisender":
        if os.getenv("SMTP_HOST") not in HOSTS:
            raise ValueError("Проверьте SMTP_HOST для Unisender Go")
        if not all(os.getenv(key, "").strip() for key in ("SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM")):
            raise ValueError("Для Unisender Go нужны SMTP_USER, SMTP_PASSWORD и MAIL_FROM")
        try:
            sender = os.environ["MAIL_FROM"]
            if TypeAdapter(EmailStr).validate_python(sender) != sender or not sender.isascii():
                raise ValueError
        except ValueError:
            raise ValueError("В MAIL_FROM нужен адрес отправителя без имени") from None


def launch_url() -> str:
    url = os.getenv("LAUNCH_URL", "").strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Для уведомления о запуске укажите публичный HTTPS-адрес в LAUNCH_URL")
    return url


def message(email: str, subject: str, lead: str, note: str, *, code="", url="") -> EmailMessage:
    sender = os.environ["MAIL_FROM"] if mode() == "unisender" else "test@vector.invalid"
    msg = EmailMessage(policy=SMTP.clone(max_line_length=998))
    msg["From"] = formataddr(("Вектор детства", sender))
    msg["To"] = email
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg["X-UNISENDER-GO"] = json.dumps(
        {"global_language": "ru", "track_links": 0, "track_read": 0, "skip_unsubscribe": 0}
    )
    msg.set_content(f"{lead}\n\n{code or url}\n\n{note}\n\nВектор детства")
    action = (
        f'<strong style="font-size:30px;letter-spacing:4px">{escape(code)}</strong>'
        if code else
        f'<a style="background:#ffdf89;color:#44200c;padding:12px 22px;border-radius:24px" '
        f'href="{escape(url)}">Открыть приложение</a>'
    )
    msg.add_alternative(
        '<html lang="ru"><body style="background:#fff5ec;color:#44200c;font:16px/1.5 Arial,sans-serif">'
        '<div style="max-width:510px;margin:auto;padding:24px"><strong>Вектор детства</strong>'
        f'<h2>{escape(subject)}</h2><p>{escape(lead)}</p><p style="margin:28px 0">{action}</p>'
        f'<p style="color:#705446">{escape(note)}</p></div></body></html>',
        subtype="html",
    )
    return msg


def deliver(msg: EmailMessage):
    transport = mode()
    if transport == "mailpit":
        # Фиксированный изолированный ящик локального Compose, без учётных данных.
        with smtplib.SMTP("mailpit", 1025, timeout=8) as smtp:
            smtp.send_message(msg)
        return
    if transport != "unisender":
        raise RuntimeError("Отправка почты отключена")
    validate()
    with smtplib.SMTP(os.environ["SMTP_HOST"], 587, timeout=12) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)


def send_code(email: str, purpose: str, code: str):
    reset = purpose == "reset"
    subject = "Восстановление пароля" if reset else "Подтверждение почты"
    lead = "Введите код для смены пароля." if reset else "Введите код в приложении, чтобы подтвердить адрес почты."
    note = (
        f"Код действует {CODE_MINUTES} минут. Никому его не сообщайте. "
        "Если вы не запрашивали код, проигнорируйте это письмо."
    )
    deliver(message(email, subject, lead, note, code=code))


def send_launch(email: str, url: str):
    deliver(message(
        email,
        "Вектор детства открылся",
        "Теперь можно выбрать навык, найти игру для дома и спланировать семейный выход.",
        "Вы оставили почту в списке ожидания «Вектора детства». Это разовое уведомление о запуске.",
        url=url,
    ))
