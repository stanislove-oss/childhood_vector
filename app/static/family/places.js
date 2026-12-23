import { esc, icon, link, back, button, options, panel, showDialog, title } from "./ui.js";

// Отдельная иллюстрация из макета. Данные примера не попадают в историю семьи.
export const examples = [
  ["aquarium","Океанариум","Подводный тоннель",[18,12,8],"Маршрут проходит через подводный тоннель и несколько залов. Можно рассмотреть рыб вблизи и сравнить, как они двигаются. С ребёнком удобно выбрать два зала и идти в своём темпе."],
  ["garden","Оранжерея","Крытый ботанический сад",[24,16,10],"Найдите самые большие листья и сравните их с самыми маленькими."],
  ["park","Лесная тропа","Маршрут в парке",[28,17,12],"Поищите следы животных на тропе и послушайте голоса птиц."],
  ["pool","Аквапарк","Бассейн и горки",[null,22,15],"Посмотрите вместе, как меняется скорость воды на поворотах горки."],
  ["museum","Музей природы","Интерактивная выставка",[null,24,17],"Сравните следы древних животных и догадайтесь, какой был их рост."]
].map(([id,title,category,[walk,transit,car],description]) =>
  ({id,title,category,minutes:{walk,transit,car},description,example:true}));

const art = {"Музей":["landmark",0],"Парк":["tree-pine",1],"Театр":["drama",2],"Центр искусств":["palette",3],
  "Кинотеатр":["clapperboard",4],"Библиотека":["book-open",1]};
const credit = `<p class="note">Данные справочника © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a></p>`;
const open = (url,text,style = "pill") => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" class="${style}">${text}</a>`;
const ratingNotice = "Программа не подтверждена";
const caution = "Уточните у площадки возраст, расписание и стоимость до поездки.";
const times = p => `<div class="times ${p.example ? "" : "estimates"}">${[["walk","person-standing","Пешком"],["transit","bus","Транспорт"],["car","car","Машина"]].map(([mode,symbol,name]) =>
  p.minutes[mode] ? `<span aria-label="${name}, ${p.minutes[mode]} минут">${icon(symbol)}${p.minutes[mode]} мин</span>` : "").join("")}</div>`;
const origin = data => data.settings.origin ? "от выбранного адреса" : "от центра района " + data.settings.district;
const estimate = data => `<p class="note">Примерное время ${esc(origin(data))}. Считаем по прямой с поправкой на дорогу, без пробок и расписания. ${link("settings","Изменить","underline")}</p>`;
function image(p,style) {
  if (p.example) return `<img class="${style}" src="/static/family/${p.id}.webp" alt="">`;
  const [name,color] = art[p.category] || ["map-pin",0];
  return `<span class="${style} art-${color}">${icon(name)}</span>`;
}

export function placeRow(p, starred = false) {
  return link("venue/"+encodeURIComponent(p.id),`${image(p,"thumb")}<span class="copy">
    <strong>${esc(p.title)}</strong>
    <small>${esc(p.category)}${p.example ? "" : p.verified ? " · проверено" : " · справочник"}</small>
    ${!p.verified && !p.example ? `<small class="alert">${ratingNotice}</small>` : ""}
    ${p.warning ? `<small class="alert">Проверьте условия · ${esc(p.warning)}</small>` : ""}
    ${starred ? "" : times(p)}
    </span>${starred ? `<span class="starred">${icon("star")}</span>` : icon("chevron-right","end")}`,"row place");
}

export function leisureView(data, favorites) {
  const list = data.saved.filter(p=>data.starred.includes(p.id) && (favorites || !data.visited.includes(p.id)));
  const cards = list.length ? list.map(p=>placeRow(p,true)).join("") :
    `<div class="glass inline">${icon("star")}<p>Нажмите на звёздочку в карточке места, чтобы вернуться к нему позже.</p></div>`;
  if (favorites) return title("Избранное","",back("leisure","Досуг"))+`<div class="list">${cards}</div>`+credit;
  return `<header><div class="between"><h1>Досуг</h1><a class="round" href="#favorites" aria-label="Избранное">${icon("bookmark")}</a></div>
    <p style="margin-top:0">Подбор для семьи</p></header>
    <section class="glass"><h2>Что ищем?</h2>
      <div class="two options">
        ${link("choose/place", icon("map-pin")+"Место", "option tall selected")}
        ${link("choose/club", icon("users")+"Секция", "option tall")}
      </div>
    </section>
    <h2>Избранное</h2><p class="note">Ещё не были</p>
    <div class="list">${cards}</div>
    <div class="actions quick">${link("settings",icon("settings-2")+"Условия подбора","pill")}
      ${link("example","Пример подборки","pill")}</div>${list.length ? credit : ""}`;
}

export function chooseView(data,selection) {
  const s = data.settings;
  if (!s.confirmed) return title("Условия поездки","Проверьте возраст, район и транспорт. Укажите удобный день, время и бюджет или оставьте их свободными.",back("leisure","Досуг"))+
    `<div class="glass stack"><p>Для примера выбраны 5 лет, Зюзино и до 40 минут на транспорте. Сохраните свои условия перед поиском.</p>${link("settings","Проверить условия","primary full")}</div>`;
  const clubs = selection.kind === "club";
  const lead = clubs ? "Найдём секции и площадки, где можно уточнить набор." : "Подберём место, где его можно потренировать.";
  const choices = Object.entries(data.skills).map(([key,name],i)=>[key,
    icon(data.games[i].icon)+esc(name)+`<span class="last">${icon("check")}</span>`]);
  return title("Выберите навык",lead,back("leisure","Досуг"))+`
    <section class="glass"><strong>${s.age} ${s.age===4?"года":"лет"} · ${s.budget==null?"Без лимита":s.budget===0?"Бесплатно":"До "+s.budget+" ₽"}</strong>
      <p>${["Пн","Вт","Ср","Чт","Пт","Сб","Вс"][s.day]||"Любой день"} · ${s.time||"В любое время"} · ${({walk:"Пешком",transit:"На транспорте",car:"На машине"})[s.transport]} до ${s.limit||({walk:25,transit:40,car:30})[s.transport]} мин</p>
      ${estimate(data)}</section>
    <form id="choose">${options("skill",choices,selection.skill,"choice")}
      <button class="primary full" type="submit">${clubs ? "Подобрать секцию" : "Показать до 5 мест"}</button>
    </form>`;
}

export function resultsView(data, selection, sample) {
  const list = sample ? examples : selection.places;
  const programs = list.filter(p=>p.verified || sample);
  const directory = list.filter(p=>!p.verified && !sample);
  const kind = selection.kind;
  const heading = sample ? "5 мест рядом" : programs.length ? "Подходящие программы" :
    directory.length ? "Площадки рядом" : "Пока нет подходящих занятий";
  const next = selection.empty_state === "filters" ?
    link("settings","Изменить условия","primary") : link("skill/"+selection.skill,icon("gamepad-2")+"Игры на этот навык","primary");
  const mode = kind === "club" ? "Секции" : "Места";
  const sub = sample ? "Любознательность · условный пример" : mode+" · "+data.skills[selection.skill];
  const controls = sample ? "" : `<section class="glass between quick"><b>Программы подошли?</b>
    ${selection.rated == null ?
      button("rate","Да","primary compact","yes")+button("rate","Нет","pill compact","no") :
      `<span>${selection.rated ? "Да" : "Нет"} · Спасибо!</span>`}</section>`;
  return title(heading,sub,back(sample ? "leisure" : "choose/"+kind, sample ? "Досуг" : "Выбрать навык")) +
    (sample ? "" : estimate(data)) +
    (programs.length ? `<div class="list">${programs.map(p=>placeRow(p)).join("")}</div>${controls}` :
      `<section class="glass stack"><p>${esc(selection.reason)}</p>${next}</section>`) +
    (directory.length ? `<details class="glass quick" ${programs.length ? "" : "open"}><summary>Справочник площадок · ${directory.length}</summary>
      <p class="note">Эти адреса не входят в рекомендации. Уточните у площадки, ${kind === "club" ? "идёт ли набор в секцию" : "есть ли занятия для вашего возраста"}, сколько они стоят и когда проходят.</p>
      <div class="list">${directory.map(p=>placeRow(p)).join("")}</div>${credit}</details>` : "");
}

export function venueView(p,data,source) {
  const favorite = data.starred.includes(p.id);
  const visited = data.visited.includes(p.id);
  const starred = button("star", icon("star"),"round "+(favorite ? "starred" : ""),p.id,favorite ? "Убрать из избранного" : "В избранное");
  const prefix = `<header>${back(source,["results","example"].includes(source) ? "К подборке" : "Назад")}
    <div class="between"><h1>${esc(p.title)}</h1>${p.example ? "" : starred}</div></header>`;
  const field = (name,value,symbol) => `<div class="info-row between"><span class="inline">${icon(symbol)}${esc(name)}</span><span>${esc(value)}</span></div>`;
  const isAquarium = p.id === "aquarium";
  const address = p.example ? (isAquarium ? "ул. Морская, 12 · пример" : "Условный пример") : p.address;
  const heading = p.verified ? "О программе" : "О месте";
  const description = p.example ? p.category : p.verified ? p.description : p.category+" · "+ratingNotice+". "+caution;
  const about = `<section class="glass"><div class="between"><h2>${heading}</h2>
    ${button("about",icon("maximize-2"),"round","","Развернуть описание")}</div><p>${esc(description)}</p></section>`;
  let details = "";
  if (p.verified) {
    const schedule = p.date || p.days.map(i=>["пн","вт","ср","чт","пт","сб","вс"][i]).join(", ");
    details = `<section class="glass">${field("Начало",schedule+" · "+p.start+(p.start===p.end?"":"–"+p.end),"clock")}
      ${field("Стоимость",p.price+" ₽ · "+p.basis,"ticket")}
      ${p.toilet == null ? "" : field("Туалет",p.toilet ? "Есть" : "Нет","users")}
      ${field("Сверили",p.checked,"badge-check")}${field("Проверено до",p.until,"badge-check")}</section>`;
  } else if (isAquarium) {
    details = `<section class="glass">${field("Часы","10:00–20:00","clock")}${field("Стоимость","от 650 ₽","ticket")}
      ${field("Туалет","Есть","users")}${field("Телефон","+7 (000) 000-00-00","phone")}</section>
      <section class="glass"><h2>Отзывы</h2><small>Пример отображения</small>
        <p>«Удобно смотреть с ребёнком»</p><p>«Утром меньше людей»</p></section>`;
  }
  // В ссылке только координаты места. Старт пользователь выбирает в приложении карт.
  const map = "https://yandex.ru/maps/?rtext=~"+p.lat+"%2C"+p.lon+"&rtt="+({walk:"pd",transit:"mt",car:"auto"})[data.settings.transport];
  const reviews = "https://yandex.ru/maps/?text="+encodeURIComponent(p.title+", "+address);
  return prefix+`<div class="stack">
    <div class="field">${icon("map-pin")}${esc(address)}</div>
    ${image(p,"hero-img")}
    <div class="glass" style="padding:0">${times(p)}</div>
    ${p.example ? '<p class="note">Пример из макета. Данные и время в пути условные.</p>' : estimate(data)}
    ${p.warning ? `<p class="alert">Изменились условия · ${esc(p.warning)}</p>` : ""}
    ${about}
    ${p.why || isAquarium ? panel("Как помогает навыку",p.why || "Ребёнок сравнивает разных рыб, задаёт вопросы и выдвигает догадки о том, где они живут.") : ""}
    ${details}
    ${p.example ? link("leisure","Подобрать для семьи","primary full") : `
      <div class="actions">${open(map,icon("navigation")+"Маршрут в Яндекс Картах","primary")}
        ${p.site ? open(p.site,icon("globe")+"Сайт") : ""}</div>
      <section class="glass stack"><h2>Контакты и отзывы</h2>
        ${open(reviews,"Посмотреть в Яндекс Картах "+icon("arrow-up-right"),"row between")}
        ${p.source ? open(p.source,(p.verified ? "Условия организатора" : "Источник · OpenStreetMap")+icon("arrow-up-right"),"row between") : ""}
      </section>
      ${button("visit",visited?"Отметить ещё один визит":"Мы здесь были","primary full",p.id)}
      ${button("reject","Не подходит","pill full",p.id)}
    `}
  </div>`;
}

export function showAbout(p) {
  showDialog(p.verified ? "О программе" : "О месте",`<div class="stack">
    <p>${esc(p.description || p.title+" · "+p.category+". "+caution)}</p>
    ${p.arrival ? `<p>${esc(p.arrival)}</p>` : ""}
    <div class="field">${icon("map-pin")}${esc(p.category)}</div>
    ${button("close","Закрыть","primary full")}</div>`);
}

export function showReason() {
  const reasons = {far:"Далеко",expensive:"Дорого",age:"Не по возрасту",boring:"Неинтересно ребёнку",time:"Неудобное время",other:"Другое"};
  showDialog("Почему не подходит?",`<p class="muted">Можно выбрать несколько</p>
    <form id="reasons" class="stack quick">
      ${Object.entries(reasons).map(([id,name])=>`<label class="option reason"><input type="checkbox" name="reason" value="${id}">${name}</label>`).join("")}
      <button type="submit" class="primary full">Отправить</button>
      ${button("skip","Пропустить","full underline")}</form>`);
}
