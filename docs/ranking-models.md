# Модели ранжирования мест

Версии моделей и тарифы приведены по данным на 2 декабря 2026 года. Суммы ниже рассчитаны по длине запросов. Фактические расходы зависят от ответа API и условий аккаунта.

## Условия сравнения

После проверки возраста, бюджета, расписания и времени в пути режим `llm` передаёт модели все допустимые места. В режиме `hybrid` список ограничен первыми десятью по формуле. Если модель вернула меньше трёх допустимых ID, выдачу дополняет формула. Метрики рассчитываются по итоговому списку. Для сравнения используются формула и CatBoost YetiRank с пятью разбиениями по профилям (16 для обучения и 4 для проверки). [Методика](../bench/README.md).

## Идентификаторы моделей

| Модель | API | `LLM_MODEL` |
|---|---|---|
| GigaChat 2 Lite | GigaChat | `GigaChat-2` |
| DeepSeek V4.1 Flash | DeepSeek | `deepseek-flash` (на дату среза `DeepSeek-V4.1-Flash-1017`) |
| YandexGPT Pro 5.1 | Yandex AI Studio | `gpt://<folder-id>/yandexgpt-5.1` |
| Qwen3.6 35B | Yandex AI Studio | `gpt://<folder-id>/qwen3.6-35b-a3b` |

YandexGPT Lite 5 отключили 15 ноября 2026 года. Результаты новых моделей следует привязывать к конкретному прогону, поскольку провайдер может менять модель за одним и тем же именем API. [Модели GigaChat](https://developers.sber.ru/docs/ru/gigachat/guides/selecting-a-model) · [Версии DeepSeek](https://api-docs.deepseek.com/quick_start/pricing/) · [Прежнее имя DeepSeek](https://api-docs.deepseek.com/news/news260424/) · [Вывод YandexGPT Lite из эксплуатации](https://aistudio.yandex.ru/ru/docs/ai-studio/release-notes/deprecations) · [Модели Yandex AI Studio](https://aistudio.yandex.ru/ru/docs/ai-studio/concepts/generation/models).

## Расчёт стоимости

Стенд читает замороженные 225 пар «семья — место» для 20 профилей и строит те же тексты, что отправляются ранжировщику. При допущении 2,5 символа на токен получается в среднем 1 243 входных токена для прямого запроса и 1 113 для гибрида. Во всех строках заложено 120 выходных токенов. Один запрос ранжирует места для одного семейного выхода.

| Модель и сценарий тарификации | Прямой запрос, ₽ | Гибрид, ₽ | 20 прямых + 20 гибридных, ₽ |
|---|---:|---:|---:|
| GigaChat 2 Lite, корпоративный тариф Сбера | 0,089 | 0,080 | 3,37 |
| DeepSeek V4.1 Flash, пик без кеша | 0,047 | 0,043 | 1,79 |
| YandexGPT Pro 5.1, синхронно без кеша | 1,090 | 0,986 | 41,53 |
| Qwen3.6 35B, синхронно без кеша | 0,285 | 0,259 | 10,86 |

- **GigaChat.** Для действующих корпоративных клиентов Сбера взята ставка 0,065 ₽ за тысячу токенов. При оплате по факту минимальный счёт за месяц использования — 600 ₽. У физлиц есть режим с бесплатной квотой, новые платные подключения оформляются на Cloud.ru по условиям площадки. Для конкретного аккаунта нужно уточнить доступ к модели и фактический тариф. [Тариф для юрлиц](https://developers.sber.ru/docs/ru/gigachat/tariffs/legal-tariffs) · [Условия для физлиц](https://developers.sber.ru/docs/ru/gigachat/tariffs/individual-tariffs).
- **DeepSeek.** Для консервативной сметы использованы 0,30 USD за миллион входных токенов и 1,20 USD за миллион выходных. В расчёте принят курс 90 ₽/USD. Время вызова, попадания в кеш и курс оплаты влияют на фактическую сумму. [Тариф DeepSeek](https://api-docs.deepseek.com/quick_start/pricing/).
- **Yandex AI Studio.** В рублёвом тарифе Qwen стоит 0,20 ₽ за тысячу входных и 0,30 ₽ за тысячу выходных токенов. У Pro 5.1 обе ставки по 0,80 ₽. Для гибрида Pro запас до порога — около 1,4 копейки на запрос, поэтому результат по бюджету зависит от фактической длины ответа. [Тариф AI Studio](https://aistudio.yandex.ru/ru/docs/ai-studio/pricing).

Пересчитать таблицу из корня проекта без ключей и сетевых запросов можно командой `python -m bench.cost --shortlist`. [Ставки, даты и допущения](../data/llm_prices.json).

## Параметры запуска

Для сравнения нужен [эталон](../bench/README.md) из трёх независимо заполненных листов. Все методы используют один и тот же набор кандидатов. Один полный запуск для одной модели выполняет 40 запросов, по одному на профиль в каждом режиме.

```bash
python -m bench.run --llm-repeats 1 --output-dir bench/results/gigachat-lite-run1
```

Для каждого запуска нужен отдельный каталог результатов. В JSON сохраняются запрошенная модель, имя модели из ответа провайдера, идентификатор тарифа и время запуска по UTC. Сравниваются Precision@3, NDCG@3, p95 с учётом сети и стоимость по числу токенов. [Ограничения выборки](audit.md).

| Модель | `LLM_PROVIDER` | `LLM_BASE_URL` | `LLM_AUTH_SCHEME` | `LLM_PRICE_ID` для сценария выше |
|---|---|---|---|---|
| GigaChat 2 Lite | `gigachat` | по умолчанию | OAuth клиента Сбера | `gigachat-lite-b2b` |
| DeepSeek V4.1 Flash | `openai_compat` | `https://api.deepseek.com` | `Bearer` | `deepseek-flash-peak` |
| YandexGPT Pro 5.1 | `openai_compat` | `https://ai.api.cloud.yandex.net/v1` | `Api-Key` | `yandexgpt-5.1` |
| Qwen3.6 35B | `openai_compat` | `https://ai.api.cloud.yandex.net/v1` | `Api-Key` | `qwen3.6-35b-a3b` |

Имя из первой таблицы передаётся через `LLM_MODEL`, ключ через `LLM_API_KEY`. В URI Яндекса подставляется идентификатор каталога. Для GigaChat значение `GIGACHAT_SCOPE` выбирается по типу учётной записи. Клиент ограничивает ответ 300 токенами и для DeepSeek Flash и Qwen запрашивает быстрый режим без рассуждений. У DeepSeek Flash в таком режиме температура фиксирована на 1,0, поэтому повторный ответ может отличаться. [Авторизация GigaChat](https://developers.sber.ru/docs/ru/gigachat/api/reference/rest/gigachat-api) · [Режимы DeepSeek](https://api-docs.deepseek.com/guides/thinking_mode/) · [Запрос к AI Studio](https://aistudio.yandex.ru/ru/docs/ai-studio/operations/generation/completions-basic) · [Параметры рассуждений в AI Studio](https://aistudio.yandex.ru/ru/docs/ai-studio/qa/).
