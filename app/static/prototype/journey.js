(function journey() {
  "use strict";
  const main = document.querySelector("main");
  const questions = catalog.questions;
  const days = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"];
  const modes = { transit: "Общественный транспорт", walk: "Пешком", car: "На машине" };
  const limits = { transit: 40, walk: 25, car: 30 };
  const rhythmIcons = { light: "leaf", balance: "map", deep: "compass" };
  const paths = {
    leaf: '<path d="M5 18C0 8 9 4 21 3c-1 12-5 17-13 15M4 22l11-13"/>',
    map: '<path d="m3 5 6-2 6 3 6-2v15l-6 2-6-3-6 2Zm6-2v15m6-12v15"/>',
    compass: '<circle cx="12" cy="12" r="9"/><path d="m16 8-2.5 5.5L8 16l2.5-5.5Z"/>',
    home: '<path d="m2 11 10-8 10 8M5 10v11h14V10m-9 11v-7h4v7"/>',
    pin: '<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2.3"/>',
    club: '<path d="m12 3 2.6 5.7 6.4.6-4.8 4.3 1.4 6.4-5.6-3.2L6.4 20l1.4-6.4L3 9.3l6.4-.6Z"/>',
    user: '<circle cx="12" cy="8" r="3.5"/><path d="M4.5 21v-2a7.5 7.5 0 0 1 15 0v2"/>',
    check: '<path d="m4 12 5 5L20 6"/>',
    back: '<path d="m14 5-7 7 7 7"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
    book: '<path d="M12 6c-2-2-7-3-10-1v14c3-2 8-1 10 1 2-2 7-3 10-1V5c-3-2-8-1-10 1Zm0 0v14"/>',
  };
  const icon = (name) =>
    `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${paths[name]}</svg>`;
  const esc = (s) =>
    String(s ?? "").replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
    );
  const title = (c) => c.title.replace(/ \([^()]*демо\)$/, "");
  const link = (to, label, style = "btn") => `<a class="${style}" href="#${to}">${label}</a>`;
  const button = (action, label, style = "btn", value = "") =>
    `<button type="button" class="${style}" data-action="${action}" data-value="${esc(value)}">${label}</button>`;
  const back = (to, label) => link(to, icon("back") + label, "back");
  const sheet = (caption, heading, body, top = "", wide = false) =>
    `<div class="sheet${wide ? " wide" : ""}">${top}<div class="eyebrow">${caption}</div><h1>${heading}</h1>${body}</div>`;
  const key = "vector-family-guide-v1";
  function fresh() {
    return {
      name: "",
      answers: {},
      rhythm: null,
      weeks: [],
      done: {},
      chosen: {},
      changes: {},
      preferences: { transport: "transit", budget: "", day: "", time: "", limit: "" },
      reflection: "",
    };
  }
  function read(storage, k, fallback) {
    try {
      return JSON.parse(storage.getItem(k)) ?? fallback;
    } catch {
      return fallback;
    }
  }
  let sampleMode = false,
    personal,
    sample;
  try {
    personal = read(localStorage, key, fresh());
    sample = read(sessionStorage, key + "-example", fresh());
    sampleMode = read(sessionStorage, key + "-mode", false);
  } catch {
    personal = fresh();
    sample = fresh();
  }
  let state = sampleMode ? sample : personal;
  let storageOK = true;
  const online =
    ["http:", "https:"].includes(location.protocol) && !document.querySelector('meta[name="local-copy"]');
  const guest = personal;
  let provider = "offline",
    owner = null,
    revision = 0,
    connected = false,
    authError = "";
  let writes = Promise.resolve(),
    syncFailed = false,
    saving = 0;
  const signInUrl = "/signin-with-chatgpt?return_to=%2F",
    signOutUrl = "/signout-with-chatgpt?return_to=%2F";
  async function api(path, method = "GET", body) {
    const result = await fetch("/api/family/" + path, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await result.json();
    if (!result.ok)
      throw new Error(typeof data.detail === "string" ? data.detail : "Проверьте введённые данные.");
    return data;
  }
  function synced(data) {
    provider = data.provider;
    owner = data.owner;
    revision = data.revision;
    connected = Boolean(owner && data.plan);
    personal = connected ? Object.assign(fresh(), data.plan) : guest;
    if (!sampleMode) state = personal;
    syncFailed = false;
    authError = "";
  }
  async function init() {
    if (online) {
      try {
        synced(await api("session"));
      } catch {
        provider = "unavailable";
        authError = "Нет связи с сервером кабинета.";
      }
    }
    render();
  }
  function queueSave() {
    if (syncFailed) return;
    const payload = JSON.stringify(personal),
      who = owner;
    saving++;
    writes = writes
      .then(async () => {
        if (syncFailed || who !== owner) return;
        const r = await api("plan", "PUT", { owner: who, revision, plan: JSON.parse(payload) });
        revision = r.revision;
      })
      .catch((err) => {
        syncFailed = true;
        authError = err.message + " Изменения не сохранены. Загрузите актуальную версию плана.";
      })
      .finally(() => {
        saving--;
        status();
      });
    status();
  }
  function status() {
    const box = document.querySelector("#account-status");
    if (!box) return;
    box.textContent =
      authError ||
      (connected && !sampleMode ? (saving ? "Сохраняем изменения…" : "План сохранён в аккаунте") : "");
    if (syncFailed || provider === "unavailable") {
      const a = document.createElement("button");
      a.className = "quiet";
      a.textContent = "Загрузить с сервера";
      a.onclick = () => location.reload();
      box.append(" ", a);
    }
  }
  function authScreen(login) {
    if (provider === "unavailable")
      return sheet(
        "Семейный кабинет",
        "Сервер недоступен",
        '<p class="lead">Проверьте подключение и попробуйте ещё раз.</p>',
        back("start", "Главная"),
      );
    if (provider === "chatgpt" && !owner)
      return sheet(
        "Семейный кабинет",
        "Вход в семейный план",
        '<p class="lead">Войдите через ChatGPT, чтобы открыть свой план на другом устройстве.</p><a class="btn" target="_top" href="' +
          signInUrl +
          '">Войти через ChatGPT</a>',
        back("start", "Главная"),
      );
    const password = provider === "password";
    return sheet(
      "Семейный кабинет",
      login ? "Войти в аккаунт" : "Создать аккаунт семьи",
      '<p class="lead">План и отметки будут доступны при следующем входе с телефона или компьютера.</p>' +
        '<form class="panel form narrow" id="auth-form" data-login="' +
        login +
        '">' +
        (!login
          ? '<label>Название семьи<input autocomplete="off" maxlength="48" name="name" value="' +
            esc(guest.name) +
            '" required></label>'
          : "") +
        (password
          ? '<label>Электронная почта<input name="email" type="email" maxlength="254" autocomplete="username" required></label>' +
            '<label>Пароль<input name="password" type="password" maxlength="200" minlength="' +
            (login ? 1 : 10) +
            '" autocomplete="' +
            (login ? "current-password" : "new-password") +
            '" required></label>' +
            (!login ? '<p class="helper">Не менее 10 символов.</p>' : "")
          : "<p>Профиль будет привязан к вашему входу через ChatGPT.</p>") +
        (!login && guest.name
          ? '<label><input type="checkbox" name="import">Перенести мой локальный план и отметки</label>'
          : "") +
        '<button class="btn">' +
        (login ? "Войти" : "Зарегистрироваться") +
        '</button><span role="alert"></span></form>' +
        (password
          ? link(login ? "register" : "login", login ? "Создать аккаунт" : "Уже есть аккаунт? Войти", "quiet")
          : ""),
      back("start", "Главная"),
    );
  }

  function save() {
    try {
      if (sampleMode) sessionStorage.setItem(key + "-example", JSON.stringify(state));
      else if (connected) queueSave();
      else localStorage.setItem(key, JSON.stringify(state));
      sessionStorage.setItem(key + "-mode", JSON.stringify(sampleMode));
    } catch {
      storageOK = false;
    }
  }
  function go(to, replace = false) {
    if (replace) {
      history.replaceState(null, "", "#" + to);
      render();
    } else if (location.hash === "#" + to) render();
    else location.hash = to;
  }
  function qLabel(id) {
    const q = questions.find((q) => q.id === id);
    return q.options.find((o) => o.value === state.answers[id])?.label ?? "";
  }
  function stepBy(id) {
    return state.weeks.flat().find((s) => s.id === id);
  }
  function chain(id = state.rhythm) {
    return catalog.chains.find((c) => c.id === id);
  }
  function createPlan(id) {
    const c = chain(id),
      a = state.answers;
    const homes = catalog.home[`${a.child_age}/${a.goal_quality}`];
    let homeIndex = 0;
    state.rhythm = id;
    state.startsOn = moscowClock().day;
    state.weeks = [];
    state.done = {};
    state.chosen = {};
    state.changes = {};
    state.reflection = "";
    for (let w = 1; w <= c.weeks; w++) {
      const slots = [];
      for (let n = 1; n <= c.per_week.home; n++)
        slots.push({ kind: "home", id: `w${w}h${n}`, card: homes[homeIndex++] });
      if (c.per_week.place) slots.push({ kind: "place", id: `w${w}p1` });
      if (w === 1 && c.once?.club) slots.push({ kind: "club", id: "w1c1" });
      state.weeks.push(slots);
    }
    save();
  }
  function moscowClock() {
    const parts = new Intl.DateTimeFormat("sv-SE", {
      timeZone: "Europe/Moscow",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(new Date());
    const v = Object.fromEntries(parts.map((p) => [p.type, p.value]));
    return { day: `${v.year}-${v.month}-${v.day}`, time: `${v.hour}:${v.minute}` };
  }
  function availableThisWeek(c, slot) {
    const clock = moscowClock();
    const w = Number(slot.id.match(/^w(\d+)/)[1]);
    const anchor = state.startsOn || clock.day;
    const start = Date.parse(anchor + "T12:00:00Z") + (w - 1) * 7 * 86400000;
    for (let i = 0; i < 7; i++) {
      const d = new Date(start + i * 86400000),
        day = d.toISOString().slice(0, 10),
        dow = (d.getUTCDay() + 6) % 7;
      const p = state.preferences;
      if (
        day < clock.day ||
        day < c.verified_at ||
        day > c.valid_until ||
        (c.event_date && day !== c.event_date) ||
        !c.days.includes(dow) ||
        (c.kind === "place" && p.day !== "" && Number(p.day) !== dow)
      )
        continue;
      if (day === clock.day && clock.time >= (p.time && c.kind === "place" ? p.time : c.time_to)) continue;
      return true;
    }
    return false;
  }
  function venueLocation(c) {
    const point = `${c.lat},${c.lon}`,
      travel = { walk: "walking", car: "driving", transit: "transit" }[state.preferences.transport];
    const external = (url, label) =>
      `<a class="quiet" target="_blank" rel="noopener noreferrer" href="${esc(url)}">${label}</a>`;
    return `<p><strong>${esc(c.address)}</strong></p>${c.arrival ? `<p>${esc(c.arrival)} ${external(c.arrival_url, "Как пройти")}</p>` : ""}<div class="pills">${external("https://www.openstreetmap.org/" + c.osm_id, "На карте")} ${external("https://www.google.com/maps/dir/?api=1&destination=" + point + "&travelmode=" + travel, "Построить маршрут")}</div>`;
  }
  function directory() {
    const query = new URLSearchParams(location.hash.split("?")[1] || "").get("q") || "";
    const norm = (s) => s.toLocaleLowerCase("ru").replace(/ё/g, "е");
    const terms = norm(query).trim().split(/\s+/).filter(Boolean);
    const rows = catalog.directory.filter((c) =>
      terms.every((t) => norm(c.name + " " + c.address + " " + c.kind).includes(t)),
    );
    const page = Math.max(
      1,
      Math.min(
        Math.ceil(rows.length / 12),
        Number(new URLSearchParams(location.hash.split("?")[1] || "").get("page")) || 1,
      ),
    );
    const pageLink = (n) => "places?q=" + encodeURIComponent(query) + "&page=" + n;
    return sheet(
      "Справочник площадок",
      "Места Москвы",
      `<p class="lead">Найдите площадку по названию, улице или типу. Возраст, цены и расписание занятий уточняйте у организатора.</p>
<form class="panel form" id="place-search"><label>Поиск по Москве<input name="q" type="search" value="${esc(query)}" placeholder="Например, библиотека или улица Вавилова"></label><button class="btn">Найти</button></form><p>Найдено площадок: ${rows.length}. Данные карты © <a class="quiet" href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>.</p>
${rows
  .slice((page - 1) * 12, page * 12)
  .map(
    (c) =>
      `<article class="panel"><div class="type">${esc(c.kind)}</div><h3>${esc(c.name)}</h3>${venueLocation(c)}</article>`,
  )
  .join("")}
${!rows.length ? "<p>Попробуйте написать только название улицы или площадки.</p>" : ""}<div class="actions">${page > 1 ? link(pageLink(page - 1), "Предыдущие", "secondary") : ""}${page * 12 < rows.length ? link(pageLink(page + 1), "Следующие", "secondary") : ""}</div>`,
      back("start", "Главная"),
    );
  }
  function eligible(kind) {
    const p = state.preferences,
      a = state.answers,
      mode = p.transport;
    const times = catalog.travel[`${a.district}/${mode}`];
    const order = catalog.order[`${a.district}/${mode}/${a.goal_quality}`];
    return order
      .map((id) => catalog.cards[id])
      .filter(
        (c) =>
          c.kind === kind &&
          c.age_min <= a.child_age &&
          c.age_max >= a.child_age &&
          (p.budget === "" || c.price_rub <= Number(p.budget)) &&
          times[c.id] <= Number(p.limit || limits[mode]) &&
          (kind === "club" ||
            ((p.day === "" || c.days.includes(Number(p.day))) &&
              (!p.time || (c.time_from <= p.time && c.time_to >= p.time)))),
      );
  }
  function options(slot) {
    const used = new Set(
      Object.entries(state.chosen)
        .filter(([id]) => id !== slot.id)
        .map(([, v]) => v),
    );
    const list = eligible(slot.kind);
    for (const s of state.weeks.flat().filter((s) => s.kind === slot.kind)) {
      const candidates = list.filter((c) => !used.has(c.id) && availableThisWeek(c, s)).slice(0, 3);
      if (s.id === slot.id) return candidates;
      if (!state.chosen[s.id] && candidates.length) used.add(candidates[0].id);
    }
    return [];
  }
  function adapt(id) {
    const homes = state.weeks.flat().filter((s) => s.kind === "home");
    const pending = homes.slice(homes.findIndex((s) => s.id === id) + 1).filter((s) => !state.done[s.id]);
    if (pending.length < 2) return;
    const target = pending[0],
      played = catalog.cards[stepBy(id).card],
      before = catalog.cards[target.card];
    if (!played.play_format || played.play_format !== before.play_format) return;
    const tried = new Set(homes.filter((s) => state.done[s.id]).map((s) => s.card)),
      goal = state.answers.goal_quality;
    const later = pending.slice(1).find((s) => {
      const c = catalog.cards[s.card];
      return (
        !tried.has(c.id) &&
        c.play_format &&
        c.play_format !== played.play_format &&
        c.qualities[goal] >= Math.max(1, before.qualities[goal]) &&
        c.duration_min <= 15 &&
        before.duration_min <= 15
      );
    });
    if (!later) return;
    [target.card, later.card] = [later.card, target.card];
    delete state.changes[later.id];
    state.changes[target.id] =
      `После отзыва об игре «${title(played)}» предлагаем другой формат — ${catalog.cards[target.card].play_format.toLowerCase()}. Игру «${title(before)}» перенесли на более поздний шаг.`;
  }
  function examples(id) {
    sampleMode = true;
    sample = fresh();
    state = sample;
    state.name = "Семья исследователей";
    state.answers = { child_age: 5, district: "Зюзино", goal_quality: "curiosity" };
    createPlan(id);
    go("plan/1", true);
  }
  function rhythmCards(example) {
    return `<div class="rhythms">${catalog.chains.map((c) => `<button class="rhythm" data-action="${example ? "example" : "rhythm"}" data-value="${c.id}"><span class="rh-top"><span class="icon-tile">${icon(rhythmIcons[c.id])}</span><span class="tag">${c.weeks} недели</span></span><h3>${c.title}</h3><p>${c.tagline}.</p><span class="linkline">${example ? "Посмотреть пример" : "Выбрать ритм"}</span></button>`).join("")}</div>`;
  }
  function start() {
    return `<section class="hero"><div><span class="age">${icon("leaf")} Для семей с детьми 4–6 лет</span><h1>Что откроем<br><em>вместе?</em></h1><p>Домашние игры, прогулки и кружки в одном семейном плане. Выберите, что хотите развить у ребёнка и сколько времени есть на занятия.</p><div class="actions">${button("personal", personal.name ? "Продолжить свой план" : online ? "Создать аккаунт" : "Создать локальный профиль")}${button("example", "Посмотреть пример", "secondary", "balance")}</div></div><figure class="hero-art"><img src="./family.webp" width="1080" height="810" alt="Ребёнок с мамой рассматривают бабочку через лупу на лесной поляне"></figure></section><div class="section-head"><h2>Три ритма для вашей семьи</h2><p>Посмотрите пример каждого плана</p></div>${rhythmCards(true)}`;
  }
  function profile() {
    if (online && !sampleMode && !state.name) return authScreen(false);
    if (state.name) {
      return (
        sheet(
          sampleMode ? "Демонстрационная семья" : "Мой профиль",
          esc(state.name),
          `<p class="lead profile-line">${
            questions
              .map((q) => esc(qLabel(q.id)))
              .filter(Boolean)
              .join(" · ") || "Осталось ответить на три вопроса."
          }</p><div class="actions">${link(state.rhythm ? "plan" : incomplete(), state.rhythm ? "Открыть план" : "Продолжить настройку")}${sampleMode ? button("personal", personal.name ? "Мой профиль" : "Создать свой профиль", "secondary") : link("start", "На главную", "secondary")}</div>`,
          back("start", "Главная"),
        ) +
        (online && !sampleMode
          ? connected
            ? button("logout", "Выйти из аккаунта", "quiet")
            : link("register", "Создать аккаунт", "secondary") + " " + link("login", "Войти", "quiet")
          : "")
      );
    }
    return sheet(
      "Локальный профиль",
      "Создадим профиль семьи",
      `<p class="lead">Придумайте, как подписать ваш план. Профиль и отметки сохраняются в этом браузере.</p><form id="registration" class="panel form narrow"><label>Название семьи<input name="name" maxlength="48" placeholder="Например, Семья исследователей" autocomplete="off" required></label><p class="helper">Можно использовать вымышленное название.</p><button class="btn">Создать профиль</button></form>`,
      back("start", "Главная"),
    );
  }
  function incomplete() {
    if (!state.name) return "profile";
    const i = questions.findIndex((q) => state.answers[q.id] == null);
    return i < 0 ? "rhythms" : "question/" + i;
  }
  function question(i) {
    const q = questions[i];
    return sheet(
      `Профиль семьи · Вопрос ${i + 1} из 3`,
      q.text,
      `<div class="narrow"><div class="meter" role="img" aria-label="Вопрос ${i + 1} из 3"><i style="width:${((i + 1) / 3) * 100}%"></i></div><div class="options group-title" data-question="${i}">${q.options.map((o, k) => `<button class="option" data-action="answer" data-value="${k}" aria-pressed="${state.answers[q.id] === o.value}"><span>${esc(o.label)}${o.hint ? `<small>${esc(o.hint)}</small>` : ""}</span><i class="mark"></i></button>`).join("")}</div></div>`,
      back(i ? `question/${i - 1}` : "profile", "Назад"),
    );
  }
  function rhythms() {
    return sheet(
      esc(qLabel("goal_quality")),
      "Выберите ритм",
      `<p class="lead">У каждого плана своя нагрузка. Выберите ту, которая подходит вашей семье сейчас.</p>${rhythmCards(false)}`,
      back("question/2", "К вопросам"),
      true,
    );
  }
  function plan(w) {
    const all = state.weeks.flat(),
      finished = Object.keys(state.done).length;
    const slots = state.weeks[w - 1],
      c = chain();
    return sheet(
      sampleMode ? "Пример семейного плана" : "Мой семейный план",
      c.title,
      `<p class="lead">${esc(qLabel("goal_quality"))} · ${esc(qLabel("child_age"))} · ${esc(qLabel("district"))}</p><div class="cols"><section><div class="pills">${state.weeks.map((_, i) => `<a class="tab" ${i + 1 === w ? 'aria-current="page"' : ""} href="#plan/${i + 1}">Неделя ${i + 1}</a>`).join("")}</div><div class="stack">${slots
        .map((s) => {
          const done = state.done[s.id],
            kind = s.kind,
            selected = state.chosen[s.id];
          const label =
            kind === "home"
              ? title(catalog.cards[s.card])
              : selected
                ? catalog.cards[selected]
                  ? title(catalog.cards[selected])
                  : "Выбор из прежнего каталога"
                : kind === "place"
                  ? "Куда сходить на выходных"
                  : "Пробное занятие в кружке";
          const hint = done
            ? "Выполнено"
            : kind === "home"
              ? state.changes[s.id]
                ? "Изменено после отзыва"
                : "Игра дома · 15 минут"
              : selected
                ? "Вариант выбран"
                : kind === "place"
                  ? "Сравнить места"
                  : "Сравнить кружки";
          return `<a class="step${done ? " done" : ""}" href="#step/${s.id}"><span class="icon-tile">${icon(done ? "check" : kind === "home" ? "home" : kind === "club" ? "club" : "pin")}</span><span class="body">${esc(label)}<small>${hint}</small></span></a>`;
        })
        .join(
          "",
        )}</div></section><aside class="panel aside"><div class="type">${icon("book")} Прогресс семьи</div><span class="count">${finished}</span> из ${all.length} шагов<div class="meter"><i style="width:${(finished / all.length) * 100}%"></i></div>${link("result", "Посмотреть итоги", "quiet")}${c.per_week.place ? `<p class="sample">Бюджет, время и дорога влияют на подбор мест.</p>${link("settings", "Условия выхода", "secondary")}` : ""}</aside></div>`,
      back("start", "Главная"),
      true,
    );
  }
  function settings(id) {
    const p = state.preferences,
      ret = id ? "step/" + id : "plan";
    const opts = (items, v) =>
      items
        .map(
          ([key, label]) =>
            `<option value="${key}" ${String(key) === String(v) ? "selected" : ""}>${label}</option>`,
        )
        .join("");
    return sheet(
      "Места и кружки",
      "Условия выхода",
      `<p class="lead">Если оставить бюджет, день или время пустыми, подбор пропустит это условие.</p><form class="panel form" id="settings"><div class="pair"><label>Бюджет на выход, ₽<input name="budget" type="number" min="0" max="1000000" placeholder="Не указан" value="${esc(p.budget)}"></label><label>День выхода<select name="day">${opts([["", "Не указан"], ...days.map((d, i) => [i, d])], p.day)}</select></label><label>Время начала<input name="time" type="time" value="${esc(p.time)}"></label><label>Как добираться<select name="transport">${opts(Object.entries(modes), p.transport)}</select></label></div><label>Минут в одну сторону<input name="limit" type="number" min="1" max="180" value="${esc(p.limit)}" placeholder="По способу передвижения"></label><p class="helper">Время в пути приблизительное, от центра района. По умолчанию пешком до 25 мин, на транспорте до 40, на машине до 30. День и время применяются к разовым выходам.</p><button class="btn">Сохранить условия</button></form>`,
      back(ret, "Назад"),
    );
  }
  function step(s) {
    const week = Number(s.id.match(/^w(\d+)/)[1]),
      to = `plan/${week}`,
      top = back(to, `Неделя ${week}`);
    if (s.kind === "home") {
      const c = catalog.cards[s.card];
      return sheet(
        `Игра дома · ${c.duration_min} минут`,
        esc(title(c)),
        `<p class="lead">${esc(c.description)}</p>${state.changes[s.id] ? `<div class="notice">${esc(state.changes[s.id])}</div>` : ""}<div class="panel"><h3>Что понадобится</h3><p>${c.materials.map(esc).join(", ")}. Подготовка около ${c.prep_min} мин.</p><h3 class="group-title">Как играть</h3><ol class="details">${c.steps.map((t) => `<li>${esc(t)}</li>`).join("")}</ol><div class="notice"><strong>Чем полезно</strong><br>${esc(c.why)}</div></div>${state.done[s.id] ? `<p class="notice">Игра отмечена. ${state.done[s.id] === "liked" ? "Ребёнку понравилось." : "Вы отметили, что игра не подошла."}</p>${link(to, "К плану")}` : `<h2 class="group-title">Как прошло?</h2><div class="actions">${button("feedback", "Сыграли, понравилось", "btn", "liked")}${button("feedback", "Сыграли, не подошло", "secondary", "disliked")}</div>`}`,
        top,
      );
    }
    const p = state.preferences,
      chosen = state.chosen[s.id],
      list =
        chosen &&
        catalog.cards[chosen] &&
        (state.done[s.id] ||
          (availableThisWeek(catalog.cards[chosen], s) && eligible(s.kind).some((c) => c.id === chosen)))
          ? [catalog.cards[chosen]]
          : state.done[s.id]
            ? []
            : options(s),
      kind = s.kind === "club" ? "Пробное занятие" : "Семейный выход";
    const times = catalog.travel[`${state.answers.district}/${p.transport}`];
    return sheet(
      `${kind} · Неделя ${week}`,
      s.kind === "club" ? "Выбираем кружок" : "Куда сходить вместе",
      `<p class="lead">Здесь появляются занятия с проверенными условиями посещения. ${link("places", "Найти другие площадки на карте", "quiet")}.</p><div class="pills"><span class="pill">${esc(state.answers.district)}</span><span class="pill">${p.budget === "" ? "Бюджет не указан" : "До " + esc(p.budget) + " ₽"}</span><span class="pill">${modes[p.transport]} · до ${esc(p.limit || limits[p.transport])} мин</span></div>${state.done[s.id] ? "" : link("settings/" + s.id, "Уточнить условия", "quiet")}${list.map((c) => `<article class="panel"><div class="type">${icon(s.kind === "club" ? "club" : "pin")} ${c.event_date ? esc(c.event_date.split("-").reverse().join(".")) + " · " : ""}${c.age_min}–${c.age_max} лет</div><h2>${esc(title(c))}</h2><p>${esc(catalog.directory.find((v) => v.osm_id === c.osm_id)?.name || "")}</p><p>${esc(c.description)}</p>${venueLocation(c)}<div class="pills"><span class="pill">${c.price_rub ? c.price_rub + " ₽ · " + esc(c.price_basis) : "Бесплатно"}</span><span class="pill">≈ ${times[c.id]} мин от центра района</span></div><p><b>Почему подходит</b> · ${esc(c.why)}</p><p class="helper">${c.days.map((i) => days[i]).join(", ")} · ${esc(c.time_from)}–${esc(c.time_to)}</p><p class="helper"><a class="quiet" href="${esc(c.source_url)}" target="_blank" rel="noopener noreferrer">У организатора</a> · <a class="quiet" href="${esc(c.terms_url)}" target="_blank" rel="noopener noreferrer">Условия и цены</a>. Проверено ${esc(c.verified_at)}, действует до ${esc(c.valid_until)}.</p><div class="actions">${state.done[s.id] ? "Посещение отмечено" : chosen === c.id ? button("visited", "Мы сходили") + button("unchoose", "Изменить выбор", "secondary") : button("choose", "Выбрать это место", "btn", c.id)}</div></article>`).join("")}${!list.length && state.done[s.id] ? "Посещение сохранено в истории. Карточка больше недоступна." : !list.length ? `<div class="notice"><strong>Подходящих вариантов пока нет.</strong><p>Проверьте бюджет, день и время или измените допустимое время в пути.</p></div>` : ""}${!chosen && list.length ? button("none", "Ни один вариант не подходит", "quiet") : ""}${state.done[s.id] ? link(to, "К плану") : ""}`,
      top,
    );
  }
  function result() {
    const done = Object.values(state.done),
      c = chain(),
      total = state.weeks.flat().length;
    return sheet(
      "Дневник семьи",
      done.length === total ? "План пройден" : "Итоги вашего плана",
      `<p class="lead">${esc(state.name)} · ${c.title} · ${esc(qLabel("goal_quality"))}</p><div class="panel aside"><span class="count">${done.length}</span> из ${total} шагов выполнено<div class="meter"><i style="width:${(done.length / total) * 100}%"></i></div><p>Домашних игр — ${done.filter((x) => x !== "visited").length}. Посещений — ${done.filter((x) => x === "visited").length}. Понравившихся игр — ${done.filter((x) => x === "liked").length}.</p></div><form id="reflection" class="panel form"><label>Что захотелось повторить?<input maxlength="160" name="reflection" value="${esc(state.reflection)}" placeholder="Например, вместе угадывать звуки"></label><div><button class="secondary">Сохранить наблюдение</button></div><span id="saved" role="status"></span></form>${link("plan", "Вернуться к плану")}`,
      back("plan", "Мой план"),
    );
  }
  function current() {
    return location.hash.slice(1).split("/");
  }
  function render() {
    const [page, arg] = current();
    for (const [id, selected] of Object.entries(state.chosen)) {
      const c = catalog.cards[selected],
        slot = stepBy(id);
      if (!state.done[id] && (!c || !slot || !availableThisWeek(c, slot))) delete state.chosen[id];
    }
    let view;
    if (page === "start" || page === "" || page === "main") view = start();
    else if (page.split("?")[0] === "places") view = directory();
    else if (online && !connected && (page === "register" || page === "login"))
      view = authScreen(page === "login" && provider === "password");
    else if (page === "profile" || !state.name) view = profile();
    else if (
      page === "question" &&
      !state.rhythm &&
      questions[Number(arg)] &&
      questions.slice(0, Number(arg)).every((q) => state.answers[q.id] != null)
    )
      view = question(Number(arg));
    else if (!state.rhythm) {
      const next = incomplete();
      view = next === "rhythms" ? rhythms() : question(Number(next.split("/")[1]));
    } else if (page === "result") view = result();
    else if (page === "settings") view = settings(stepBy(arg) ? arg : null);
    else if (page === "step" && stepBy(arg)) view = step(stepBy(arg));
    else view = plan(Math.min(state.weeks.length, Math.max(1, parseInt(arg) || 1)));
    document.querySelector("#account").innerHTML =
      icon("user") + " " + (sampleMode ? "Демопрофиль" : "Профиль");
    document.querySelectorAll("nav a").forEach((a) => {
      if (a.hash === "#" + page) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    main.innerHTML =
      view +
      (!storageOK
        ? '<div class="notice">Хранилище браузера недоступно. Прогресс сохранится только до закрытия страницы.</div>'
        : "");
    document.title = (main.querySelector("h1")?.textContent || "Семейный план") + " · Вектор детства";
    status();
    main.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }
  main.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-action]");
    if (!b) return;
    const val = b.dataset.value,
      [page, arg] = current(),
      s = stepBy(arg);
    if (syncFailed && !sampleMode && !["logout", "example"].includes(b.dataset.action)) {
      status();
      return;
    }
    switch (b.dataset.action) {
      case "logout":
        b.disabled = true;
        try {
          await writes;
          if (provider === "chatgpt") {
            window.top.location.href = signOutUrl;
            return;
          }
          await api("logout", "POST", {});
          synced({ provider: "password", owner: null, revision: 0, plan: null });
          go("start");
        } catch (err) {
          authError = err.message;
          status();
          b.disabled = false;
        }
        break;
      case "personal":
        sampleMode = false;
        state = personal;
        save();
        go(state.rhythm ? "plan" : state.name ? incomplete() : "profile");
        break;
      case "example":
        examples(val);
        break;
      case "answer": {
        const i = Number(b.closest("[data-question]").dataset.question);
        const q = questions[i];
        state.answers[q.id] = q.options[Number(val)].value;
        save();
        go(i === questions.length - 1 ? "rhythms" : "question/" + (i + 1));
        break;
      }
      case "rhythm":
        createPlan(val);
        go("plan/1");
        break;
      case "feedback":
        if (!s || state.done[s.id]) return;
        state.done[s.id] = val;
        if (val === "disliked") adapt(s.id);
        save();
        go("plan/" + s.id.match(/^w(\d+)/)[1]);
        break;
      case "choose":
        if (s && options(s).some((c) => c.id === val)) {
          state.chosen[s.id] = val;
          save();
          render();
        }
        break;
      case "unchoose":
        if (s && !state.done[s.id]) {
          delete state.chosen[s.id];
          save();
          render();
        }
        break;
      case "visited":
        if (s && state.chosen[s.id] && options(s).some((c) => c.id === state.chosen[s.id])) {
          state.done[s.id] = "visited";
          save();
          go("plan/" + s.id.match(/^w(\d+)/)[1]);
        }
        break;
      case "none":
        go("settings/" + s.id);
        break;
    }
  });
  main.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target,
      v = new FormData(f);
    if (f.id === "auth-form") {
      const login = f.dataset.login === "true",
        submit = f.querySelector("button");
      submit.disabled = true;
      try {
        const credentials =
          provider === "password" ? { email: v.get("email"), password: v.get("password") } : {};
        if (!login) {
          const initial = v.get("import") ? structuredClone(guest) : fresh();
          initial.name = v.get("name").trim();
          credentials.plan = initial;
        }
        const data = await api(login ? "login" : "register", "POST", credentials);
        sampleMode = false;
        try {
          sessionStorage.removeItem(key + "-mode");
        } catch {}
        synced(data);
        if (provider === "password" && new URLSearchParams(location.search).get("from") === "beta") {
          location.assign("/plan");
          return;
        }
        go(personal.rhythm ? "plan" : incomplete(), true);
      } catch (err) {
        f.querySelector("[role=alert]").textContent = err.message;
        submit.disabled = false;
      }
      return;
    }
    if (syncFailed && !sampleMode && f.id !== "place-search") {
      status();
      return;
    }
    if (f.id === "place-search") {
      go("places?q=" + encodeURIComponent(v.get("q").trim()));
      return;
    }
    if (f.id === "registration") {
      const name = v.get("name").trim();
      if (!name) {
        f.elements.name.setCustomValidity("Введите название семьи");
        f.reportValidity();
        return;
      }
      state.name = name;
      save();
      go(incomplete());
    }
    if (f.id === "settings") {
      state.preferences = Object.fromEntries(v.entries());
      for (const [id, selected] of Object.entries(state.chosen))
        if (!state.done[id] && !eligible(stepBy(id).kind).some((c) => c.id === selected))
          delete state.chosen[id];
      save();
      const arg = current()[1];
      go(stepBy(arg) ? "step/" + arg : "plan");
    }
    if (f.id === "reflection") {
      state.reflection = v.get("reflection").trim();
      save();
      document.querySelector("#saved").textContent = connected && !sampleMode ? "" : "Наблюдение сохранено.";
    }
  });
  main.addEventListener("input", (e) => {
    if (e.target.name === "name") e.target.setCustomValidity("");
  });
  window.addEventListener("beforeunload", (event) => {
    if (saving) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  window.addEventListener("hashchange", render);
  init();
})();
