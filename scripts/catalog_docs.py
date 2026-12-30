"""Document the actual PostgreSQL catalog of a fresh PR2 installation, without any row data."""
import json
import sys
from pathlib import Path
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'pilot'))
from verify_pg import sandbox
from setup_api import install_permissions
from import_batch import require

# Descriptions in physical column order. Fail if the schema and name map differ.
LABELS={
"account":("账号","id:账号主键 username:唯一登录名 password_hash:Argon2口令散列 nickname:公开昵称 created_at:注册时间"),
"auth_session":("登录会话","token_digest:令牌摘要32字节 user_id:登录账号 created_at:签发时间 expires_at:失效时间"),
"work":("作品条目","id:作品主键 kind:电影或图书 subject_id:来源条目号 title:完整题名 release_year:发行年 release_month:月份未知可空 release_day:日未知可空 publisher:图书出版社 isbn13:图书版本校验码 synopsis:简介原文 source_score:首次采集十分制评分 source_votes:首次采集评价数 source_url:品类和编号生成条目链接 observed_at:首次读取时间 source_mode:公开页或归档 comments_observed_at:首批短评读取时间 archive_metadata_url:历史元数据文件地址 archive_comments_url:历史短评分片地址"),
"work_credit":("首批署名","work_id:所属作品 position:原始次序 display_name:导演或作者栏署名"),
"tag":("标签","id:标签主键 name:唯一标签名"),
"work_tag":("分类关联","work_id:作品 tag_id:标签 origin:类型或标签页等分类证据"),
"shelf_mark":("阅读与观影状态","user_id:标记人 work_id:目标作品 state:想看或读、进行中、已完成 updated_at:最后标记时间"),
"rating":("本站投票","user_id:投票人 work_id:作品 stars:整数1至5星 created_at:首次评分时间 updated_at:最后改分时间"),
"review":("短评","id:短评主键 work_id:所属作品 author_id:本站作者，外部为空 source_key:原短评编号，本站为空 source_stars:来源星级，本站为空 body:短评正文 created_at:本站发表或导入时间 updated_at:记录更新时间"),
"review_like":("本站有用","review_id:被点赞短评 user_id:点赞用户"),
"follow":("关注","follower_id:发起关注者 followed_id:被关注者 created_at:建立关系时间"),
"collection":("片单与书单","id:清单主键 owner_id:所有者 kind:限定条目类别 name:清单名 description:清单简介 created_at:创建时间"),
"collection_item":("清单条目","collection_id:所属清单 work_id:收录作品 note:此清单的推荐语 added_at:入单时间"),
"work_reference":("详情参考快照","work_id:作品 kind:与作品一致的类别 cover_url:外部原图地址 data_url:公开资料出处 retrieved_at:补采读取时间 score:参考十分制评分 votes:同批评价人数 pct:五星到一星百分比 source_comments:可见来源短评总量"),
"film_fact":("影片资料","work_id:电影 kind:固定生成movie imdb:电影外部编号 runtime_minutes:主版本分钟数 versions:片长版本原文 regions:制片地区 languages:对白语言 genres:来源类型排序 aliases:别名列表"),
"film_release":("上映记录","work_id:电影 position:源页面次序 released_on:上映日期 market:市场或电影节"),
"book_fact":("图书版本","work_id:图书 kind:固定生成book pages:页数 binding:装帧 price_cny:人民币元 price_raw:定价原文 original_title:原作名 imprint:出品方 series:丛书 biography:作者介绍 contents:目录 pages_source:页数补录出处 price_source:价格补录出处"),
"detail_credit":("分角色署名","work_id:作品 kind:受复合外键限制的类别 role:具体署名角色 position:角色内次序 display_name:公开姓名 person_key:来源人物号，缺失不推断"),
"review_source_detail":("来源短评证据","work_id:所属作品 source_key:原短评编号 public_name:公开署名 useful_count:采集时有用数 source_time:来源发表时间 observed_at:补采读取时间 source_url:短评页或归档分片"),
"cover_asset":("本地图片索引","work_id:作品 filename:受限本地文件名 content_sha256:图片内容摘要 width_px:像素宽 height_px:像素高 provider:图片目录名称 source_url:原图出处 page_url:目录条目页 matched_by:版本或编号核对依据 observed_at:获取时间")}
VIEW={"rating_stats":"按作品独立聚合票数、均分与五星人数","sample_overview":"作品基础信息、署名、标签、来源评论及站内统计","review_stats":"每条短评的本站点赞数，包括零赞","followed_activity":"按关注者合并评分和短评事件","seed_gaps":"缺少署名、分类或来源短评的作品","reference_detail":"把分角色署名和子类详情各自组装为 JSON"}
INDEX={"session_expiry_idx":"过期会话清理","session_user_idx":"账号会话定位与级联删除","work_title_idx":"精确题名匹配，不保证任意子串","work_tag_reverse_idx":"由标签反查作品及交集","rating_by_work_idx":"作品分档计票","rating_feed_idx":"按用户、发表时间读取评分","review_by_work_idx":"作品下的短评定位和时间顺序","review_feed_idx":"排除来源短评的个人动态","follow_fans_idx":"按被关注者反查粉丝","collection_owner_idx":"个人清单时间顺序","detail_person_idx":"按外部人物号反查，当前姓名模糊筛选不走此索引"}


def extract(c):
    c.execute("SHOW server_version")
    version=c.fetchone()[0]
    c.execute("""SELECT t.relname,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull,
      CASE WHEN a.attidentity<>'' THEN 'IDENTITY ALWAYS' ELSE coalesce(pg_get_expr(d.adbin,d.adrelid),'') END,
      a.attgenerated<>'' FROM pg_class t JOIN pg_attribute a ON t.oid=a.attrelid
      LEFT JOIN pg_attrdef d ON d.adrelid=t.oid AND d.adnum=a.attnum
      WHERE t.relnamespace='public'::regnamespace AND t.relkind='r' AND a.attnum>0
        AND NOT a.attisdropped ORDER BY t.relname,a.attnum""")
    table={t:dict(title=label,cols=[],rules=[],idx=[],triggers=[]) for t,(label,_) in LABELS.items()}
    for t,col,typ,mandatory,default,generated in c.fetchall():
        table[t]["cols"].append([col,typ,"必填" if mandatory else "可空",
            ("生成 "+default if generated else default) or "—",dict(k.split(":",1) for k in LABELS[t][1].split())[col]])
    for t,m in table.items():
        require([f[0] for f in m["cols"]]==[x.split(":")[0] for x in LABELS[t][1].split()],t)
    c.execute("""SELECT cl.relname,co.contype,co.conname,pg_get_constraintdef(co.oid),
      ARRAY(SELECT attname FROM unnest(co.conkey) WITH ORDINALITY k(n,i)
        JOIN pg_attribute a ON a.attrelid=cl.oid AND a.attnum=k.n ORDER BY i),
      par.relname,ARRAY(SELECT attname FROM unnest(co.confkey) WITH ORDINALITY k(n,i)
        JOIN pg_attribute a ON a.attrelid=par.oid AND a.attnum=k.n ORDER BY i)
      FROM pg_constraint co JOIN pg_class cl ON cl.oid=co.conrelid
      LEFT JOIN pg_class par ON par.oid=co.confrelid WHERE cl.relnamespace='public'::regnamespace
      ORDER BY cl.relname,co.contype,co.conname""")
    counts=Counter()
    edges=[]
    for t,kind,name,ddl,keys,parent,other in c.fetchall():
        counts[kind]+=1
        table[t]['rules'].append([name,ddl])
        if kind=='p':
            table[t]['pk']=keys
        if kind=='f':
            edges.append(dict(child=t,parent=parent,keys=keys,other=other))
    for edge in edges:
        m=table[edge['child']]
        edge['one']=set(m['pk'])<=set(edge['keys'])
        edge['optional']=any(f[0] in edge['keys'] and f[2]=="可空" for f in m['cols'])
    c.execute("""SELECT tablename,indexname,indexdef FROM pg_indexes i WHERE schemaname='public'
        AND NOT EXISTS(SELECT FROM pg_constraint WHERE conindid=to_regclass(i.indexname)
          AND contype IN ('p','u')) ORDER BY indexname""")
    indexes=c.fetchall()
    require({x[1] for x in indexes}==set(INDEX),"index drift")
    for t,name,ddl in indexes:
        table[t]["idx"].append([ddl,INDEX[name]])
    c.execute("""SELECT relname,pg_get_triggerdef(g.oid) FROM pg_trigger g
        JOIN pg_class t ON t.oid=g.tgrelid WHERE NOT tgisinternal AND t.relnamespace='public'::regnamespace
        ORDER BY tgname""")
    triggers=c.fetchall()
    for t,ddl in triggers:
        table[t]["triggers"].append(ddl)
    c.execute("SELECT viewname FROM pg_views WHERE schemaname='public'")
    require(set(VIEW)=={x[0] for x in c.fetchall()},"view drift")
    print("PostgreSQL",version,"tables",len(table),"columns",sum(len(x['cols']) for x in table.values()),
          "constraints",dict(counts),"explicit indexes",len(indexes),"triggers",len(triggers),"views",len(VIEW))
    return dict(version=version,tables=table,edges=edges,views=VIEW)


def write(data):
    template=(ROOT/"design/database.template.html").read_text("utf8")
    (ROOT/"design/database.html").write_text(template.replace("__CATALOG__",json.dumps(data,ensure_ascii=False).replace("<","\\u003c")),"utf8")


if __name__=="__main__":
    with sandbox() as db:
        with db,db.cursor() as c:
            c.execute((ROOT/"schema.sql").read_text("utf8"))
        install_permissions(db,db.info.password)
        with db,db.cursor() as c:
            data=extract(c)
    write(data)
