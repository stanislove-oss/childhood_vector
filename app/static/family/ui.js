export const esc = value => String(value ?? "").replace(/[&<>"']/g, ch =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
export const icon = (id, style = "") => `<svg aria-hidden="true" class="icon ${style}"><use href="/static/family/icons.svg#${id}"/></svg>`;
export const link = (hash, content, style) => `<a class="${style}" href="#${hash}">${content}</a>`;
export const button = (action, content, style, value = "", label = "") => `<button type="button" class="${style}" data-action="${action}" data-value="${esc(value)}" ${label ? `aria-label="${esc(label)}"` : ""}>${content}</button>`;
export const title = (heading, lead = "", prefix = "") => `<header>${prefix}<h1>${esc(heading)}</h1>${lead ? `<p>${esc(lead)}</p>` : ""}</header>`;
export const back = (to, text) => link(to, icon("chevron-left")+esc(text), "back fit");
export const options = (name, items, current, style = "") => items.map(([value,text]) =>
  `<label class="option ${style}"><input type="radio" name="${name}" value="${value}" ${value === current ? "checked" : ""}>${text}</label>`).join("");
export const panel = (heading, text, symbol) => `<section class="glass ${symbol ? "inline" : ""}">
  ${symbol ? `<span class="symbol">${icon(symbol)}</span>` : ""}<div><h3>${esc(heading)}</h3><p>${esc(text)}</p></div></section>`;
export const row = (target, name, symbol, caption) => link(target,
  `${icon(symbol)}<span class="copy"><strong>${esc(name)}</strong><small>${esc(caption)}</small></span>${icon("chevron-right","end")}`,"row");
export function showDialog(title, html) {
  const dialog = document.querySelector("dialog");
  dialog.innerHTML = `<div class="between"><h2 id="dialog-heading">${esc(title)}</h2>
    ${button("close",icon("x"),"round","","Закрыть")}</div>${html}`;
  dialog.showModal();
}

let timer;
export function toast(message) {
  const el = document.querySelector("#toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => el.hidden = true, 3500);
}

export async function request(url, data, method) {
  const result = await fetch(url, {
    method: method || (data ? "POST" : "GET"), cache:"no-store",
    headers: data ? {"Content-Type":"application/json"} : {},
    body: data ? JSON.stringify(data) : undefined
  });
  if (!result.ok) {
    const reason = await result.json().catch(() => ({}));
    throw new Error(typeof reason.detail === "string" ? reason.detail : "Проверьте данные и попробуйте ещё раз.");
  }
  return result.json();
}
