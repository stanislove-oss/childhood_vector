// Beta «Вектор детства»: core flow
// 3 вопроса -> 3 цепочки -> план по неделям -> карточка шага -> выполнено -> feedback.
// При повторном входе — один микро-вопрос да/нет (прогрессивный профиль).
(function () {
  "use strict";
  var root = document.getElementById("root");
  var microBox = document.getElementById("micro");
  var KEY = "vector_uid";
  var uid = null;
  try { uid = localStorage.getItem(KEY); } catch (e) {}
  var plan = null;
  var signedIn = false;

  function api(method, url, body) {
    return fetch(url, {
      method: method, headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) { if (!r.ok) throw r; return r.json(); });
  }
  function h(html) { root.innerHTML = html; window.scrollTo(0, 0); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function on(sel, ev, fn) { Array.prototype.forEach.call(root.querySelectorAll(sel), function (el) { el.addEventListener(ev, fn); }); }
  function g(name, p) { if (window.goal) window.goal(name, p); }

  // ---------------- онбординг (максимум 3 вопроса)
  function onboarding() {
    api("GET", "/api/onboarding").then(function (qs) {
      var answers = {}, i = 0;
      function show() {
        var q = qs[i];
        h('<div class="progress"><i style="width:' + ((i + 1) / qs.length * 100) + '%"></i></div>' +
          '<p class="muted small">Вопрос ' + (i + 1) + " из " + qs.length + "</p>" +
          '<div class="q-title">' + esc(q.text) + "</div>" +
          q.options.map(function (o, k) {
            return '<button class="opt" data-k="' + k + '">' + esc(o.label) + (o.hint ? "<small>" + esc(o.hint) + "</small>" : "") + "</button>";
          }).join("") + (i > 0 ? '<button class="back" id="back">← назад</button>' : ""));
        on(".opt", "click", function () {
          answers[q.id] = q.options[+this.dataset.k].value;
          if (++i < qs.length) return show();
          api("POST", "/api/users", answers).then(function (r) {
            uid = r.user_id; if (!signedIn) { try { localStorage.setItem(KEY, uid); } catch (e) {} }
            g("onboarding_done", answers); chainsScreen();
          });
        });
        on("#back", "click", function () { i--; show(); });
      }
      show();
    });
  }

  // ---------------- выбор из 3 цепочек
  function stepLabel(s) {
    if (!s) return "";
    if (s.kind === "home") return "🏠 " + esc(s.title) + " · " + s.minutes + " мин";
    return (s.kind === "club" ? "🎨 Пробное занятие: " : "📍 Выход: ") + s.options.length + " варианта рядом";
  }
  function chainsScreen() {
    h('<p class="muted">Подбираем…</p>');
    api("GET", "/api/users/" + uid + "/chains").then(function (cs) {
      h('<div class="q-title">Выберите ритм</div><p class="muted">Цель — <b>' + esc(cs[0].goal_ru) +
        "</b>. Три варианта, сколько времени вы готовы уделять.</p>" +
        cs.map(function (c) {
          return '<div class="card chain"><h3>' + esc(c.title) + "</h3><p>" + esc(c.tagline) + '</p><p class="meta">' +
            c.weeks_total + " нед. · " + c.counts.home + " игр дома · " + c.counts.place + " выходов" +
            (c.counts.club ? " · пробное занятие в кружке" : "") + '</p><p class="small">Первый шаг: ' + stepLabel(c.first_step) +
            '</p><button class="btn" data-id="' + c.chain_id + '">Выбрать</button></div>';
        }).join(""));
      on("button[data-id]", "click", function () {
        var id = this.dataset.id;
        api("POST", "/api/users/" + uid + "/chain", { chain_id: id }).then(function () { g("chain_selected", { chain: id }); planScreen(); });
      });
    }).catch(reset);
  }

  // ---------------- план по неделям
  var weekdays = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"];
  var transportNames = { transit: "Общественный транспорт", walk: "Пешком", car: "На машине" };

  function outingSummary(o) {
    var hints = { manual: "вы указали", question: "из короткого ответа", default: "по умолчанию",
      legacy_estimate: "раньше приложение предположило эту сумму", profile: "из сохранённого профиля" };
    function value(key, label) {
      var hint = hints[o.sources[key]];
      return esc(label) + (hint ? ' <span class="muted">(' + hint + ')</span>' : "");
    }
    var missing = [];
    if (o.budget_rub == null) missing.push("бюджет");
    if (o.day == null) missing.push("день");
    if (o.time == null) missing.push("время начала");
    return '<section class="card outing-summary"><h3>Условия выхода</h3><dl>' +
      '<dt>Бюджет</dt><dd>' + value("budget_rub", o.budget_rub == null ? "Не указан" : "до " + o.budget_rub + " ₽") +
      '</dd><dt>День</dt><dd>' + value("day", weekdays[o.day] || "Не указан") +
      '</dd><dt>Начало</dt><dd>' + value("time", o.time || "Не указано") +
      '</dd><dt>Дорога в одну сторону</dt><dd>' + value("transport", transportNames[o.transport]) + ', ' +
      value("max_travel_min", "до " + o.travel_limit + " мин") + '</dd></dl>' +
      (missing.length ? '<p class="small">Для точного подбора уточните ' + missing.join(", ") + '.</p>' : "") +
      '<p class="small muted">' + (plan.routing_provider === "yandex" ? "Яндекс Карты оценивают дорогу на момент расчёта" :
        "Приблизительное время по расстоянию") + (o.route_origin ? " от выбранной точки." :
        " от центра района " + esc(o.district) + ".") + '</p>' +
      '<button type="button" class="back" id="edit-outing">Изменить условия</button></section>';
  }

  function editOuting() {
    var o = plan.outing;
    microBox.innerHTML = "";
    h('<button class="back" id="back-plan">← к плану</button><h2>Условия выхода</h2>' +
      '<form class="form" id="outing-form">' +
      '<label>Бюджет на один выход, ₽<input name="budget_rub" type="number" min="0" step="1" placeholder="Не указан"></label>' +
      '<label>День выхода<select name="day"><option value="">Не указан</option>' +
      weekdays.map(function (d, i) { return '<option value="' + i + '">' + d + '</option>'; }).join("") + '</select></label>' +
      '<label>Время начала<input name="time" type="time"></label>' +
      '<p class="muted small">День и время учитываются для разовых выходов. Расписание кружка уточняется отдельно.</p>' +
      '<label>Точка отправления (необязательно)<input name="route_origin" placeholder="Широта, долгота"></label>' +
      '<p class="small muted">Можно вставить координаты ближайшего метро из карты. Пустое поле означает центр района.' +
      (plan.routing_provider === "yandex" ? ' В режиме Яндекс Карт выбранная точка передаётся Яндексу.' : '') + '</p>' +
      (navigator.geolocation ? '<button type="button" class="back" id="locate">Подставить моё местоположение</button>' : '') +
      '<label>Как добираться<select name="transport"><option value="">По умолчанию — общественный транспорт</option>' +
      Object.keys(transportNames).map(function (k) { return '<option value="' + k + '">' + transportNames[k] + '</option>'; }).join("") + '</select></label>' +
      '<label>Сколько минут готовы ехать в одну сторону?<input name="max_travel_min" type="number" min="1" step="1" placeholder="По способу передвижения"></label>' +
      '<p class="small muted">Пустые поля бюджета, дня и времени пропускаются при подборе.</p>' +
      '<button type="submit" class="btn">Сохранить условия</button><span role="status" class="small"></span></form>');
    var form = document.getElementById("outing-form");
    var original = {};
    ["budget_rub", "day", "time", "transport", "max_travel_min"].forEach(function (key) {
      var field = form.elements[key];
      field.value = o[key] == null || o.sources[key] === "default" ? "" : String(o[key]);
      original[key] = field.value;
    });
    var origin = form.elements.route_origin;
    var savedOrigin = o.route_origin ? o.route_origin.join(", ") : "";
    origin.value = savedOrigin;
    on("#locate", "click", function () {
      var button = this, status = form.querySelector("[role=status]");
      button.disabled = true;
      status.textContent = "Определяем местоположение…";
      navigator.geolocation.getCurrentPosition(function (position) {
        origin.value = position.coords.latitude.toFixed(5) + ", " + position.coords.longitude.toFixed(5);
        status.textContent = "Точка определена. Нажмите «Сохранить условия», чтобы использовать её.";
        button.disabled = false;
      }, function () {
        status.textContent = "Геолокация недоступна. Можно вставить координаты из карты.";
        button.disabled = false;
      }, {timeout: 8000});
    });
    on("#back-plan", "click", planScreen);
    on("#outing-form", "submit", function (event) {
      event.preventDefault();
      var changes = {};
      Object.keys(original).forEach(function (key) {
        var val = form.elements[key].value;
        if (val !== original[key]) {
          changes[key] = val === "" ? null : (key === "transport" || key === "time" ? val : Number(val));
        }
      });
      var point = origin.value.trim();
      if (point !== savedOrigin) {
        var coords = point.split(",").map(function (part) { return part.trim() === "" ? NaN : Number(part); });
        if (point && (coords.length !== 2 || !coords.every(Number.isFinite) ||
            Math.abs(coords[0]) > 90 || Math.abs(coords[1]) > 180)) {
          form.querySelector("[role=status]").textContent = "Введите широту и долготу через запятую, например 55.656, 37.592.";
          origin.focus();
          return;
        }
        changes.route_origin = point ? coords : null;
      }
      if (!Object.keys(changes).length) return planScreen();
      var button = form.querySelector("[type=submit]");
      button.disabled = true;
      form.querySelector("[role=status]").textContent = "Обновляем план…";
      api("PATCH", "/api/users/" + uid + "/outing", changes).then(planScreen).catch(function () {
        button.disabled = false;
        form.querySelector("[role=status]").textContent = "Не удалось сохранить условия. Попробуйте ещё раз.";
      });
    });
  }

  function planScreen() {
    api("GET", "/api/users/" + uid + "/plan").then(function (p) {
      plan = p;
      var pct = Math.round(p.progress.done / Math.max(p.progress.total, 1) * 100);
      h('<h2>' + esc(p.title) + '</h2><p class="muted">Цель: ' + esc(p.goal_ru) + " · " + esc(p.tagline) + "</p>" +
        '<div class="progress"><i style="width:' + pct + '%"></i></div><p class="small muted">Выполнено ' +
        p.progress.done + " из " + p.progress.total + "</p>" +
        (p.weeks.some(function (w) { return w.steps.some(function (s) { return s.kind !== "home"; }); }) ? outingSummary(p.outing) : "") +
        p.weeks.map(function (w) {
          return '<h3 style="margin-top:20px">Неделя ' + w.week + "</h3>" + w.steps.map(function (s) {
            return '<div class="step' + (s.done ? " done" : "") + '" data-id="' + s.id + '"><div class="ic">' +
              (s.done ? "✓" : s.kind === "home" ? "🏠" : s.kind === "club" ? "🎨" : "📍") + '</div><div><div class="t">' +
              (s.kind === "home" ? esc(s.title) : (s.kind === "club" ? "Пробное занятие в кружке" : "Семейный выход")) +
              '</div><div class="small muted">' + (s.kind === "home" ? s.minutes + " мин дома" : chosenLabel(s)) +
              "</div>" + (s.adaptation && !s.done ? '<div class="small">Игра изменена по вашему отзыву</div>' : "") +
              "</div></div>";
          }).join("");
        }).join("") +
        '<p class="small muted" style="margin-top:24px">' + esc(p.result) + "</p>" +
        (signedIn ? '<a href="/prototype/#profile">Семейный кабинет</a>' : '<button class="back" id="restart">Начать заново</button>'));
      on("#edit-outing", "click", editOuting);
      on(".step", "click", function () { stepScreen(this.dataset.id); });
      on("#restart", "click", function () { if (confirm("Сбросить профиль и начать заново?")) reset(); });
    }).catch(function (r) { if (r && r.status === 409) chainsScreen(); else reset(); });
  }

  function chosenLabel(s) {
    if (s.done && s.chosen_card_id) {
      var o = s.options.filter(function (x) { return x.card_id === s.chosen_card_id; })[0];
      return "Выбрано: " + esc(o ? o.title : "ваш вариант");
    }
    if (!s.options.length) return s.routes_unknown ? "Время в пути не подтверждено" : "Подходящих вариантов пока нет";
    return s.options.length === 1 ? "Один вариант" : "Выберите 1 из " + s.options.length;
  }

  function findStep(id) {
    for (var i = 0; i < plan.weeks.length; i++) for (var j = 0; j < plan.weeks[i].steps.length; j++)
      if (plan.weeks[i].steps[j].id === id) return plan.weeks[i].steps[j];
  }

  // ---------------- карточка шага
  function stepScreen(id) {
    var s = findStep(id);
    g("step_open", { kind: s.kind });
    if (s.kind === "home") return homeStep(s);
    return choiceStep(s);
  }

  function homeStep(s) {
    h('<button class="back" id="b">← к плану</button><h2>' + esc(s.title) + '</h2><p class="muted">' + s.minutes + " мин · подготовка ≈" +
      (s.prep_min || 0) + " мин</p>" +
      (s.adaptation ? '<p class="why">После вашего отзыва об игре «' + esc(s.adaptation.after_title) +
        '» предлагаем другой формат — ' + esc(s.adaptation.new_format.toLowerCase()) +
        '. Игру «' + esc(s.adaptation.old_title) + '» перенесли на более поздний шаг.</p>' : "") +
      "<p>" + esc(s.description) + '</p><div class="why"><b>Почему это работает:</b> ' + esc(s.why) + "</div>" +
      (s.materials.length ? "<h3>Понадобится</h3><ul>" + s.materials.map(function (m) { return "<li>" + esc(m) + "</li>"; }).join("") + "</ul>" : "") +
      "<h3>Как провести</h3><ol>" + s.steps.map(function (m) { return "<li>" + esc(m) + "</li>"; }).join("") + "</ol>" +
      (s.done ? '<p class="muted">Уже выполнено ✓</p>' :
        '<h3>Как прошло?</h3><button class="btn" id="ok" style="width:100%;margin-bottom:8px">Сделали, ребёнку понравилось</button>' +
        '<button class="btn btn-ghost" id="meh" style="width:100%">Сделали, но не зашло</button>') +
      (s.is_demo ? '<p class="demo-note">Демо-карточка: содержание на проверке у команды.</p>' : ""));
    on("#b", "click", planScreen);
    function done(liked) {
      var buttons = [document.getElementById("ok"), document.getElementById("meh")];
      buttons.forEach(function (b) { b.disabled = true; });
      api("POST", "/api/users/" + uid + "/steps/done", { step_id: s.id, card_id: s.card_id, liked: liked })
        .then(function () { g("step_done", { kind: "home", liked: liked }); planScreen(); })
        .catch(function (r) {
          if (r.status === 409) {
            alert("Игра в плане изменилась. Проверьте обновлённый шаг.");
            return planScreen();
          }
          buttons.forEach(function (b) { b.disabled = false; });
          alert("Не удалось сохранить ответ. Попробуйте ещё раз.");
        });
    }
    on("#ok", "click", function () { done(true); });
    on("#meh", "click", function () { done(false); });
  }

  // Выход/кружок: top-3 + короткая оценка (3 закрытых вопроса + 1 открытый)
  function choiceStep(s) {
    if (s.done || !s.options.length) {
      var message = s.done ? chosenLabel(s) : (s.routes_unknown ?
        "Для части мест не удалось подтвердить время в пути по Яндекс Картам. Попробуйте открыть план позже." :
        plan.reviewed_revision ? "Пока нет подтверждённого варианта на эту неделю с вашими условиями." :
        "Для этой недели и вашего профиля пока нет доступного варианта.");
      h('<button class="back" id="b">← к плану</button><h2>' +
        (s.kind === "club" ? "Пробное занятие в кружке" : "Куда сходить") + '</h2><p>' + message + '</p>' +
        (s.done ? "" : '<button class="btn" id="edit-outing">Изменить условия</button>'));
      on("#edit-outing", "click", editOuting);
      on("#b", "click", planScreen);
      return;
    }
    var fb = { ratings: {}, chosen: null, skills_useful: null };
    function stars(name, key) {
      return '<div class="stars" data-name="' + name + '" data-key="' + (key || "") + '">' + [1, 2, 3, 4, 5].map(function (n) {
        return '<button type="button" data-v="' + n + '">' + n + "★</button>";
      }).join("") + "</div>";
    }
    h('<button class="back" id="b">← к плану</button><h2>' + (s.kind === "club" ? "Пробное занятие в кружке" : "Куда сходить") +
      '</h2>' +
      (s.routes_unknown ? '<p class="small muted">Показаны места с подтверждённым временем в пути. Для части мест маршрут недоступен.</p>' : "") +
      (plan.routing_provider === "yandex" ? '<p class="small muted">Время в пути по Яндекс Картам на момент расчёта ' +
        (plan.outing.route_origin ? "от выбранной точки" : "от центра района " + esc(plan.outing.district)) + '.</p>' : "") +
      s.options.map(function (o, i) {
        return '<div class="card" style="margin-bottom:12px"><h3>' + (i + 1) + ". " + esc(o.title) + "</h3><p>" + esc(o.description) +
          '</p><ul class="reasons">' + o.reasons.map(function (r) { return "<li>" + esc(r) + "</li>"; }).join("") + "</ul>" +
          '<div class="why">' + esc(o.why) + "</div>" +
          (o.is_demo ? "" : '<p>' + esc(o.address) + (Number.isFinite(o.lat) && Number.isFinite(o.lon) ?
            ' · <a target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps/dir/?api=1&amp;destination=' +
            o.lat + ',' + o.lon + '">Построить маршрут</a>' : '') + (o.arrival ? '<br>' + esc(o.arrival) : '') + (o.osm_id ? ' · <a href="https://www.openstreetmap.org/' +
            esc(o.osm_id) + '">© OpenStreetMap contributors</a>' : '') + ' · ' +
            (o.event_date ? 'Сеанс ' + esc(o.event_date.split("-").reverse().join(".")) + ' в ' + esc(o.time_from) +
              ' (МСК). Наличие билетов уточните у организатора.' :
              esc(o.visit_days) + ', начало с ' + esc(o.time_from) + ' до ' + esc(o.time_to)) +
            '</p><p class="small"><a href="' + esc(o.source_url) + '">Описание у организатора</a> · ' +
            '<a href="' + esc(o.terms_url) + '">Цены и часы работы</a></p><p class="small muted">Проверено ' +
            esc(o.verified_at) + '. Карточка действует до ' + esc(o.valid_until) + ' включительно.</p>') +
          '<p class="small muted">Насколько подходит вашей ситуации?</p>' + stars("rate", o.card_id) +
          '<button class="opt" data-choose="' + o.card_id + '">Выбираю этот вариант</button>' +
          (o.is_demo ? '<p class="demo-note">Демо-карточка: адрес и цена условные.</p>' : "") + "</div>";
      }).join("") +
      '<button class="opt" data-choose="none">Ни один не подходит</button>' +
      '<div class="card"><p class="small">Насколько полезно видеть, какие качества развивает активность?</p>' + stars("skills") +
      '<p class="small">Чего не хватило? (необязательно)</p><textarea id="cm" rows="2"></textarea>' +
      '<button class="btn" id="send" style="width:100%;margin-top:12px" disabled>Отправить и отметить</button></div>');
    on("#b", "click", planScreen);
    on(".stars button", "click", function () {
      var box = this.parentNode, v = +this.dataset.v;
      Array.prototype.forEach.call(box.children, function (b) { b.classList.toggle("sel", +b.dataset.v <= v); });
      if (box.dataset.name === "rate") fb.ratings[box.dataset.key] = v; else fb.skills_useful = v;
    });
    on("[data-choose]", "click", function () {
      Array.prototype.forEach.call(root.querySelectorAll("[data-choose]"), function (b) { b.classList.remove("sel"); });
      this.classList.add("sel"); fb.chosen = this.dataset.choose;
      document.getElementById("send").disabled = false;
    });
    on("#send", "click", function () {
      var selected = s.options.find(function (o) { return o.card_id === fb.chosen; });
      fb.review_version = selected && selected.review_version;
      fb.step_id = s.id; fb.comment = document.getElementById("cm").value || null;
      api("POST", "/api/users/" + uid + "/feedback", fb).then(function () {
        g("feedback_sent", { chosen: fb.chosen === "none" ? "none" : "option" });
        if (fb.chosen && fb.chosen !== "none")
          return api("POST", "/api/users/" + uid + "/steps/done", { step_id: s.id, card_id: fb.chosen, review_version: fb.review_version });
      }).then(planScreen).catch(function (r) {
        if (r.status === 409) {
          alert("Условия посещения изменились. Проверьте обновлённый план.");
          return planScreen();
        }
        alert("Не удалось сохранить ответ. Попробуйте ещё раз.");
      });
    });
  }

  // ---------------- прогрессивный профиль: 1 вопрос да/нет при повторном входе
  function micro(q, then) {
    microBox.innerHTML = '<div class="micro"><b>Один вопрос, чтобы подбирать точнее</b><p>' + esc(q.text) +
      '</p><div class="row"><button class="btn" data-y="1">Да</button><button class="btn btn-ghost" data-y="0">Нет</button></div>' +
      '<button class="back" data-skip="1">Пропустить</button></div>';
    Array.prototype.forEach.call(microBox.querySelectorAll("button"), function (b) {
      b.addEventListener("click", function () {
        microBox.innerHTML = "";
        if (b.dataset.skip) return;
        api("POST", "/api/users/" + uid + "/answer", { question_id: q.id, yes: b.dataset.y === "1" })
          .then(function () { g("micro_answer", { q: q.id }); then(); });
      });
    });
  }

  function reset() {
    if (signedIn) { h('<p>Не удалось открыть семейный план.</p><a href="/plan">Повторить</a> · <a href="/prototype/?from=beta#login">Войти в аккаунт</a>'); return; }
    try { localStorage.removeItem(KEY); } catch (e) {}
    uid = null; onboarding();
  }

  // ---------------- старт
  api("GET", "/api/family/session").then(function (account) {
    signedIn = Boolean(account.owner);
    if (signedIn) uid = account.beta_uid;
    if (!uid) return onboarding();
    return api("POST", "/api/users/" + uid + "/visit").then(function (v) {
      var next = v.chain_id ? planScreen : chainsScreen;
      next();
      if (v.micro_question && v.visits >= 2) micro(v.micro_question, next);
    }).catch(reset);
  }).catch(function () { h('<p>Не удалось загрузить профиль.</p><a href="/plan">Повторить</a>'); });
})();
