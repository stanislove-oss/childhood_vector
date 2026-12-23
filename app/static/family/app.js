import { esc, icon, link, back, button, request, toast, options, row, panel, showDialog, title } from "./ui.js";
import { resultsView, venueView, placeRow, leisureView, chooseView, showReason, showAbout, examples } from "./places.js";

const screen = document.querySelector("#screen");
const nav = document.querySelector("nav");
const dialog = document.querySelector("dialog");
const tabs = [
  ["home", "house", "Главная"], ["games", "gamepad-2", "Игры"],
  ["leisure", "map-pin", "Досуг"], ["profile", "user", "Профиль"]
];
let data, account, allGames, pendingOrigin;
let selection = { kind: "place", skill: "curiosity", places: [], rated: null };
let lastPage = "home", resultOffset = 0, focusVenue, completed;
const pending = new Map();
const details = new Map();
let matches = [];
const dashboard = (path = "", body, method) => request("/api/dashboard" + path, body, method);

async function refresh() {
  data = await dashboard();
  allGames = data.games.flatMap(skill => skill.games.map(game => ({...game, skill})));
}

function progress() {
  const { games, outings, visits_weekly } = data.settings;
  const gameText = games ? `${data.game_count} из ${games} за неделю` : `${data.game_count} за неделю · без цели`;
  const visitText = visits_weekly ? `${data.visit_count} из ${visits_weekly} за неделю` : outings ? `${data.visit_count} из 1 за ${outings === 2 ? "2 недели" : "неделю"}` : `${data.visit_count} за неделю · без цели`;
  const ring = (radius, ratio, color, track) => `
    <circle cx="80" cy="80" r="${radius}" stroke="${track}"/>
    ${ratio > 0 ? `<circle cx="80" cy="80" r="${radius}" pathLength="100" stroke="${color}"
      stroke-linecap="round" stroke-dasharray="${Math.min(1,ratio)*100} 100"/>` : ""}`;
  return `<section class="glass"><h2>Прогресс</h2><div class="progress">
    <svg class="rings" viewBox="0 0 160 160" fill="none" stroke-width="9" aria-hidden="true">
      ${ring(73, games ? data.game_count/games : 0, "var(--orange)", "#f7d7c1")}
      ${ring(48, visits_weekly ? data.visit_count/visits_weekly : outings ? data.visit_count : 0, "var(--green)", "#e5dfc4")}
    </svg>
    <div class="legend">
      <div class="inline"><i class="dot" style="background:var(--orange)"></i><div><strong>Игры дома</strong><small>${gameText}</small></div></div>
      <div class="inline"><i class="dot" style="background:var(--green)"></i><div><strong>Досуг</strong><small>${visitText}</small></div></div>
    </div></div></section>`;
}

function home() {
  const game = allGames.find(g => g.id===data.next.id);
  const last = data.saved.find(p => data.visited.includes(p.id));
  const place = data.settings.confirmed && data.suggestion?.verified ? data.suggestion : null;
  return `<header class="inline"><h1>Главная</h1>${link("rhythm","Наш ритм","pill compact")}</header>
    <div class="home-grid">${progress()}
      <section class="glass"><h2>Во что поиграть</h2>
        ${game ? `<div class="inline quick">${icon("gamepad-2")}<div><strong>${esc(game.title)}</strong>
          <small>${game.minutes} мин · ${esc(game.skill.title)}</small></div></div>
        <p>${esc(game.summary)}</p>
        <p class="note">${esc(data.next.reason)}</p>
        ${link("game/"+game.id, "Открыть игру", "primary compact fit")}` :
        `<p>${esc(data.next.reason)}</p>${link("games","Выбрать игру","primary")}`}
      </section>
      <section class="glass"><h2>Новые места</h2>
        <div class="inline quick"><span class="done">${icon("map-pin")}</span><b>${last ? "Были · "+esc(last.title) : "Первый выход ещё впереди"}</b></div>
        <div class="next-place">Куда ещё сходить
          ${place ? link("venue/"+encodeURIComponent(place.id), `<span class="flex"><strong>${esc(place.title)}</strong><small>${place.verified ? "Проверенная программа" : "Справочник · программа не подтверждена"}</small></span>Смотреть ${icon("chevron-right")}`, "row") :
          link("leisure","Найти место "+icon("chevron-right"),"row between")}
        </div>
      </section>
    </div>`;
}

function gameRow(game) {
  return link("game/"+game.id, `<span class="symbol large">${icon("gamepad-2")}</span>
    <div class="copy"><strong>${esc(game.title)}</strong><small>${game.minutes} мин</small>${esc(game.summary)}</div>
    ${data.played.includes(game.id) ? '<span aria-label="Сыграли" class="done">'+icon("check")+'</span>' : icon("chevron-right","end")}`, "row");
}

function gameList(query = "") {
  if (!query) return data.games.map(s => link("skill/"+s.id,
    `<span class="symbol" style="color:${s.color}">${icon(s.icon)}</span>${esc(s.title)}${icon("chevron-right","end")}`,"row skill")).join("");
  return allGames.filter(g => [g.title, g.summary, g.skill.title].some(v => v.toLowerCase().includes(query))).map(gameRow).join("")
    || "<p>Ничего не нашли. Попробуйте другое название или навык.</p>";
}

function games() {
  return title("Игры","600 домашних игр для детей 4–6 лет") + `
    <label class="search">${icon("search")}<input type="search" id="search" aria-label="Найти игру" placeholder="Найти игру"></label>
    <div class="between" style="margin:14px 5px"><h2 id="game-heading">По навыкам</h2><small>${data.games.length} навыков</small></div>
    <div class="catalog list" id="catalog">${gameList()}</div>
    <a href="/static/family/catalog.html" download="Вектор детства — 600 игр.html" class="pill full">Скачать каталог для игры без интернета</a>`;
}

function skillView(skill) {
  const total = skill.games.length;
  const count = skill.games.filter(g => data.played.includes(g.id)).length;
  return title(skill.title,skill.intro,back("games","Игры")) + `<div class="stack">
     <section class="glass goal">Сыграли в ${count} из ${total} ${total === 1 ? "игры" : "игр"}
      <div class="track"><i style="width:${count/total*100}%"></i></div></section>
      ${skill.games.map(gameRow).join("")}</div>`;
}

function gameView(game) {
  if (!details.has(game.id)) {
    dashboard("/games/"+game.id).then(card=>{
      details.set(game.id,card);
      if (location.hash==="#game/"+game.id) render();
    }).catch(()=>{if(location.hash==="#game/"+game.id) screen.innerHTML=back("games","Игры")+button("retry","Повторить загрузку","pill")});
    return '<p role="status">Открываем игру…</p>';
  }
  const g = details.get(game.id);
  return title(g.title, `${g.minutes} мин · ${game.skill.title}`,back("skill/"+game.skill.id,game.skill.title)) +
    `<div class="game stack">
      ${panel("Во что играем",g.description,"gamepad-2")}
      ${panel("Что понадобится",g.materials,"file")}
      ${panel("Подготовка",g.setup)}
      <section class="glass"><h2>Как играть</h2><ol>
        ${g.steps.map(step=>`<li>${esc(step).replace(/«([^»]+)»/g,"<strong>«$1»</strong>")}</li>`).join("")}
      </ol><small>${esc(g.duration_explanation)}</small></section>
      ${panel("Зачем играть",g.skill_rationale)}
      <details class="glass"><summary>Что говорят исследования</summary>
      <p>${esc(g.source_notes)}</p>
      ${g.sources.map(s=>`<p><a class="underline" href="${esc(s.url)}" rel="noopener noreferrer" target="_blank">${esc(s.title)}</a></p>`).join("")}</details>
      ${completed===game.id ? `<section class="glass"><h2>Игра записана</h2><p>${esc(data.next.reason)}</p>
       ${link("home","На главную","primary full")}${button("repeat","Начать новую партию","pill full")}</section>` :
       button("played",data.today.includes(game.id)?"Сыграли ещё раз":"Мы сыграли","primary center",game.id)}
    </div>`;
}

function rhythm() {
  const s = data.settings;
  return title("Наш ритм","Считаем занятия с понедельника по воскресенье по Москве.",back("profile","Профиль")) + `
    <form class="stack details" id="rhythm">
      <section class="glass">
        <label>Игры в неделю<input required type="number" min="1" max="14" name="games" value="${s.games||3}"></label>
        <label>Выходы в неделю<input required type="number" min="1" max="14" name="visits_weekly" value="${s.visits_weekly||1}"></label>
        <p class="note">От 1 до 14. Каждую новую игру и каждый визит отмечайте отдельно.</p>
      </section>
      <button class="primary center" type="submit">Сохранить</button>
    </form>`;
}

function profile() {
  const family = account.owner;
  const history = data.saved.filter(p => data.visited.includes(p.id));
  return title("Профиль", family ? account.plan.name : "Гостевой профиль на этом устройстве") + `
    <div class="stack">
      ${row("rhythm","Наш ритм","calendar-days","Цели для игр и новых мест")}
      ${row("settings","Условия подбора","map-pin",data.settings.origin?.label || "От центра района · "+data.settings.district)}
      ${row("favorites","Избранное","star","Места и секции")}
      ${data.history.length ? `<details class="glass"><summary>Последние игры</summary>${data.history.map(g=>`<p>${esc(g.title)}<small>${esc(g.day)} · ${esc(g.version || "Ранняя версия")}</small></p>`).join("")}</details>` : ""}
      ${data.dismissed.length ? `<details class="glass"><summary>Скрытые места</summary>${data.dismissed.map(p=>button("restore","Вернуть · "+esc(p.title),"row",p.id)).join("")}</details>` : ""}
      ${family ? button("logout",icon("log-out")+"Выйти из аккаунта","pill full") :
        `<div class="glass"><h2>Семейный аккаунт</h2><p>Войдите, чтобы видеть прогресс на другом устройстве.</p>
          <div class="actions quick">${link("login","Войти","pill")}${link("register","Создать аккаунт","primary")}</div></div>`}
      ${history.length ? "<h2>Уже были</h2>"+history.map(p=>placeRow(p)).join("") : ""}
      <a class="row" href="/#join">${icon("mail")}Скоро запускаемся · Записаться ${icon("arrow-up-right","end")}</a>
    </div>`;
}

function auth(page) {
  const register = page === "register", reset = page === "forgot";
  const confirm = account.mail_mode !== "off" && (register || reset);
  const heading = reset ? "Восстановление пароля" : register ? "Создать аккаунт" : "Вход";
  const action = reset ? "Сохранить пароль" : register ? "Зарегистрироваться" : "Войти";
  return title(heading,"",reset ? back("login","Вход") : back("profile","Профиль")) + `
    <form class="glass details" id="auth" data-page="${page}">
      ${register ? '<label>Название семьи<input required name="name" maxlength="48" autocomplete="nickname"></label>' : ""}
      <label>Электронная почта<input name="email" type="email" autocomplete="email" maxlength="254" required></label>
      <label ${reset ? "hidden" : ""}>${reset ? "Новый пароль" : "Пароль"}<input name="password" type="password" maxlength="200"
        ${register || reset ? 'minlength="10" placeholder="От 10 символов" autocomplete="new-password"' : 'autocomplete="current-password"'}
        ${reset ? "disabled" : ""} required></label>
      ${register ? '<p class="note">Перенесём избранное, настройки и прогресс гостя в новый аккаунт.</p>' :
        reset ? '<p class="note">Введите почту, которую указали при регистрации. После смены пароля нужно будет войти заново на всех устройствах.</p>' :
        '<p class="note">После входа откроются данные аккаунта. Гостевой профиль останется отдельно.</p>'}
      <div id="verification" hidden>
        <p role="status" class="note"></p>
        <label>Код из письма<input name="code" autocomplete="one-time-code" inputmode="numeric" pattern="[0-9]{8}"
          placeholder="8 цифр" maxlength="8" required disabled></label>
        ${button("resend","Запросить код ещё раз","pill compact quick")}
      </div>
      <button class="primary full quick" type="submit" data-action-label="${action}">${confirm ? "Получить код" : action}</button>
      ${page === "login" && account.mail_mode !== "off" ? link("forgot","Забыли пароль?","back fit quick") : ""}
      ${page === "login" ? link("register","Создать аккаунт","back fit quick") : register ? link("login","Уже есть аккаунт? Войти","back fit quick") : ""}
    </form>`;
}

async function sendCode(form) {
  const {email, code, password} = form.elements;
  if (!email.reportValidity()) return;
  const reset = form.dataset.page === "forgot";
  const address = email.value;
  await request("/api/family/email-code",{email:address, purpose: reset ? "reset" : "verify"});
  if (!form.isConnected || email.value !== address) return;
  const box = form.querySelector("#verification");
  box.hidden = password.parentElement.hidden = password.disabled = code.disabled = false;
  code.value = "";
  const status = box.querySelector("[role=status]");
  status.textContent = (reset ? "Если аккаунт существует, на почту придёт код. " : "Подтвердите почту кодом из письма. ") +
    "Код действует 10 минут.";
  if (account.mail_mode === "mailpit")
    status.insertAdjacentHTML("beforeend",' <a href="http://127.0.0.1:8025/" target="_blank" rel="noopener noreferrer">Открыть тестовую почту</a>');
  const submit = form.querySelector("[type=submit]");
  submit.textContent = submit.dataset.actionLabel;
  const resend = box.querySelector("button");
  const readyAt = Date.now() + 60000;
  function updateResend() {
    if (!form.isConnected || box.hidden || email.value !== address) return;
    const seconds = Math.ceil((readyAt - Date.now()) / 1000);
    resend.toggleAttribute("data-waiting", seconds > 0);
    resend.disabled = seconds > 0;
    resend.textContent = seconds > 0 ? "Новый код через " + seconds + " с" : "Запросить код ещё раз";
    if (seconds > 0) setTimeout(updateResend, 1000);
  }
  updateResend();
  (reset && !password.value ? password : code).focus();
}

function settings() {
  const s = data.settings;
  pendingOrigin = s.origin;
  const select = (name, choices, value) => `<select name="${name}">${choices.map(([k,v]) =>
    `<option value="${esc(k)}" ${k === value ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>`;
  return title("Условия подбора","",back("profile","Профиль")) + `
    <div class="stack details">
      <section class="glass">
        <h2>Откуда едем</h2>
        <div id="origin"></div>
        <form id="address">
          <label>Улица и дом<input name="query" minlength="3" maxlength="150" required placeholder="Например, Вавилова, 57" autocomplete="off"></label>
          <p class="muted">${data.external ? "Укажите адрес без квартиры. Для поиска и уточнения координат выбранного дома отправим адрес в DaData." : "Доступны только адреса из справочника площадок. Если дома нет в списке, выберите район."}</p>
          <button class="pill compact" type="submit">Найти</button>
          <div id="address-status" role="status"></div>
          <div id="matches" class="stack"></div>
        </form>
      </section>
      <form id="settings" class="glass">
        <h2>Когда удобно</h2>
        <label>День в ближайшие 7 дней${select("day",[["","Любой"],...["Понедельник","Вторник","Среда","Четверг","Пятница","Суббота","Воскресенье"].map((d,i)=>[i,d])],s.day??"")}</label>
        <label>Время начала по Москве<input type="time" name="time" value="${s.time||""}"></label>
        <p class="note">Без времени подойдёт любое начало по расписанию. Пустой бюджет снимает ограничение, 0 ₽ оставляет бесплатные программы.</p>
        <label>Район, если адрес не выбран${select("district",data.districts.map(d=>[d,d]),s.district)}</label>
        <label>Возраст ребёнка${select("age",[[4,"4 года"],[5,"5 лет"],[6,"6 лет"]],s.age)}</label>
        <label>Как добираемся${select("transport",[["walk","Пешком"],["transit","На транспорте"],["car","На машине"]],s.transport)}</label>
        <div class="two"><label>Дорога, мин<input type="number" name="limit" min="1" max="180" placeholder="По умолчанию" value="${s.limit ?? ""}"></label>
          <label>За выход, ₽<input type="number" name="budget" min="0" max="1000000" placeholder="Без лимита" value="${s.budget ?? ""}"></label></div>
        <p class="note">По умолчанию пешком до 25 минут, на транспорте до 40, на машине до 30. Цену проверяем только у подтверждённых программ.</p>
        <button type="submit" class="primary full">Сохранить</button>
      </form>
    </div>`;
}

function originInfo() {
  document.querySelector("#origin").innerHTML = pendingOrigin
    ? `<p>${esc(pendingOrigin.label)}</p>${button("clear","Убрать адрес","underline note")}`
    : '<p class="muted">Считаем от центра выбранного района.</p>';
}

async function chooseAddress(match) {
  const form = document.querySelector("#address");
  const status = form.querySelector("#address-status");
  if (match?.unrestricted_value) {
    const save = document.querySelector("#settings [type=submit]");
    const origin = document.querySelector("#origin");
    const lock = busy => {
      save.disabled = busy;
      origin.inert = busy;
      form.querySelector("#matches").inert = busy;
      form.elements.query.disabled = busy;
      form.querySelector("[type=submit]").disabled = busy;
    };
    lock(true);
    status.textContent = "Уточняем координаты дома…";
    try {
      match = await dashboard("/address/resolve", {unrestricted_value:match.unrestricted_value});
    } catch (error) {
      status.textContent = error.message;
      return;
    } finally {
      lock(false);
    }
    if (!form.isConnected) return;
  }
  pendingOrigin = match;
  matches = [];
  form.querySelector("#matches").replaceChildren();
  status.textContent = "";
  form.reset();
  originInfo();
  toast("Нажмите «Сохранить» внизу страницы");
}

function currentVenue() {
  const key = location.hash.split("/")[1];
  return [...selection.places, ...data.saved, data.suggestion, ...examples].find(p => p && encodeURIComponent(p.id)===key);
}

let venueSource = "home";
function render(reset = true) {
  if (!data || !account) return;
  matches = [];
  if (reset) document.querySelector("#toast").hidden = true;
  dialog.close();
  const [page, id] = (location.hash.slice(1) || "home").split("/");
  let tab = "home", html;
  if (["games","skill","game"].includes(page)) {
    tab = "games";
    const skill = data.games.find(s=>s.id===id);
    const game = allGames.find(g=>g.id===id);
    html = page==="skill" && skill ? skillView(skill) : page==="game" && game ? gameView(game) : games();
  } else if (["rhythm","profile","settings","login","register","forgot"].includes(page)) {
    tab = "profile";
    html = page==="rhythm" ? rhythm() : page==="settings" ? settings() :
      (page==="login" || page==="register" || page==="forgot" && account.mail_mode!=="off") && !account.owner ?
        auth(page) : profile();
  } else if (["leisure","favorites","choose","results","venue","example"].includes(page)) {
    tab = "leisure";
    if (page === "choose") {
      selection.kind = id==="club" ? "club" : "place";
      html = chooseView(data,selection);
    } else if (page==="results" || page==="example") {
      html = page==="results" && !selection.ready ? chooseView(data,selection) : resultsView(data,selection,page==="example");
    } else if (page==="venue" && currentVenue()) {
      if (lastPage !== "venue") venueSource = lastPage;
      if (currentVenue().example) venueSource = "example";
      html = venueView(currentVenue(),data,venueSource);
    } else html = leisureView(data,page==="favorites");
  } else html = home();
  const returning = page==="results" && lastPage==="venue";
  if (page!=="game") completed=null;
  lastPage = page;
  screen.innerHTML = html;
  if (page==="settings") originInfo();
  nav.innerHTML = tabs.map(([target,symbol,name]) =>
    `<a href="#${target}" ${tab===target?'aria-current="page"':""}>${icon(symbol)}${name}</a>`).join("");
  document.title = (screen.querySelector("h1")?.textContent || "Главная")+" · Вектор детства";
  if (reset) {
    if (returning) {
      if (selection.directoryOpen && screen.querySelector("details")) screen.querySelector("details").open=true;
      const row = [...screen.querySelectorAll("a")].find(a=>a.hash===focusVenue);
      (row||screen).focus({preventScroll:true});
      window.scrollTo(0,resultOffset);
    } else {
      window.scrollTo(0,0);
      screen.focus({preventScroll:true});
    }
  }
}

function navigate(destination,message) {
  window.addEventListener("hashchange",()=>toast(message),{once:true});
  location.hash = destination;
}

async function record(item,action,reasons=[],preference=null) {
  const key = action+":"+item;
  if (["played","visited"].includes(action) && !pending.has(key))
    pending.set(key,{session_id:crypto.randomUUID(),preference});
  await dashboard("/action",{item,action,reasons,...pending.get(key)});
  await refresh();
  pending.delete(key);
}

async function reject(reasons) {
  const p = currentVenue();
  await record(p.id,"dismissed",reasons);
  selection.places = selection.places.filter(v=>v.id!==p.id);
  dialog.close();
  navigate(venueSource,"Учтём при следующем подборе");
}

async function click(action,value) {
  if (action==="resend") {
    await sendCode(screen.querySelector("#auth"));
  } else if (action==="logout-confirm") {
    await request("/api/family/logout",{});
    location.reload();
  } else if (action==="played") {
    showDialog("Что предложить в следующий раз?",`<p class="muted">Сохраним одну завершённую игру. Вы сможете сразу вернуться на главную.</p>
      <div class="stack">${button("same","Ещё игру на тот же навык","primary",value)}
      ${button("shorter","В следующий раз покороче","pill",value)}
      ${button("finish","Просто отметить игру","underline",value)}</div>`);
  } else if (["same","shorter","finish"].includes(action)) {
    await record(value,"played",[],action==="finish"?null:action);
    completed=value;
    render(false);
    window.scrollTo(0,document.body.scrollHeight);
  } else if (action==="repeat") {
    completed=null;
    render();
  } else if (action==="restore") {
    await record(value,"restore");
    render(false);
  } else if (action==="star") {
    const starred = data.starred.includes(value);
    await record(value,starred ? "unstar" : "starred");
    render(false);
    toast(starred ? "Убрали из избранного" : "Добавили в избранное");
  } else if (action==="visit") {
    showDialog("Записать посещение?",`<p class="muted">Каждый новый визит учитывается отдельно.</p>${button("confirm-visit","Да, мы здесь были","primary full",value)}`);
  } else if (action==="confirm-visit") {
    await record(value,"visited");
    navigate("home","Посещение отмечено");
  } else if (action==="reject") showReason();
  else if (action==="about") showAbout(currentVenue());
  else if (action==="close") dialog.close();
  else if (action==="skip") await reject([]);
  else if (action==="rate") {
    const {kind, skill, places} = selection;
    const useful = value==="yes";
    await dashboard("/rating",{kind, skill, items:selection.verified,selection_id:selection.selection_id,useful});
    selection.rated = useful;
    render(false);
  } else if (action==="clear" || action==="address") {
    await chooseAddress(action==="clear" ? null : matches[Number(value)]);
  } else if (action==="logout") {
    showDialog("Выйти из профиля?",`<p class="muted">История сохранится в аккаунте.</p>${button("logout-confirm","Выйти","primary full")}${button("close","Остаться","pill full")}`);
  } else if (action==="retry") location.reload();
}

async function submit(form) {
  const fields = new FormData(form);
  const values = Object.fromEntries(fields);
  if (form.id==="auth") {
    const page = form.dataset.page;
    if (account.mail_mode !== "off" && page !== "login" && !values.code) return sendCode(form);
    const payload = {email:values.email,password:values.password,code:values.code};
    if (page==="forgot") {
      await request("/api/family/reset-password",payload);
      navigate("login","Пароль изменён. Войдите с новым паролем.");
      return;
    }
    if (page==="register") Object.assign(payload,{plan:{name:values.name.trim()},import_guest:true});
    const result = await request("/api/family/"+page,payload);
    if (result.verification_required) return sendCode(form);
    location.replace("#profile");
    location.reload();
  } else if (form.id==="choose") {
    const {kind} = selection;
    const skill = values.skill;
    const submit = form.querySelector("[type=submit]");
    const old = submit.textContent;
    submit.textContent = "Подбираем…";
    try {
      const result = await dashboard("/selection",{kind,skill});
      if (!form.isConnected) return;
      selection = {kind,skill,...result,verified:result.places.filter(p=>p.verified).map(p=>p.id),rated:null,ready:true};
      if (location.hash==="#results") render();
      else location.hash = "results";
    } finally {submit.textContent = old;}
  } else if (form.id==="reasons") await reject(fields.getAll("reason"));
  else if (form.id==="address") {
    const container = form.querySelector("#matches");
    const status = form.querySelector("#address-status");
    matches = [];
    container.replaceChildren();
    status.textContent = "Ищем адрес…";
    try {
      const found = await dashboard("/address",{query:values.query.trim()});
      if (!form.isConnected || form.elements.query.value !== values.query) return;
      matches = found;
      status.textContent = matches.length ? "Выберите дом" :
        "Адрес не найден. Уточните улицу и номер дома или выберите район.";
      container.innerHTML = matches.map((v,i)=>button("address",esc(v.label),"row",i)).join("");
    } catch(error) { status.textContent = error.message; }
  } else if (form.id==="rhythm" || form.id==="settings") {
    const changes = form.id==="rhythm" ? {games:+values.games,visits_weekly:+values.visits_weekly} :
      {confirmed:true, day:values.day===""?null:+values.day,time:values.time||null,district:values.district, age:+values.age, origin:pendingOrigin,transport:values.transport,
        limit:values.limit ? +values.limit : null, budget:values.budget ? +values.budget : null};
    await dashboard("/settings",changes,"PATCH");
    await refresh();
    if (form.id === "settings") { selection.ready = false; selection.places = []; }
    navigate(form.id==="rhythm" ? "home" : "leisure","Сохранено");
  }
}

async function run(control, fn) {
  if (control.disabled) return;
  control.disabled = true;
  try { await fn(); }
  catch(error) {
    const message = error instanceof TypeError ? "Проверьте соединение и повторите попытку." : error.message;
    if (dialog.open) {
      dialog.querySelector(".muted").textContent = message;
    } else toast(message);
  } finally {
    if (!control.hasAttribute("data-waiting")) control.disabled=false;
  }
}

document.addEventListener("click", event=>{
  const venue = event.target.closest('a[href^="#venue/"]');
  if (venue && lastPage==="results") {
    resultOffset=window.scrollY;
    focusVenue=venue.hash;
    selection.directoryOpen=!!screen.querySelector("details[open]");
  }
  const btn = event.target.closest("button[data-action]");
  if (btn) run(btn,()=>click(btn.dataset.action,btn.dataset.value));
});
document.addEventListener("submit", event=>{
  event.preventDefault();
  const form = event.target;
  run(form.querySelector("[type=submit]"),()=>submit(form));
});
screen.addEventListener("input",event=>{
  const form = event.target.form;
  if (form?.id === "auth" && event.target.name === "email" && !form.elements.code.disabled) {
    form.elements.code.disabled = form.querySelector("#verification").hidden = true;
    if (form.dataset.page === "forgot") {
      form.elements.password.disabled = form.elements.password.parentElement.hidden = true;
      form.elements.password.value = "";
    }
    form.querySelector("[type=submit]").textContent = form.dataset.page === "login" ? "Войти" : "Получить код";
  }
  if (event.target.form?.id === "address") {
    matches = [];
    document.querySelector("#matches").replaceChildren();
    document.querySelector("#address-status").textContent = "";
  }
  if (event.target.id !== "search") return;
  const query = event.target.value.trim().toLowerCase();
  document.querySelector("#game-heading").textContent = query ? "Результаты" : "По навыкам";
  document.querySelector("#catalog").innerHTML = gameList(query);
});

window.addEventListener("hashchange",()=>render());
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(()=>{});
async function start() {
  try {
    account = await request("/api/family/session");
    await refresh();
    render();
  } catch {
    screen.innerHTML = `<section class="glass stack"><h1>Не удалось загрузить профиль</h1>
      <p>Проверьте подключение и повторите попытку.</p>${button("retry","Повторить","primary")}</section>`;
  }
}
start();
