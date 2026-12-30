import {
  $,
  state,
  main,
  pop,
  demo,
  e,
  api,
  all,
  fields,
  clearSession,
  current,
  url,
  dialog,
  notify,
  btn,
  image,
  title,
} from "./ui.js";
import { home, browse, rankings, feature, miniRank, shelf } from "./catalog.js";
import { detail } from "./detail.js";
import { people, userPage, listPage, profile, newList, saveTo, batch } from "./community.js";

const routes = {
  home,
  browse,
  rank: rankings,
  work: detail,
  people,
  user: userPage,
  list: listPage,
  me: profile,
};
let serial = 0,
  writing = false,
  anchor = "",
  confirmTask;
function header(route) {
  const user = state.me;
  $(".brand").dataset.mode = demo ? "独立演示库" : "";
  $("#session").innerHTML = user
    ? `<a class="identity" href="#me">${e(user.nickname)}</a>${btn("退出", "logout")}`
    : btn("登录 / 注册", "login", "", "solid");
  $("#mode").textContent = demo
    ? "独立演示库　站内互动含模拟数据，重启清空。"
    : "新豆瓣　豆瓣资料为采集快照，站内评分单独计算。";
  const k = state.view.d?.kind || route.q.kind;
  for (const a of document.querySelectorAll("nav a")) {
    const target =
      { work: "#browse?kind=" + k, browse: "#browse?kind=" + k, user: "#people", list: "#me" }[
        route.page
      ] || "#" + route.page;
    a.classList.toggle("here", a.hash === target);
    if (a.hash === target) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  $("#quick input").value = route.page === "browse" ? route.q.q || route.q.isbn || "" : "";
}
function auth(reg = false, username = "") {
  dialog(
    reg ? "注册新账号" : "登录新豆瓣",
    `<form class="stack" id="${reg ? "register" : "login"}" method="post">
 ${demo && reg ? "<small>演示库重启后会清空新注册的账号，请使用临时密码。</small>" : ""}
 <label>用户名<input name="username" value="${e(username)}" maxlength="40" required autocomplete="username" autofocus></label>
 ${reg ? '<label>昵称<input name="nickname" maxlength="60" required autocomplete="nickname"></label>' : ""}
 <label>密码<input name="password" type="password" required minlength="8" maxlength="128" placeholder="8 至 128 个字符" autocomplete="${reg ? "new" : "current"}-password"></label>
 <button class="solid">${reg ? "注册" : "登录"}</button>
 ${reg ? btn("已有账号，去登录", "login") : btn("还没有账号？注册", "register")}</form>`,
  );
}
function go(hash, target = "") {
  if (pop.open) pop.close();
  anchor = target;
  if (location.hash === hash) return render();
  location.hash = hash;
}
async function render(keep = false) {
  const ticket = ++serial,
    route = current();
  const oldScroll = scrollY,
    scrollTarget = anchor;
  anchor = "";
  pop.close();
  $("#panel").replaceChildren();
  confirmTask = null;
  main.setAttribute("aria-busy", "true");
  const privatePage =
    route.page === "me" ||
    (route.page === "people" && ["feed", "following", "followers"].includes(route.q.tab));
  try {
    if (
      !Object.hasOwn(routes, route.page) ||
      (["work", "list", "user"].includes(route.page) && !route.id)
    )
      throw Error("找不到这个页面。");
    if (state.token) {
      const [me, following] = await Promise.all([api("me"), all("me/following")]);
      if (ticket !== serial) return;
      state.me = me;
      state.following = new Set(following.map((x) => x.id));
    }
    const result =
      privatePage && !state.me
        ? {
            name: "请登录",
            html: `<section class="narrow welcome"><h1>登录后查看你的书影记录</h1><p>记录想读的书、看过的电影，也可以关注朋友的近况。</p>${btn("登录 / 注册", "login", "", "solid")}</section>`,
          }
        : await routes[route.page](route);
    if (ticket !== serial) return;
    state.view = result.view || {};
    header(route);
    main.innerHTML = typeof result.html === "function" ? result.html() : result.html;
    const last = Number(main.querySelector(".pages")?.dataset.last);
    if (route.p > last) {
      history.replaceState(null, "", url(route.route, { ...route.q, page: last }));
      return render(keep);
    }
    document.title = result.name + " · 新豆瓣";
    if (!keep) main.focus({ preventScroll: true });
    if (scrollTarget && document.getElementById(scrollTarget))
      document.getElementById(scrollTarget).scrollIntoView();
    else window.scrollTo(0, keep ? oldScroll : 0);
  } catch (err) {
    if (ticket !== serial) return;
    state.view = {};
    header(route);
    main.innerHTML = `<div class="welcome"><h1>页面暂时无法打开</h1><p>${e(err.message)}</p>${btn("重试", "refresh", "", "outline")}　<a href="#home">回首页</a></div>`;
    if (err.status === 401) auth();
  } finally {
    if (ticket === serial) main.setAttribute("aria-busy", "false");
  }
}
async function run(task) {
  if (writing) return;
  writing = true;
  document.body.setAttribute("aria-busy", "true");
  try {
    await task();
  } catch (err) {
    if (err.status === 401 && !pop.open) {
      await render(true);
      auth();
    }
    if (pop.open) $("#problem").textContent = err.message;
    else {
      notify(err.message);
      if ([404, 409].includes(err.status)) await render(true);
    }
  } finally {
    writing = false;
    document.body.setAttribute("aria-busy", "false");
  }
}
async function login(data) {
  const res = await api("auth/login", "POST", data);
  clearSession();
  state.token = res.access_token;
  await render(true);
  notify("已登录");
}
async function changed(path, method, data, msg, dest) {
  await api(path, method, data);
  if (dest) go(dest);
  else await render(true);
  notify(msg);
}
function confirmAction(message, task) {
  confirmTask = task;
  dialog(
    "确认操作",
    `<p>${e(message)}</p><div class="inline">${btn("取消", "close", "", "outline")}${btn("确认删除", "confirm", "", "solid")}</div>`,
  );
}
function write(x) {
  dialog(
    x ? "编辑短评" : "写短评",
    `<form id="review" class="stack"><label>短评内容（最多 500 字）<textarea autofocus name="body" maxlength="500" required>${e(x?.body)}</textarea></label>
 <input type="hidden" name="id" value="${x?.id || ""}"><button class="solid">${x ? "保存修改" : "发布短评"}</button></form>`,
  );
}
const publicActions = new Set([
  "login",
  "register",
  "close",
  "refresh",
  "feature",
  "shelf",
  "mini",
  "tags",
  "proof",
  "board",
  "zoom",
  "plot",
  "info",
  "tab",
  "tag",
  "similar",
]);
async function act(el) {
  const { act: a, key: k } = el.dataset;
  const v = state.view,
    d = v.d,
    id = d?.work_id,
    base = "works/" + id,
    route = current();
  const path = base + "/rating";
  if (!state.me && !publicActions.has(a)) return auth();
  switch (a) {
    case "close":
      return pop.close();
    case "login":
      return auth();
    case "register":
      return auth(true);
    case "logout":
      await api("auth/logout", "POST");
      clearSession();
      confirmTask = null;
      $("#panel").replaceChildren();
      main.replaceChildren();
      header(route);
      await render();
      return notify("已退出登录");
    case "refresh":
      return render(true);
    case "feature":
      $("#featured").innerHTML = feature(+k);
      return;
    case "shelf": {
      const [t, i] = k.split(":");
      $("#" + t).innerHTML = shelf(t, +i);
      return;
    }
    case "mini": {
      const node = $("#mini");
      node.innerHTML = await miniRank(k);
      return;
    }
    case "tags": {
      const on = el.parentElement.classList.toggle("expanded");
      el.textContent = on ? "收起标签" : "展开全部标签";
      el.setAttribute("aria-expanded", on);
      return;
    }
    case "zoom":
      return dialog(title(d), image(d, "zoom"));
    case "tag":
      return go(url("browse", { tag: k, kind: d.kind }));
    case "proof":
      return v.proof();
    case "info":
      return v.moreInfo();
    case "plot": {
      const on = $("#plot").classList.toggle("expanded");
      el.textContent = on ? "收起" : "展开全文";
      el.setAttribute("aria-expanded", on);
      return;
    }
    case "board":
      return go(url("rank", { kind: d.kind, page: Math.floor(v.boardIndex / 10) + 1 }));
    case "tab":
      return go(url("work/" + id, { tab: k }), "reviews");
    case "similar": {
      const list = await all(base + "/similar");
      return dialog(
        "标签相似度",
        list
          .map(
            (w) =>
              `<a class="near" href="#work/${w.work_id}">${image(w)}<div>${e(title(w))}<small>${e(w.shared_tags.join("、"))}</small></div><strong>${(100 * w.similarity).toFixed(1)}%</strong></a>`,
          )
          .join(""),
      );
    }
    case "mark":
      return v.mine.mark === k
        ? changed(base + "/mark", "DELETE", null, "标记已取消")
        : changed(base + "/mark", "PUT", { state: k }, "标记已更新");
    case "unmark":
      return changed("works/" + k + "/mark", "DELETE", null, "标记已取消");
    case "change":
      return dialog(
        "修改评分",
        `<div class="stars">${[1, 2, 3, 4, 5].map((n) => btn("★", "newVote", k + ":" + n, "lit", `aria-label="改为${n}星"`)).join("")}</div>`,
      );
    case "newVote": {
      const [wid, n] = k.split(":");
      return changed("works/" + wid + "/rating", "PATCH", { stars: +n }, "评分已更新");
    }
    case "rate":
      return changed(path, v.mine.stars ? "PATCH" : "POST", { stars: +k }, "已记录 " + k + " 星");
    case "unrate":
      return changed("works/" + (k || id) + "/rating", "DELETE", null, "评分已撤销");
    case "write":
      return write();
    case "edit":
      return write(v.reviews.find((x) => x.id === +k));
    case "deleteReview":
      return confirmAction("删除这条短评及其获得的本站点赞？", () =>
        changed("reviews/" + k, "DELETE", null, "短评已删除"),
      );
    case "like": {
      const liked = v.reviews.find((x) => x.id === +k).liked_by_me;
      return changed(
        "reviews/" + k + "/like",
        liked ? "DELETE" : "POST",
        null,
        liked ? "已取消点赞" : "已点赞",
      );
    }
    case "follow": {
      const followed = state.following.has(+k);
      return changed(
        "users/" + k + "/follow",
        followed ? "DELETE" : "POST",
        null,
        followed ? "已取消关注" : "已关注",
      );
    }
    case "newList":
      return newList();
    case "saveTo":
      return saveTo();
    case "batch":
      return batch();
    case "removeItem":
      return confirmAction("从清单移除这部作品和推荐语？", () =>
        changed("lists/" + v.list.id + "/items/" + k, "DELETE", null, "已移除"),
      );
    case "deleteList":
      return confirmAction("删除「" + v.list.name + "」及其中 " + v.list.total + " 个条目？", () =>
        changed("lists/" + k, "DELETE", null, "清单已删除", "#me?tab=lists"),
      );
    case "confirm":
      return confirmTask();
  }
}
async function submit(form) {
  const data = fields(form),
    route = current(),
    v = state.view;
  for (const input of form.querySelectorAll("[required]"))
    if (!data[input.name]) throw Error("请填写必填内容，不能只用空白字符。");
  // A named control such as <input name="id"> shadows form.id.
  switch (form.getAttribute("id")) {
    case "quick":
      return go(url("browse", /^\d{13}$/.test(data.q) ? { isbn: data.q } : data));
    case "filter":
      return go(url("browse", { ...data, tag: route.q.tag }));
    case "users":
      return go(url("people", data));
    case "threshold":
      return go(url("rank", { ...data, kind: route.q.kind }));
    case "login":
      return login(data);
    case "register":
      await api("auth/register", "POST", data);
      auth(false, data.username);
      $("#login [name=password]").focus();
      $("#login").insertAdjacentHTML("afterbegin", "<strong>注册成功，请登录。</strong>");
      return;
    case "review":
      if (data.id) return changed("reviews/" + data.id, "PATCH", { body: data.body }, "短评已更新");
      await api("works/" + v.d.work_id + "/reviews", "POST", { body: data.body });
      go(url("work/" + v.d.work_id, { tab: "local", sort: "recent" }), "reviews");
      return notify("短评已发布");
    case "createList": {
      const l = await api("lists", "POST", data);
      go("#list/" + l.id);
      return notify("清单已创建");
    }
    case "saveTo": {
      if (!data.id) {
        const l = await api("lists", "POST", { kind: v.d.kind, name: data.name });
        data.id = l.id;
        form.elements.id.add(new Option(l.name, l.id, true, true), 0);
        $("#newName").hidden = true;
        form.elements.name.required = false;
      }
      return changed(
        "lists/" + data.id + "/items",
        "POST",
        { items: [{ work_id: v.d.work_id, note: data.note }] },
        "已加入清单",
        "#list/" + data.id,
      );
    }
    case "batch": {
      const items = [...form.querySelectorAll(":checked")].map((c) => ({
        work_id: +c.value,
        note: c.closest(".candidate").lastElementChild.value.trim(),
      }));
      if (!items.length || items.length > 50) throw Error("一次请选择 1 至 50 部作品。");
      return changed(
        "lists/" + v.list.id + "/items",
        "POST",
        { items },
        "已添加 " + items.length + " 部作品",
        "#list/" + v.list.id,
      );
    }
  }
}
document.addEventListener("click", (event) => {
  const link = event.target.closest("a");
  if (link?.classList.contains("skip")) {
    event.preventDefault();
    main.focus();
    return;
  }
  if (link?.dataset.scroll) anchor = link.dataset.scroll;
  const button = event.target.closest("[data-act]");
  if (button) run(() => act(button));
});
document.addEventListener("submit", (event) => {
  event.preventDefault();
  run(() => submit(event.target));
});
document.addEventListener("change", (event) => {
  const el = event.target;
  if (el.id === "sort")
    go(url("work/" + state.view.d.work_id, { tab: state.view.tab, sort: el.value }), "reviews");
  if (el.matches("#saveTo select")) {
    $("#newName").hidden = !!el.value;
    $("#newName input").required = !el.value;
  }
  if (el.matches(".candidate input[type=checkbox]")) {
    el.closest(".candidate").lastElementChild.hidden = !el.checked;
    const n = document.querySelectorAll(".candidate :checked").length;
    $("#batch button").textContent = "添加所选作品（" + n + "）";
    $("#batch button").disabled = !n;
  }
});
document.addEventListener("input", (event) => {
  if (event.target.id === "pick")
    for (const row of document.querySelectorAll(".candidate"))
      row.hidden = !row.textContent.toLowerCase().includes(event.target.value.trim().toLowerCase());
});
document.addEventListener(
  "error",
  (event) => {
    if (event.target.tagName === "IMG") {
      event.target.alt = "暂无封面";
      event.target.classList.add("missing");
    }
  },
  true,
);
window.addEventListener("hashchange", () => render());
pop.addEventListener("close", () => {
  if (!pop.open) {
    $("#panel").replaceChildren();
    confirmTask = null;
  }
});
header(current());
run(async () => {
  try {
    await api("health");
  } finally {
    await render();
  }
});
