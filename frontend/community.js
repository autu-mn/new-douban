import {
  $,
  get,
  all,
  e,
  state,
  title,
  kind,
  image,
  date,
  btn,
  empty,
  ico,
  follow,
  person,
  avatar,
  workLink,
  pages,
  marks,
  listName,
  dialog,
  option,
} from "./ui.js";
import { ownActions, receivedLikes, reviewStars } from "./detail.js";

const tabs = (route, active, labels) =>
  `<div class="subnav">${Object.entries(labels)
    .map(
      ([key, label]) =>
        `<a href="#${route}?tab=${key}" ${key === active ? 'aria-current="page"' : ""}>${label}</a>`,
    )
    .join("")}</div>`;
const paging = (p, limit = 10) => ({ offset: (p - 1) * limit, limit });
const userRow = (x) =>
  `<div class="row">${avatar(x.nickname)}<div><b>${person(x.id, x.nickname)}</b><small>@${e(x.username)}</small></div>${follow(x.id)}</div>`;
function events(x) {
  return `<div class="row">${avatar(x.nickname)}<div>${person(x.actor_id, x.nickname)} ${x.event_type === "rating" ? "给 " + workLink(x) + " 打了 " + x.stars + " 星" : "评论了 " + workLink(x)}
 ${x.event_type === "review" ? reviewStars(x) : ""}
 <small>${date(x.event_at)}　${kind(x.kind)}</small>${x.body ? `<p>${e(x.body)}</p>` : ""}</div><a href="#work/${x.work_id}">${image(x)}</a></div>`;
}
function collection(l) {
  return `<a href="#list/${l.id}" class="row"><span class="avatar">${ico(l.kind)}</span>
 <div><b>${e(l.name)}</b><small>${listName(l.kind)}　${l.size} 部　${date(l.created_at)}</small>${l.description ? `<p>${e(l.description)}</p>` : ""}</div>${ico("arrow")}</a>`;
}
const listing = (data, no) => data.items.map(collection).join("") || empty(no);

export async function people({ q, p }) {
  const labels = { users: "找人", feed: "关注动态", following: "我的关注", followers: "我的粉丝" };
  const tab = Object.hasOwn(labels, q.tab) ? q.tab : "users";
  const pub = tab === "users";
  const data = await get(pub ? "users" : "me/" + tab, { ...paging(p), q: pub ? q.q : null });
  const hints = {
    users: "没有找到这个人，试试昵称或用户名。",
    feed: "暂无动态。关注其他人后，这里会出现他们的评分和短评。",
    following: "还没有关注任何人。",
    followers: "暂时没有粉丝。",
  };
  return {
    name: "社区",
    html: `<div class="heading line"><h1>社区</h1>${btn(ico("refresh") + "刷新", "refresh")}</div>
 <div class="columns"><section>${tabs("people", tab, labels)}
 ${pub ? `<form id="users" class="inline"><input type="search" maxlength="120" name="q" placeholder="搜索昵称或用户名" aria-label="搜索用户" value="${e(q.q)}"><button class="solid">找人</button></form>` : ""}
 <div class="summary">${labels[tab]}　${data.total} ${tab === "feed" ? "条" : "人"}</div>
 ${data.items.map(tab === "feed" ? events : userRow).join("") || empty(hints[tab] + (pub ? "" : ' <a href="#people">去找人</a>'))}
 ${pages(data, "people", { tab, q: q.q })}</section>
 <aside class="guide"><h2>分享你的书影清单</h2><p>点昵称查看对方的公开清单。关注后，可以在动态里看到对方发表的站内短评和评分。</p><a href="#me?tab=lists">查看我的清单</a>
 <details><summary>关注和粉丝为何不同</summary><p>follow 保存有方向的关系。甲关注乙后，乙会多一个粉丝。只有双方都关注，才是互相关注。</p></details></aside></div>`,
  };
}

export async function userPage({ id, p }) {
  const [data, users] = await Promise.all([get("users/" + id + "/lists", paging(p)), all("users")]);
  const u = users.find((x) => x.id === Number(id));
  if (!u) throw Error("用户不存在");
  return {
    name: u.nickname,
    html: `<section class="narrow"><div class="heading line"><h1>${e(u.nickname)}</h1>${follow(u.id)}</div>
 <h2>公开清单 <small>${data.total}</small></h2>${listing(data, "还没有公开清单。")}${pages(data, "user/" + id, {})}</section>`,
  };
}
function record(x, tab) {
  const actions =
    tab === "marks"
      ? btn("取消标记", "unmark", x.work_id)
      : tab === "ratings"
        ? btn("改分", "change", x.work_id) + btn("撤销评分", "unrate", x.work_id)
        : ownActions(x);
  const label =
    tab === "marks"
      ? marks(x.kind)[x.state]
      : tab === "ratings"
        ? "★ " + x.stars + " 星"
          : reviewStars(x);
  return `<div class="row"><a href="#work/${x.work_id}">${image(x)}</a>
 <div><b>${workLink(x)}</b><small>${kind(x.kind)}　${label}　${date(x.updated_at)}</small>${x.body ? `<p>${e(x.body)}</p>${receivedLikes(x)}` : ""}</div>
 <div class="inline">${actions}</div></div>`;
}
export async function profile({ q, p }) {
  const me = state.me;
  const labels = { marks: "标记", ratings: "评分", reviews: "短评", lists: "清单" };
  const tab = Object.hasOwn(labels, q.tab) ? q.tab : "marks";
  const data = await get("me/" + tab, paging(p));
  const nav = Object.fromEntries(Object.entries(labels).map(([k, v]) => [k, v + " " + me[k]]));
  return {
    name: "我的书影",
    view: { reviews: data.items },
    html: `<div class="heading line"><h1>我的书影</h1>${btn("退出登录", "logout", "", "outline")}</div>
 <div class="columns"><section>${tabs("me", tab, nav)}
 ${
   tab === "lists"
     ? `<div class="inline">${btn(ico("plus") + "新建清单", "newList", "", "solid")}</div>${listing(data, "还没有清单，试着建立第一份片单或书单。")}`
     : data.items.map((x) => record(x, tab)).join("") ||
       empty("还没有" + labels[tab] + '。<a href="#browse">去作品库看看</a>')
 }
 ${pages(data, "me", { tab })}</section>
 <aside class="guide"><h2>${avatar(me.nickname)} ${e(me.nickname)}</h2><p>@${e(me.username)}<br>加入于 ${date(me.created_at)}</p><a href="#people?tab=following">我的关注</a>　<a href="#people?tab=followers">我的粉丝</a><p><a href="#people?tab=feed">查看关注动态</a></p></aside></div>`,
  };
}

export async function listPage({ id, p }) {
  const l = await get("lists/" + id, paging(p)),
    own = state.me?.id === l.owner_id;
  return {
    name: l.name,
    view: { list: l },
    html: `<section class="narrow">
 <div class="heading line"><h1>${e(l.name)}</h1>${own ? btn(ico("plus") + "添加作品", "batch", "", "solid") : follow(l.owner_id)}</div>
 <p>${person(l.owner_id, l.nickname)} 的${listName(l.kind)}　${l.total} 部　<small>${date(l.created_at)} 创建</small></p>
 <p class="desc">${e(l.description)}</p>
 ${l.items.map((x) => `<div class="row"><a href="#work/${x.work_id}">${image({ ...x, kind: l.kind })}</a><div><b>${workLink({ ...x, kind: l.kind })}</b><small>${x.release_year} 年</small><p>${e(x.note)}</p></div>${own ? btn("移除", "removeItem", x.work_id, "danger") : ""}</div>`).join("") || empty("清单暂时为空。")}
 ${pages(l, "list/" + id, {})}
 ${own ? btn("删除整份" + listName(l.kind), "deleteList", id, "danger") : ""}</section>`,
  };
}
export function newList() {
  dialog(
    "新建清单",
    `<form id="createList" class="stack">
 <label>清单名称<input name="name" required maxlength="100" autofocus></label>
 <label>类型<select name="kind"><option value="movie">片单</option><option value="book">书单</option></select></label>
 <label>简介（选填）<textarea name="description" maxlength="1000"></textarea></label>
 <button class="solid">创建清单</button></form>`,
  );
}
export async function saveTo() {
  const d = state.view.d;
  const lists = (await all("me/lists")).filter((x) => x.kind === d.kind);
  dialog(
    "加入" + listName(d.kind),
    `<form id="saveTo" class="stack">
 <label>选择清单<select name="id">${lists.map((l) => option(l.id, l.name)).join("")}<option value="">新建${listName(d.kind)}</option></select></label>
 <label id="newName" ${lists.length ? "hidden" : ""}>新清单名称<input name="name" maxlength="100" ${lists.length ? "" : "required"}></label>
 <label>推荐语（选填）<textarea name="note" maxlength="500"></textarea></label>
 <button class="solid">加入清单</button></form>`,
  );
}
export async function batch() {
  const l = state.view.list;
  const [works, existing] = await Promise.all([all("works", { kind: l.kind }), all("lists/" + l.id)]);
  const ids = new Set(existing.map((x) => x.work_id));
  const choices = works.filter((w) => !ids.has(w.work_id));
  if (!choices.length) return dialog("添加作品", "已收录当前品类的全部作品。");
  dialog(
    "批量添加" + kind(l.kind),
    `<form id="batch">
 <p>已排除清单中的作品。勾选后可分别填写推荐语，整批一次保存。</p>
 <input type="search" id="pick" autofocus placeholder="在候选作品中搜索" aria-label="筛选候选">
 <div class="candidates">${choices.map((w) => `<div class="candidate"><label><input type="checkbox" value="${w.work_id}">${image(w)}${e(title(w))}（${w.release_year}）</label><input maxlength="500" placeholder="推荐语（选填）" aria-label="推荐语" hidden></div>`).join("")}</div>
 <button class="solid" disabled>添加所选作品</button></form>`,
  );
}
