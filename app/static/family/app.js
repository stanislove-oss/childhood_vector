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
let lastPage = "home";
let matches = [];
const dashboard = (path = "", body, method) => request("/api/dashboard" + path, body, method);

async function refresh() {
  data = await dashboard();
  allGames = data.games.flatMap(skill => skill.games.map(game => ({...game, skill})));
}

function progress() {
  const { games, outings } = data.settings;
  const gameText = games ? `${data.game_count} из ${games} за неделю` : `${data.game_count} за неделю · без цели`;
  const visitText = outings ? `${data.visit_count} из 1 за ${outings === 2 ? "2 недели" : "неделю"}` : `${data.visit_count} за неделю · без цели`;
  const ring = (radius, ratio, color, track) => `
    <circle cx="80" cy="80" r="${radius}" stroke="${track}"/>
    ${ratio > 0 ? `<circle cx="80" cy="80" r="${radius}" pathLength="100" stroke="${color}"
      stroke-linecap="round" stroke-dasharray="${Math.min(1,ratio)*100} 100"/>` : ""}`;
  return `<section class="glass"><h2>Прогресс</h2><div class="progress">
    <svg class="rings" viewBox="0 0 160 160" fill="none" stroke-width="9" aria-hidden="true">
      ${ring(73, games ? data.game_count/games : 0, "var(--orange)", "#f7d7c1")}
      ${ring(48, outings ? data.visit_count : 0, "var(--green)", "#e5dfc4")}
    </svg>
    <div class="legend">
      <div class="inline"><i class="dot" style="background:var(--orange)"></i><div><strong>Игры дома</strong><small>${gameText}</small></div></div>
      <div class="inline"><i class="dot" style="background:var(--green)"></i><div><strong>Досуг</strong><small>${visitText}</small></div></div>
    </div></div></section>`;
}

function home() {
  const game = allGames.find(g => !data.played.includes(g.id)) || allGames.find(g => !data.today.includes(g.id)) || allGames[0];
  const last = data.saved.find(p => data.visited.includes(p.id));
  const place = data.suggestion;
  return `<header class="inline"><h1>Главная</h1>${link("rhythm","Наш ритм","pill compact")}</header>
    <div class="home-grid">${progress()}
      <section class="glass"><h2>Во что поиграть</h2>
        <div class="inline quick">${icon("gamepad-2")}<div><strong>${esc(game.title)}</strong>
          <small>${game.minutes} мин · ${game.id === "leaf" ? "2 листа бумаги" : esc(game.skill.title)}</small></div></div>
        <p>${game.id === "leaf" ? "Угадайте, какой лист упадёт первым." : esc(game.summary)}</p>
        ${link("game/"+game.id, "Открыть игру", "primary compact fit")}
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
  return title("Игры","Домашние игры для детей 4–6 лет") + `
    <label class="search">${icon("search")}<input type="search" id="search" aria-label="Найти игру" placeholder="Найти игру"></label>
    <div class="between" style="margin:14px 5px"><h2 id="game-heading">По навыкам</h2><small>${data.games.length} навыков</small></div>
    <div class="catalog list" id="catalog">${gameList()}</div>`;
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
  const { skill, steps, ask } = game;
  const played = data.today.includes(game.id);
  return title(game.title, `${game.minutes} мин · ${skill.title}`,back("skill/"+skill.id,skill.title)) +
    `<div class="game stack">
      ${panel("Во что играем",game.description,"gamepad-2")}
      ${panel("Что понадобится",game.materials,"file")}
      <section class="glass"><h2>Как играть</h2><ol>
        ${steps.map((step,i) => `<li>${esc(step)}
          ${i === 0 || i === steps.length-1 ? `<blockquote>«${esc(ask[i ? 1 : 0])}»</blockquote>` : ""}</li>`).join("")}
      </ol></section>
      ${panel("Если не получается",game.easy)}
      ${panel("Попробуйте сложнее",game.hard)}
      ${panel(game.id === "leaf" ? "Как это помогает любознательности" : "Как это развивает навык",game.why)}
      ${panel("На что обратить внимание",game.notice)}
      ${played ? link("home", icon("check")+" Сегодня сыграли · На главную","pill center") :
        button("played","Мы сыграли","primary center", game.id)}
    </div>`;
}

function rhythm() {
  const s = data.settings;
  return title("Наш ритм","Выберите частоту. Дни назначать не нужно.",back("profile","Профиль")) + `
    <form class="stack details" id="rhythm">
      <section class="glass"><h2>Игры дома</h2><p class="muted">Сколько раз в неделю хотите играть?</p>
        <div class="two options">${options("games", [[1,"1 раз"],[2,"2 раза"],[3,"3 раза"],[0,"Без цели"]], s.games)}</div></section>
      <section class="glass"><h2>Новые места</h2><p class="muted">Как часто хотите открывать новые места?</p>
        <div class="three options">${options("outings",[[1,"Раз в неделю"],[2,"Раз в две недели"],[0,"Без цели"]],s.outings)}</div>
        <p class="note">Например, оранжерея, выставка или новая тропа.</p></section>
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
      ${family ? button("logout",icon("log-out")+"Выйти из аккаунта","pill full") :
        `<div class="glass"><h2>Семейный аккаунт</h2><p>Войдите, чтобы видеть прогресс на другом устройстве.</p>
          <div class="actions quick">${link("login","Войти","pill")}${link("register","Создать аккаунт","primary")}</div></div>`}
      ${history.length ? "<h2>Уже были</h2>"+history.map(p=>placeRow(p)).join("") : ""}
      <a class="row" href="/plan">${icon("calendar-days")}План по неделям ${icon("arrow-up-right","end")}</a>
      <a class="row" href="/#join">${icon("mail")}Скоро запускаемся · Записаться ${icon("arrow-up-right","end")}</a>
    </div>`;
}

function auth(register) {
  return title(register ? "Создать аккаунт" : "Вход","",back("profile","Профиль")) + `
    <form class="glass details" id="auth">
      ${register ? '<label>Название семьи<input required name="name" maxlength="48" autocomplete="nickname"></label>' : ""}
      <label>Электронная почта<input name="email" type="email" autocomplete="email" maxlength="254" required></label>
      <label>Пароль<input type="password" maxlength="200" ${register ? 'minlength="10" placeholder="От 10 символов" autocomplete="new-password"' : 'autocomplete="current-password"'} name="password" required></label>
      ${register ? '<p class="note">При регистрации перенесём избранное, настройки и прогресс гостя в новый аккаунт.</p>' :
        '<p class="note">После входа откроются данные аккаунта. Гостевой профиль останется отдельно.</p>'}
      <button class="primary full" type="submit">${register ? "Зарегистрироваться" : "Войти"}</button>
    </form>`;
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
          <p class="muted">${data.external ? "По кнопке «Найти» отправим запрос в DaData. Укажите адрес без номера квартиры." : "Доступны только адреса из справочника площадок. Если дома нет в списке, выберите район."}</p>
          <button class="pill compact" type="submit">Найти</button>
          <div id="matches" class="stack" aria-live="polite"></div>
        </form>
      </section>
      <form id="settings" class="glass">
        <label>Район, если адрес не выбран${select("district",data.districts.map(d=>[d,d]),s.district)}</label>
        <label>Возраст ребёнка${select("age",[[4,"4 года"],[5,"5 лет"],[6,"6 лет"]],s.age)}</label>
        <label>Как добираемся${select("transport",[["walk","Пешком"],["transit","На транспорте"],["car","На машине"]],s.transport)}</label>
        <div class="two"><label>Дорога, мин<input type="number" name="limit" min="1" max="180" placeholder="По умолчанию" value="${s.limit ?? ""}"></label>
          <label>Бюджет, ₽<input type="number" name="budget" min="0" max="1000000" placeholder="Без лимита" value="${s.budget ?? ""}"></label></div>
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


function currentVenue() {
  const key = location.hash.split("/")[1];
  return [...selection.places, ...data.saved, data.suggestion, ...examples].find(p => p && encodeURIComponent(p.id)===key);
}

let venueSource = "home";
function render(reset = true) {
  if (!data || !account) return;
  if (reset) document.querySelector("#toast").hidden = true;
  dialog.close();
  const [page, id] = (location.hash.slice(1) || "home").split("/");
  let tab = "home", html;
  if (["games","skill","game"].includes(page)) {
    tab = "games";
    const skill = data.games.find(s=>s.id===id);
    const game = allGames.find(g=>g.id===id);
    html = page==="skill" && skill ? skillView(skill) : page==="game" && game ? gameView(game) : games();
  } else if (["rhythm","profile","settings","login","register"].includes(page)) {
    tab = "profile";
    html = page==="rhythm" ? rhythm() : page==="settings" ? settings() :
      (page==="login" || page==="register") && !account.owner ? auth(page==="register") : profile();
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
  lastPage = page;
  screen.innerHTML = html;
  if (page==="settings") originInfo();
  nav.innerHTML = tabs.map(([target,symbol,name]) =>
    `<a href="#${target}" ${tab===target?'aria-current="page"':""}>${icon(symbol)}${name}</a>`).join("");
  document.title = (screen.querySelector("h1")?.textContent || "Главная")+" · Вектор детства";
  if (reset) {
    window.scrollTo(0,0);
    screen.focus({preventScroll:true});
  }
}

function navigate(destination,message) {
  window.addEventListener("hashchange",()=>toast(message),{once:true});
  location.hash = destination;
}

async function record(item,action,reasons=[]) {
  await dashboard("/action",{item,action,reasons});
  await refresh();
}

async function reject(reasons) {
  const p = currentVenue();
  await record(p.id,"dismissed",reasons);
  selection.places = selection.places.filter(v=>v.id!==p.id);
  dialog.close();
  navigate(venueSource,"Учтём при следующем подборе");
}

async function click(action,value) {
  if (action==="played") {
    await record(value,"played");
    render(false);
    toast("Игра отмечена");
  } else if (action==="star") {
    const starred = data.starred.includes(value);
    await record(value,starred ? "unstar" : "starred");
    render(false);
    toast(starred ? "Убрали из избранного" : "Добавили в избранное");
  } else if (action==="visit") {
    await record(value,"visited");
    navigate("home","Посещение отмечено");
  } else if (action==="reject") showReason();
  else if (action==="about") showAbout(currentVenue());
  else if (action==="close") dialog.close();
  else if (action==="skip") await reject([]);
  else if (action==="rate") {
    const {kind, skill, places} = selection;
    const useful = value==="yes";
    await dashboard("/rating",{kind, skill, items:places.map(p=>p.id),useful});
    selection.rated = useful;
    render(false);
  } else if (action==="clear" || action==="address") {
    pendingOrigin = action==="clear" ? null : matches[Number(value)];
    document.querySelector("#matches").replaceChildren();
    document.querySelector("#address").reset();
    originInfo();
    toast("Нажмите «Сохранить» внизу страницы");
  } else if (action==="logout") {
    await request("/api/family/logout",{});
    location.reload();
  } else if (action==="retry") location.reload();
}

async function submit(form) {
  const fields = new FormData(form);
  const values = Object.fromEntries(fields);
  if (form.id==="auth") {
    const register = location.hash==="#register";
    const payload = {email:values.email,password:values.password};
    if (register) Object.assign(payload,{plan:{name:values.name.trim()},import_guest:true});
    await request("/api/family/"+(register?"register":"login"),payload);
    location.replace("#profile");
    location.reload();
  } else if (form.id==="choose") {
    const {kind} = selection;
    const skill = values.skill;
    const submit = form.querySelector("[type=submit]");
    const old = submit.textContent;
    submit.textContent = "Подбираем…";
    try {
      const places = await dashboard("/places",{kind,skill});
      if (!form.isConnected) return;
      selection = {kind,skill,places,rated:null,ready:true};
      if (location.hash==="#results") render();
      else location.hash = "results";
    } finally {submit.textContent = old;}
  } else if (form.id==="reasons") await reject(fields.getAll("reason"));
  else if (form.id==="address") {
    const container = document.querySelector("#matches");
    container.textContent = "Ищем адрес…";
    try {
      matches = await dashboard("/address",{query:values.query.trim()});
      container.innerHTML = matches.map((v,i)=>button("address",esc(v.label),"row",i)).join("") ||
        "Адрес не найден. Уточните улицу и номер дома или выберите район.";
    } catch(error) { container.textContent = error.message; }
  } else if (form.id==="rhythm" || form.id==="settings") {
    const changes = form.id==="rhythm" ? {games:+values.games,outings:+values.outings} :
      {district:values.district, age:+values.age, origin:pendingOrigin,transport:values.transport,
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
  } finally {control.disabled=false;}
}

document.addEventListener("click", event=>{
  const btn = event.target.closest("button[data-action]");
  if (btn) run(btn,()=>click(btn.dataset.action,btn.dataset.value));
});
document.addEventListener("submit", event=>{
  event.preventDefault();
  const form = event.target;
  run(form.querySelector("[type=submit]"),()=>submit(form));
});
screen.addEventListener("input",event=>{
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
