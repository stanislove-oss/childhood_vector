const form = document.getElementById("wl");
const statusLine = document.getElementById("msg");
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = form.querySelector("button");
  if (submit.disabled) return;
  const data = new FormData(form);
  const utm = {};
  const params = new URLSearchParams(location.search);
  for (const key of ["utm_source", "utm_medium", "utm_campaign", "utm_content"]) {
    if (params.get(key)) utm[key] = params.get(key).slice(0, 120);
  }
  submit.disabled = true;
  statusLine.textContent = "Записываем…";
  try {
    const response = await fetch("/api/waitlist", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        email: data.get("email").trim(), consent: data.has("consent"),
        child_age: data.get("child_age") || null, district: data.get("district") || null,
        source: utm.utm_source || null, utm
      })
    });
    if (!response.ok) {
      statusLine.textContent = response.status === 422 ? "Проверьте адрес электронной почты."
        : response.status === 429 ? "Слишком много запросов. Повторите через 10 минут."
        : "Не удалось записаться. Попробуйте ещё раз.";
      return;
    }
    const result = await response.json();
    if (result.new) window.goal("waitlist_submit");
    form.reset();
    form.hidden = true;
    const thanks = document.getElementById("thanks");
    thanks.hidden = false;
    thanks.focus();
  } catch {
    statusLine.textContent = "Проверьте подключение и попробуйте ещё раз.";
  } finally {
    submit.disabled = false;
  }
});
