# Деплой

## Вариант А — быстрая демо-ссылка (Render, бесплатно, 10 минут)

1. Зарегистрироваться на https://render.com через GitHub.
2. New → Blueprint → выбрать репозиторий `childhood_vector` (Render прочитает `render.yaml`).
3. В переменных окружения указать `YM_COUNTER_ID` (номер счётчика Метрики).
4. Через 3–5 минут появится ссылка вида `https://vector-detstva.onrender.com`.

Ограничения: на бесплатном тарифе сервер «засыпает» без запросов (первый заход ~30–50 с),
а диск временный — **база SQLite стирается при перезапуске**. Подходит для показа беты,
но НЕ для сбора реального waitlist.

## Вариант Б — постоянный сервер в РФ (для waitlist)

Email — персональные данные; по 152-ФЗ их нужно хранить на серверах в России.
Подойдёт любой VPS в РФ (Timeweb Cloud, Selectel, Yandex Cloud, Beget) за ~200–500 ₽/мес.

```bash
# на сервере (Ubuntu), один раз:
sudo apt install -y docker.io git
git clone https://github.com/stanislove-oss/childhood_vector.git && cd childhood_vector
sudo docker build -t vector .
sudo docker run -d --name vector --restart=always -p 80:8000 \
  -v /opt/vector-data:/data -e YM_COUNTER_ID=XXXXXXXX -e ADMIN_TOKEN=придумать vector
```

Обновление: `git pull && sudo docker build -t vector . && sudo docker rm -f vector && <та же команда run>`.
Домен: купить у регистратора (reg.ru, nic.ru), A-запись → IP сервера. HTTPS — через Caddy или certbot.

## Яндекс.Метрика

1. https://metrika.yandex.ru → «Добавить счётчик» → адрес сайта → включить Вебвизор.
2. Скопировать номер счётчика → переменная `YM_COUNTER_ID`.
3. «Цели» → добавить цели типа «JavaScript-событие» с идентификаторами:
   - `waitlist_submit` — отправка формы (главная конверсия лендинга);
   - `cta_click` — клик по кнопке записи;
   - `onboarding_done`, `chain_selected`, `step_done`, `feedback_sent`, `micro_answer` — воронка беты.
4. Проверка: открыть сайт с `?_ym_debug=1` — в консоли браузера видно отправку целей.

## Выгрузка заявок

`https://<домен>/api/admin/waitlist.csv?token=<ADMIN_TOKEN>` — CSV для Ивана (Excel/Google Sheets).
`https://<домен>/api/admin/stats?token=<ADMIN_TOKEN>` — сводка: заявки, пользователи беты, воронка.
