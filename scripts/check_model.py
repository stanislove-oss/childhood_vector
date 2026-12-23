"""Один запрос на вымышленном примере, без доступа к семейным данным."""

import os

import httpx
from dotenv import load_dotenv

from vector.rankers.llm import SYSTEM_PROMPT, LLMClient, parse_top3


def main():
    load_dotenv()
    try:
        client = LLMClient()
        result, tin, tout = client.chat(
            SYSTEM_PROMPT,
            (
                "Ребёнку 5 лет, цель — любознательность. Варианты с одинаковой ценой и дорогой. "
                "[a] Музей природы, [b] Театр кукол, [c] Планетарий, [d] Парк."
            ),
        )
        top, _ = parse_top3(result, set("abcd"))
        if len(top) != 3:
            raise ValueError("unexpected response")
    except (
        httpx.HTTPError,
        OSError,
        ValueError,
        RuntimeError,
        TypeError,
        IndexError,
        KeyError,
        AttributeError,
    ) as error:
        status = getattr(getattr(error, "response", None), "status_code", "")
        raise SystemExit(
            f"Проверка не прошла ({type(error).__name__} {status}). Проверьте настройки API."
        ) from None
    print(client.provider, client.model, "ответ получен", top, "токены", tin, tout)
    if os.getenv("RANKER") not in ("hybrid", "llm"):
        print("Для подбора включите RANKER=hybrid или llm и перезапустите приложение.")


if __name__ == "__main__":
    main()
