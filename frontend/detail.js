import {
  state,
  e,
  kind,
  ico,
  btn,
  title,
  image,
  dialog,
  num,
  demo,
  api,
  get,
  all,
  person,
  avatar,
  follow,
  press,
  pages,
  option,
  empty,
} from "./ui.js";
import { providers } from "./sources.js";

const link = (url, label) =>
  /^https:\/\/[a-z0-9.-]+\//i.test(url)
    ? `<a target="_blank" rel="noopener noreferrer" href="${e(url)}">${e(label)} ↗</a>`
    : "";

// Reuse the film strip, book spine and five-bin display from the approved reader.
function presentation(d, mine, board) {
  const me = state.me;
  const field = (k, x) => (x ? `<dt>${k}</dt><dd>${e(x)}</dd>` : "");
  function people(role, n) {
    const names = d.reference.people.filter((x) => x.role === role).map((x) => x.name);
    return names.slice(0, n).join(" / ") + (names.length > n ? " 等" : "");
  }
  function moreInfo() {
    const { book: b, film: f } = d.reference;
    let items = f
      ? field("导演", people("director")) +
        field("编剧", people("writer")) +
        field("演员", people("actor")) +
        field("类型", f.genres.join(" / ")) +
        field("制片地区", f.regions.join(" / ")) +
        field("语言", f.languages.join(" / ")) +
        field("上映日期", f.releases.map((x) => x.date + " " + (x.market || "")).join("\n")) +
        field("片长", f.versions.join(" / ")) +
        field("又名", f.aliases.join(" / ")) +
        field("IMDb", f.imdb)
      : [
          ["author", "作者"],
          ["translator", "译者"],
          ["illustrator", "绘者"],
          ["annotator", "校注"],
          ["editor", "编者"],
        ]
          .map(([r, l]) => field(l, people(r)))
          .join("") +
        field("原作名", b.original_title) +
        field("出版社", d.publisher) +
        field("出品方", b.imprint) +
        field("出版时间", dateOf()) +
        field("丛书", b.series) +
        field("页数", b.pages) +
        field("装帧", b.binding) +
        field("定价", "¥ " + b.price_cny.toFixed(2)) +
        field("ISBN", d.isbn13);
    dialog(
      title(d) + "的完整资料",
      `<dl>${items}</dl>${b ? link(b.pages_source, "页数出处") + " " + link(b.price_source, "定价出处") : ""}`,
    );
  }
  const dateOf = () =>
    [d.release_year, d.release_month, d.release_day]
      .map((n, i) => (n ? String(n) + "年月日"[i] : ""))
      .join("");
  const rankOf = () => board.find((x) => x.work_id === d.work_id)?.rank;
  function bars(counts, ref) {
    return counts
      .map(
        (v, i) =>
          `<div class="meter"><span>${5 - i} 星</span><div><i style="width:${Math.min(100, ref ? v : (100 * v) / (d.voters || 1))}%"></i></div><span>${ref ? v.toFixed(1) + "%" : v + " 人"}</span></div>`,
      )
      .join("");
  }
  function scores() {
    const r = d.reference,
      rank = rankOf();
    const actual = [5, 4, 3, 2, 1].map((x) => d["star" + x]);
    return `<aside class="scores"><section class="ours">
 <div class="line"><h2>本站评分</h2>${btn(ico("bars") + (rank ? "第 " + rank + " 名" : "高分榜"), "board", "", "rank")}</div>
 <div class="number"><b>${d.voters ? d.mean_stars.toFixed(2) : "—"}</b><span>/ 5</span><small>${d.voters ? num(d.voters) + " 人评分" : "暂无评分"}</small></div>
 ${d.voters ? bars(actual, false) : "<p>还没有人打分。第一票提交后，作品就会上榜。</p>"}
 ${btn("查看评分与排名依据 " + ico("arrow"), "proof", "", "rule")}</section>
 <section class="ref"><div class="line"><h2>豆瓣参考评分</h2>${link(d.source_url, "豆瓣")}</div>
 <div class="number"><b>${r.score.toFixed(1)}</b><span>/ 10</span><small>${num(r.votes)} 人评价</small></div>
 ${bars(r.pct, true)}<small class="date">${d.kind === "movie" ? "电影公开页" : "图书公开页"}　${r.retrieved_at.slice(0, 10)} 读取</small></section></aside>`;
  }
  function hero() {
    const { book: b, film: f } = d.reference,
      act = b ? "读" : "看";
    const original = f ? d.title.slice(title(d).length).trim() : b.original_title;
    const by = f
      ? field("导演", people("director", 2)) +
        field("编剧", people("writer", 2)) +
        field("主演", people("actor", 3))
      : field("作者", people("author", 3)) +
        field("译者", people("translator", 2)) +
        field("出版", d.publisher + "　" + dateOf()) +
        field("ISBN", d.isbn13);
    const meta = f
      ? [f.regions.join(" / "), f.languages.join(" / "), f.versions[0]]
      : [b.binding, b.pages + " 页", "¥ " + b.price_cny.toFixed(2)];
    return `<section class="hero ${d.kind}">
 <button class="poster" data-act="zoom" aria-label="放大${b ? "封面" : "海报"}">${image(d)}</button>
 <div class="headline"><h1>${e(title(d))} <span>（${d.release_year}）</span></h1>
 ${original ? `<div class="original">${e(original)}</div>` : ""}
 <div class="meta">${meta
   .filter(Boolean)
   .map((x) => `<span>${e(x)}</span>`)
   .join("")}</div></div>
 <div class="details"><dl>${by}</dl><div class="tags">${d.tags.map((x) => btn(e(x), "tag", x)).join("")}</div>
 ${btn((f ? "完整演职员与上映资料" : "完整书目与版本资料") + ico("arrow"), "info", "", "text")}</div>
 <div class="actions"><div class="line"><div class="marks">${["想", "在", ""]
   .map((x, i) => {
     let state = ["wish", "doing", "done"][i];
     return btn(
       x + act + (i === 2 ? "过" : ""),
       "mark",
       state,
       "",
       `aria-pressed="${state === mine.mark}"`,
     );
   })
   .join("")}</div>
 ${btn(ico("pen") + "写短评", "write", "", "solid")}</div>
 <div class="myvote"><span>我的评分</span><div class="stars">${[1, 2, 3, 4, 5].map((i) => btn("★", "rate", i, mine.stars >= i ? "lit" : "", `aria-label="打${i}星" aria-pressed="${mine.stars === i}"`)).join("")}</div>
 ${mine.stars ? btn("撤销评分", "unrate", "", "text") : "<small>" + (me ? "点击打分" : "登录后评分") + "</small>"}</div>${btn(ico("plus") + "加入" + (f ? "片单" : "书单"), "saveTo", d.work_id, "text")}</div></section>`;
  }
  function intro() {
    const b = d.reference.book;
    const fold = (name, text) =>
      text ? `<details><summary>${name}</summary><p>${e(text)}</p></details>` : "";
    let t = d.synopsis;
    return `<section class="intro"><h2>${b ? "内容" : "剧情"}简介</h2><p id="plot" class="${t.length <= 128 ? "expanded" : ""}">${e(t)}</p>
 ${t.length > 128 ? btn("展开全文", "plot", "", "text", 'aria-expanded="false"') : ""}
 ${b ? fold("作者简介", b.biography) + fold("目录", b.contents) : ""}</section>`;
  }
  function proof() {
    let r = d.reference,
      source = providers[d.kind + "-" + d.subject_id],
      stars = [5, 4, 3, 2, 1];
    const total = stars.reduce((sum, i) => sum + i * d["star" + i], 0);
    const voters = stars.reduce((sum, i) => sum + d["star" + i], 0);
    const ok =
      voters === d.voters &&
      (voters ? Math.abs(total / voters - d.mean_stars) < 1e-8 : d.mean_stars === null);
    dialog(
      "评分与排名依据",
      `<h3>${e(title(d))}　${kind(d.kind)}榜</h3>
 <p>${d.voters ? stars.map((i) => i + " 星 × " + d["star" + i] + " 人").join(" ＋ ") + "<br><strong>" + total + " ÷ " + d.voters + " = " + d.mean_stars.toFixed(2) + " 星</strong>" : "暂无投票，不参与排名。"}</p>
 <div class="evidence"><strong>${ok ? "分档复算与本站统计一致" : "当前分档与汇总不一致，请刷新核对"}</strong>
 <div>五档共 ${voters} 票　评分视图 ${d.voters} 票</div>
 <div>站内短评 ${d.total_reviews - d.review_count} 条　来源短评 ${d.review_count} 条</div>
 <div>标签 ${d.tags.length} 个　补采署名 ${r.people.length} 条</div></div>
 <p>按未舍入的平均分排序，同分时人数多的在前。两者相同则并列，下一名不跳号。</p>
 <h3>数据库怎样保证结果正确</h3>
 <p>rating 的用户与作品复合主键限制每人一票。rating_stats 用 AVG 与 COUNT FILTER 分别统计均分和五档人数。榜单用 DENSE_RANK 排名，演职员与标签不参与投票连接。</p>
 <p>review_like 的短评与用户复合主键限制重复点赞。来源有用数保存在 review_source_detail，本站点赞不改写它。</p>
 <details><summary>查看本作的只读核对 SQL</summary>
 <pre>SELECT work_id, voters, mean_stars,
       star1 + star2 + star3 + star4 + star5 AS counted
FROM rating_stats
WHERE work_id = ${d.work_id};</pre>
 <a href="/relations" target="_blank" rel="noopener">查看表、字段与约束 ↗</a></details>
 <h3>数据出处</h3><p>作品编号 ${d.work_id}　豆瓣编号 ${d.subject_id}<br>${demo ? "本站初始互动由 AI 编写，供隔离演示使用。" : ""}豆瓣分数和评论是不同时间读取的快照。</p>
 <p>${link(r.data_url, "作品资料")}　${link(d.comments_source, "短评来源")}　${source ? link(source[1], source[0] + " 图片") : ""}</p>`,
    );
  }
  return { hero, scores, intro, moreInfo, proof };
}
export function ownActions(x) {
  return btn("编辑", "edit", x.id, "text") + btn("删除", "deleteReview", x.id, "danger");
}
export function reviewStars(x) {
  const source = x.origin === "source";
  const n = source ? x.source_stars : x.author_stars;
  if (!Number.isInteger(n) || n < 1 || n > 5) return "";
  const label = (source ? "豆瓣原评" : "作者当前评分") + " " + n + " 星";
  return `<span class="rating reviewStars" role="img" title="${label}" aria-label="${label}">${"★".repeat(n)}${"☆".repeat(5 - n)}</span>`;
}

export function receivedLikes(x) {
  return `<span class="receivedLikes" title="自己的短评仅显示收到的赞">${ico("heart")}本站有用 ${num(x.likes)}</span>`;
}

function reviewFooter(x, own) {
  if (own) return receivedLikes(x) + `<span class="manageReview">${ownActions(x)}</span>`;
  const count = x.origin === "source" ? `<small>豆瓣有用　${num(x.source_useful)}</small>` : "";
  const text = (x.liked_by_me ? "已赞" : "本站有用") + " " + num(x.likes);
  return count + btn(ico("heart") + text, "like", x.id, "outline", press(x.liked_by_me));
}
function reviews(d, data, tab, sort) {
  const src = tab === "source";
  const choose = (k, text, count) =>
    btn(text + ` <span>${count}</span>`, "tab", k, "", press(tab === k));
  return `<section class="reviews" id="reviews">
 <div class="tabs">${choose("local", "站内短评", d.total_reviews - d.review_count)}${choose("source", "豆瓣短评", d.review_count)}</div>
 <div class="line sorting"><select id="sort" aria-label="短评排序">
 ${option("recent", "最新发布", sort)}${option("useful", "本站点赞最多", sort)}${src ? option("source_useful", "豆瓣有用最多", sort) : ""}
 </select>${btn(ico("pen") + "写短评", "write", "", "text")}</div>
 ${
   data.items
     .map((x) => {
       const own = !src && x.author_id === state.me?.id;
       return `<article id="review-${x.id}"><div class="byline">${avatar(x.nickname)}
 <b>${src ? e(x.nickname) : person(x.author_id, x.nickname)}</b>
 ${reviewStars(x)}${src ? "" : own ? '<small class="selfLabel">我</small>' : follow(x.author_id)}
 <time>${(x.published_at || x.source_published_at || "").slice(0, 10)}</time></div>
 <p>${e(x.body)}</p><div class="footline">${reviewFooter(x, own)}</div></article>`;
     })
     .join("") || empty(src ? "暂无来源短评。" : "还没有站内短评。写下第一条，或切换到豆瓣短评。")
 }
 ${pages(data, "work/" + d.work_id, { tab, sort }, "reviews")}</section>`;
}

async function similar(id) {
  const data = await get("works/" + id + "/similar", { limit: 4 });
  return `<aside class="related"><h2>相似作品</h2>${data.items.map((x) => `<a class="near" href="#work/${x.work_id}">${image(x)}<div><b>${e(title(x))}</b><small>共同标签　${e(x.shared_tags.join("、"))}</small></div><strong>${Math.round(100 * x.similarity)}%</strong></a>`).join("") || empty("没有同类标签匹配。")}
 <small>相似度按同类作品的标签交集与并集之比计算。</small>
 ${data.total > 4 ? btn("全部相似作品 (" + data.total + ")", "similar", "", "text") : ""}
 ${btn(ico("db") + " 数据库设计与来源", "proof", "", "outline")}</aside>`;
}
export async function detail({ id, q, p }) {
  const path = "works/" + id;
  const d = await api(path);
  const tab = q.tab === "source" || (!q.tab && d.total_reviews === d.review_count) ? "source" : "local";
  const sort = q.sort || (tab === "source" ? "source_useful" : "useful");
  const [data, related, board, ratings, records] = await Promise.all([
    get(path + "/reviews", { origin: tab, sort, offset: (p - 1) * 8, limit: 8 }),
    similar(id),
    all("rankings", { kind: d.kind }),
    ...(state.me ? [all("me/ratings"), all("me/marks")] : []),
  ]);
  const mine = {
    stars: ratings?.find((x) => x.work_id === d.work_id)?.stars,
    mark: records?.find((x) => x.work_id === d.work_id)?.state,
  };
  const view = {
    d,
    mine,
    tab,
    sort,
    reviews: data.items,
    boardIndex: Math.max(
      0,
      board.findIndex((w) => w.work_id === d.work_id),
    ),
  };
  if (!d.reference) throw Error("作品详情尚未导入，请检查补采批次。");
  const display = presentation(d, mine, board);
  return {
    name: title(d),
    view: { ...view, ...display },
    html: `<div class="layout">${display.hero()}${display.scores()}<div class="content">${display.intro()}${reviews(d, data, tab, sort)}</div>${related}</div>`,
  };
}
