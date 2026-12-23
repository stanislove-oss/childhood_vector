// The build appends the self-contained family planner as FAMILY_HTML.
const noStore = { "Cache-Control": "no-store" };
function json(value, status = 200) {
  return Response.json(value, { status, headers: noStore });
}
const message = (detail, status) => json({ detail }, status);
function session(owner, row) {
  return {
    provider: "hosted",
    owner,
    revision: row?.revision ?? 0,
    plan: row ? JSON.parse(row.plan) : null,
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    // The managed gateway owns both endpoints. Keep them out of local and offline builds.
    if (request.method === "GET" && ["/auth/login", "/auth/logout"].includes(url.pathname)) {
      const route = url.pathname === "/auth/login" ? "/signin-with-chatgpt" : "/signout-with-chatgpt";
      return Response.redirect(new URL(route + "?return_to=%2F", url.origin).href, 302);
    }
    if (!url.pathname.startsWith("/api/family/")) {
      if (request.method === "GET" && ["/", "/prototype/", "/index.html"].includes(url.pathname))
        return new Response(FAMILY_HTML, {
          headers: { "Content-Type": "text/html;charset=utf-8", "Cache-Control": "no-cache" },
        });
      return new Response("Not found", { status: 404 });
    }
    // These identity headers are issued by the managed Sites gateway.
    const owner = request.headers.get("oai-authenticated-user-id"),
      endpoint = url.pathname.slice(12);
    if (request.method === "GET" && endpoint === "session") {
      const row = owner
        ? await env.DB.prepare("SELECT plan,revision FROM guide_families WHERE owner=?").bind(owner).first()
        : null;
      return json(session(owner, row));
    }
    if (!owner) return message("Войдите в аккаунт", 401);
    if (request.headers.get("Origin") && request.headers.get("Origin") !== url.origin)
      return message("Источник запроса не совпадает", 403);
    if (
      !(
        (request.method === "POST" && endpoint === "register") ||
        (request.method === "PUT" && endpoint === "plan")
      )
    )
      return message("Нет такого метода", 405);
    if (!request.headers.get("Content-Type")?.startsWith("application/json"))
      return message("Нужен JSON", 415);
    const raw = await request.text();
    if (new TextEncoder().encode(raw).length > 70000) return message("План слишком велик", 413);
    let data;
    try {
      data = JSON.parse(raw);
    } catch {
      return message("Проверьте данные", 422);
    }
    const plan = data?.plan;
    if (typeof plan?.name !== "string" || !plan.name.trim() || plan.name.length > 48)
      return message("Введите название семьи", 422);
    const encoded = JSON.stringify(plan);
    if (new TextEncoder().encode(encoded).length > 65536) return message("План слишком велик", 413);
    if (endpoint === "register") {
      const result = await env.DB.prepare(
        "INSERT INTO guide_families(owner,plan,revision) VALUES (?,?,1) ON CONFLICT(owner) DO NOTHING",
      )
        .bind(owner, encoded)
        .run();
      if (!result.meta.changes) return message("Профиль уже создан. Обновите страницу.", 409);
      return json(session(owner, { revision: 1, plan: encoded }), 201);
    }
    if (data.owner !== owner) return message("Откройте текущий аккаунт заново", 401);
    if (!Number.isSafeInteger(data.revision) || data.revision < 1)
      return message("Неизвестная версия плана", 422);
    const result = await env.DB.prepare(
      "UPDATE guide_families SET plan=?,revision=revision+1 WHERE owner=? AND revision=?",
    )
      .bind(encoded, owner, data.revision)
      .run();
    return result.meta.changes
      ? json({ revision: data.revision + 1 })
      : message("План уже изменён на другом устройстве", 409);
  },
};
