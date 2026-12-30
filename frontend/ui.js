export const $ = (s) => document.querySelector(s),
  main = $("#main"),
  pop = $("#pop");
export const demo = $("meta[name=site-kind]").content === "demo";
export const state = { me: null, token: "", view: {}, following: new Set() };
export const e = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
export const title = (w) => (w.kind === "movie" ? w.title.split(" ")[0] : w.title);
export const image = (w, cls = "") =>
  `<img class="${cls}" alt="${e(title(w))}" src="/api/v1/works/${w.work_id}/cover">`;
export const btn = (label, act, k = "", cls = "", attrs = "") =>
  `<button type="button" class="${cls}" data-act="${act}" data-key="${e(k)}" ${attrs}>${label}</button>`;
export const kind = (k) => (k === "movie" ? "电影" : "图书");
export const date = (x) => e(x?.slice(0, 10));
export const workLink = (w) => `<a href="#work/${w.work_id}">${e(title(w))}</a>`;
export const listName = (k) => (k === "movie" ? "片单" : "书单");
export const marks = (k) =>
  k === "movie"
    ? { wish: "想看", doing: "在看", done: "看过" }
    : { wish: "想读", doing: "在读", done: "读过" };
export const num = (x) => Number(x).toLocaleString("zh-CN");
export const empty = (s) => `<p class="empty">${s}</p>`;
export const press = (x) => `aria-pressed="${!!x}"`;
export const option = (v, label, x) =>
  `<option value="${e(v)}" ${v === x ? "selected" : ""}>${e(label)}</option>`;
export const avatar = (n) => `<span class="avatar">${e(Array.from(n || "匿")[0])}</span>`;
export const follow = (id) =>
  id === state.me?.id
    ? ""
    : btn(
        state.following.has(id) ? "已关注" : "+ 关注",
        "follow",
        id,
        "outline",
        press(state.following.has(id)),
      );
export const person = (id, n) => `<a href="#user/${id}">${e(n)}</a>`;
export const icons = {
  pen: "M4 20l5-1L21 7l-4-4L5 15zM14 6l4 4",
  heart: "M12 21 3.8 12.6a5.6 5.6 0 0 1 7.9-8L12 5l.3-.4a5.6 5.6 0 0 1 7.9 8Z",
  arrow: "m8 5 7 7-7 7",
  bars: "M4 19v-7M12 19V4M20 19V8",
  plus: "M5 12h14M12 5v14",
  book: "M3 4q4-2 9 1 5-3 9-1v15q-4-2-9 1-5-3-9-1zM12 5v15",
  movie: "M4 4h16v16H4zM4 8h16M9 4v4M15 4v4M4 16h16M9 16v4M15 16v4",
  db: "M3 6a9 3 0 1 1 18 0 9 3 0 1 1-18 0M3 6v12a9 3 0 0 0 18 0V6M3 12a9 3 0 0 0 18 0",
  back: "m15 5-7 7 7 7",
  refresh: "M20 7A9 9 0 1 0 21 15M20 2v6h-6",
};
export const ico = (k) =>
  `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
export function params(obj) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(obj)) {
    for (const x of [].concat(v)) if (x != null && x !== "") q.append(k, x);
  }
  return q.toString();
}
export function url(route, obj = {}) {
  const search = params(obj);
  return "#" + route + (search ? "?" + search : "");
}
export function current() {
  const [route, query] = location.hash.slice(1).split("?"),
    q = new URLSearchParams(query);
  const [page, id] = (route || "home").split("/");
  const tags = q.getAll("tag").slice(0, 20);
  const opts = { ...Object.fromEntries(q), tag: tags };
  const p = Math.max(1, Math.min(100000, parseInt(q.get("page")) || 1));
  return { page, id: /^[1-9]\d{0,18}$/.test(id) ? id : "", q: opts, p, route: route || "home" };
}
export function pages(data, route, obj, anchor = "") {
  const n = Math.ceil(data.total / data.limit),
    p = data.offset / data.limit + 1;
  if (n <= 1 && p === 1) return "";
  const link = (i, t) =>
    `<a href="${e(url(route, { ...obj, page: i }))}" data-scroll="${anchor}" ${p === i ? 'aria-current="page"' : ""}>${t}</a>`;
  const range = [...new Set([1, p - 1, p, p + 1, n])].filter((i) => i >= 1 && i <= n);
  return `<div class="pages" data-last="${Math.max(1, n)}">${p > 1 ? link(p - 1, "上一页") : ""}${range.map((i, j) => (j && i - range[j - 1] > 1 ? "…" : "") + link(i, i)).join("")}${p < n ? link(p + 1, "下一页") : ""}</div>`;
}
export function dialog(name, content) {
  $("#popname").textContent = name;
  $("#panel").innerHTML = content;
  $("#problem").textContent = "";
  if (!pop.open) pop.showModal();
  pop.scrollTop = 0;
  $("#panel [autofocus]")?.focus();
}
let timer;
export function notify(text) {
  clearTimeout(timer);
  $("#notice").textContent = text;
  timer = setTimeout(() => ($("#notice").textContent = ""), 3600);
}
export function clearSession() {
  state.token = "";
  state.me = null;
  state.view = {};
  state.following.clear();
}
export async function api(path, method = "GET", body) {
  const token = state.token;
  let res;
  try {
    res = await fetch("/api/v1/" + path, {
      method,
      cache: "no-store",
      headers: {
        ...(token ? { Authorization: "Bearer " + token } : {}),
        ...(body ? { "Content-Type": "application/json" } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw Error("无法连接本机服务，请检查启动窗口后重试。");
  }
  if (res.status === 204) return null;
  const val = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && token === state.token && token) clearSession();
    const msg =
      res.status === 409 && path === "auth/register"
        ? "用户名已被使用，请换一个。"
        : res.status === 409 && path.endsWith("/items")
          ? "清单里已有所选作品，本批未添加。请检查后重试。"
          : val.detail;
    throw Object.assign(Error(msg || "请求失败，请重试。"), { status: res.status });
  }
  return val;
}
export const get = (path, q = {}) => api(path + "?" + params(q));
export async function all(path, q = {}) {
  const rows = [];
  for (let offset = 0; ; offset += 100) {
    const page = await get(path, { ...q, limit: 100, offset });
    rows.push(...page.items);
    if (!page.items.length || rows.length >= page.total) return rows;
  }
}
export function fields(form) {
  return Object.fromEntries(
    [...new FormData(form)].map(([k, v]) => [k, k === "password" ? v : v.trim()]),
  );
}
