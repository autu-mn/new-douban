import {
  e,
  get,
  all,
  btn,
  kind,
  title,
  image,
  ico,
  url,
  pages,
  empty,
  press,
  state,
  workLink,
} from "./ui.js";

const features = [
  ["1292365", "4913064", "活着", "张艺谋的镜头，余华的笔。跟着福贵走过两种人生。"],
  ["10463953", "2567698", "破译未知", "从《模仿游戏》到《三体》，读懂远方传来的信号。"],
  ["1292213", "37270343", "再看西游", "读一回取经路上的奇遇，再遇见银幕上的至尊宝。"],
];
export function feature(n = 0) {
  const [film, book, name, note] = features[n];
  const pair = [film, book].map((s, i) =>
    state.view.works.find((w) => w.kind === (i ? "book" : "movie") && w.subject_id === s),
  );
  if (pair.some((x) => !x)) return "";
  const [a, b] = pair;
  return `<section class="feature" aria-label="书影对读">
 <div class="story"><div class="theme">${ico("book")}书影对读</div>
 <h1>${name}</h1><p>${note}</p>
 <div class="choices"><a class="solid" href="#work/${a.work_id}">${ico("movie")} 电影详情</a><a class="outline" href="#work/${b.work_id}">${ico("book")} 图书详情</a></div></div>
 <div class="pair">${pair.map((w) => `<a href="#work/${w.work_id}" class="piece">${image(w)}</a>`).join("")}</div>
 <div class="dots">${features.map((f, i) => btn("", "feature", i, "", press(i === n) + ` aria-label="切换到${f[2]}"`)).join("")}</div></section>`;
}
function tile(w, showKind = false) {
  return `<a class="tile" href="#work/${w.work_id}"><div class="cover">${image(w)}</div>
 <b title="${e(w.title)}">${e(title(w))}</b>
 <small>${showKind ? kind(w.kind) + " / " : ""}${w.release_year}　${e(w.credits[0])}</small>
 <span class="tileScore"><span aria-hidden="true">★</span> ${(w.reference_score ?? w.source_score).toFixed(1)} <small>豆瓣</small></span></a>`;
}
export function shelf(k, n = 0) {
  const list = state.view.works.filter(
    (x) => x.kind === k && x.subject_id !== features[0][k === "movie" ? 0 : 1],
  );
  const slice = Array.from(
    { length: Math.min(list.length, 5) },
    (_, i) => list[(i + n * 5) % list.length],
  );
  return `<div class="line sectionTitle"><h2>${kind(k)}精选</h2>
 ${btn(ico("refresh") + "换一组", "shelf", k + ":" + ((n + 1) % Math.ceil(list.length / 5)))}
 <a href="#browse?kind=${k}">全部${kind(k)} ${ico("arrow")}</a></div>
 <div class="tiles">${slice.map((w) => tile(w)).join("")}</div>`;
}
export async function miniRank(k) {
  const data = await get("rankings", { kind: k, limit: 8 });
  return `<div class="line sectionTitle"><h2>本站高分榜</h2><div class="switch">${["movie", "book"].map((t) => btn(kind(t), "mini", t, "", press(k === t))).join("")}</div></div>
 <div class="miniRows">${data.items.map((w) => `<a href="#work/${w.work_id}"><em>${w.rank}</em><b>${e(title(w))}</b><small>${w.voters} 人</small><strong>${w.mean_stars.toFixed(2)}</strong></a>`).join("") || empty("暂无评分，给喜欢的作品投下第一票吧。")}</div>
 <a class="more" href="#rank?kind=${k}">查看完整榜单 ${ico("arrow")}</a>`;
}
export async function home() {
  const [works, rank, tags] = await Promise.all([
    all("works"),
    miniRank("movie"),
    get("tags", { limit: 12 }),
  ]);
  const first = [
    "1292052",
    "1292001",
    "1291560",
    "1291841",
    "1292064",
    "1007305",
    "2567698",
    "34432750",
    "37270343",
    "35587028",
  ];
  const order = (w) => (first.includes(w.subject_id) ? first.indexOf(w.subject_id) : 100);
  const view = { works: works.sort((a, b) => order(a) - order(b)) };
  return {
    name: "首页",
    view,
    html: () => `<div id="featured">${feature()}</div>
 <div class="columns"><div>${["movie", "book"].map((k) => `<section class="rail" id="${k}">${shelf(k)}</section>`).join("")}</div>
 <aside><section id="mini">${rank}</section><section class="rail"><div class="line sectionTitle"><h2>热门标签</h2><a href="#browse">更多 ${ico("arrow")}</a></div>
 <div class="tags">${tags.items.map((t) => `<a href="#browse?tag=${encodeURIComponent(t.name)}">${e(t.name)} ${t.works}</a>`).join("")}</div></section></aside></div>`,
  };
}

function kinds(page, obj) {
  return `<div class="switch">${["", "movie", "book"].map((k) => `<a href="${e(url(page, { ...obj, kind: k, page: null, tag: null }))}" ${(!obj.kind && !k) || obj.kind === k ? 'aria-current="page"' : ""}>${k ? kind(k) : "全部"}</a>`).join("")}</div>`;
}
export async function browse({ q, p }) {
  const { kind: k, q: keyword, tag, year, isbn, credit } = q;
  const filter = { kind: k, q: keyword, tag, year, isbn, credit };
  const [data, tags] = await Promise.all([
    get("works", { ...filter, limit: 18, offset: (p - 1) * 18 }),
    all("tags", { kind: k }),
  ]);
  const name = k ? kind(k) + "库" : "作品库";
  const expanded = !!(keyword || credit || isbn);
  const filters = tags.map(({ name, works }, i) => {
    const hit = tag.includes(name);
    const next = hit ? tag.filter((t) => t !== name) : tag.concat(name);
    return `<a class="${i > 11 && !hit ? "extra" : ""}" href="${e(url("browse", { ...filter, tag: next }))}" ${hit ? 'aria-current="true"' : ""}>${e(name)} <small>${works}</small>${hit ? " ×" : ""}</a>`;
  });
  return {
    name,
    html: `<div class="line heading"><h1>${name}</h1>${kinds("browse", filter)}</div>
 <form id="filter" class="finder">
 <input type="hidden" name="kind" value="${e(k)}">
 <input type="search" name="q" aria-label="标题" maxlength="120" value="${e(keyword)}" placeholder="标题关键词">
 <input name="credit" aria-label="署名" maxlength="120" value="${e(credit)}" placeholder="导演、演员、作者或译者">
 <input type="number" name="year" aria-label="年份" min="1" max="9999" value="${e(year)}" placeholder="年份">
 ${k === "movie" ? "" : `<input name="isbn" aria-label="ISBN" value="${e(isbn)}" pattern="[0-9]{13}" placeholder="13 位 ISBN">`}
 <button class="solid">查找</button><a href="${e(url("browse", { kind: k }))}">清空条件</a></form>
 <div class="tags filterTags">${filters.join("")}${filters.length > 12 ? btn("展开全部标签", "tags", "", "text", 'aria-expanded="false"') : ""}</div>
 <div class="summary">找到 <b>${data.total}</b> 部作品${tag.length ? "，同时包含 " + tag.map(e).join("、") : ""}<small>标签数字为各标签下的作品数</small></div>
 <div class="${expanded ? "results" : "tiles library"}">${data.items.map((w) => (expanded ? result(w) : tile(w, !k))).join("")}</div>
 ${data.total ? "" : empty("没有符合条件的作品，试试减少标签或清空筛选条件。")}
 ${pages(data, "browse", filter)}`,
  };
}
function result(w) {
  const book = w.kind === "book";
  const voters = w.voters ? `${w.mean_stars.toFixed(2)} / 5　${w.voters} 人` : "暂无评分";
  const by = [w.release_year + " 年", ...w.credits.slice(0, 3), w.publisher].filter(Boolean).map(e);
  return `<a class="tile result" href="#work/${w.work_id}">
 <div class="cover">${image(w)}</div><div><div class="type">${ico(w.kind)} ${kind(w.kind)}</div>
 <h2>${e(title(w))}</h2><p>${by.join(" / ")}</p>
 <small>${book && w.isbn13 ? "ISBN " + e(w.isbn13) : e(w.tags.slice(0, 4).join(" / "))}</small>
 <p class="pairScore">本站　${voters}</p><p class="tileScore">豆瓣　${(w.reference_score ?? w.source_score).toFixed(1)} / 10</p>
 <small>站内短评 ${w.total_reviews - w.review_count}　豆瓣短评样本 ${w.review_count}</small>
 </div></a>`;
}
export async function rankings({ q, p }) {
  const k = q.kind || "",
    min = q.min_votes || 1;
  const data = await get("rankings", { kind: k, min_votes: min, limit: 10, offset: (p - 1) * 10 });
  return {
    name: "本站高分榜",
    html: `<div class="line heading"><h1>本站高分榜</h1>${kinds("rank", q)}</div>
 <div class="columns board"><section><form class="inline" id="threshold">
 <label>至少 <input name="min_votes" type="number" min="1" max="1000000000" required value="${e(min)}"> 人评分</label>
 <button class="outline">更新榜单</button><small>共 ${data.total} 部</small></form>
 ${
   data.items
     .map(
       (w) => `<div class="rankRow"><em>${w.rank}</em><a href="#work/${w.work_id}">${image(w)}</a>
 <div><h3>${workLink(w)}</h3><small>${kind(w.kind)}　${w.voters} 人评分</small>
 <div class="distribution">${[5, 4, 3, 2, 1].map((i) => `<span>${i}星 <b>${w["star" + i]}</b></span>`).join("")}</div></div>
 <strong>${w.mean_stars.toFixed(2)}<small> / 5</small></strong></div>`,
     )
     .join("") ||
   empty('没有达到门槛的作品。<a href="#rank">查看所有上榜作品</a> 或 <a href="#browse">去打分</a>。')
 }
 ${pages(data, "rank", { kind: k, min_votes: min })}</section>
 <aside class="guide"><h2>榜单如何更新</h2><p>每人每部作品一票。打分、改分或撤销后，重新打开榜单即可看到最新结果。</p><p>按本站平均星级排序，均分相同则评分人数多的在前。两项都相同就并列，下一名连续编号。</p><details><summary>查看统计依据</summary><p>rating_stats 按作品统计五档人数，用未舍入的均分和票数计算 DENSE_RANK。豆瓣评分、短评星级和点赞均不计入。</p><a href="/relations" target="_blank" rel="noopener">查看表之间的关系 ↗</a></details></aside></div>`,
  };
}
