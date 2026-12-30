"""Build a local coursework hand-in from an allowlist. Never walk the database directory."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import argparse
import json
import re
import tempfile
from urllib.parse import unquote

from prepare import ROOT, load_batch

OUT = ROOT / '交付'
NAME = '新豆瓣'
PAGES = ('database_design', 'test_cases', 'data_sources', 'report')
SCREEN = '首页 同名检索 电影详情 图书详情 短评评分 高分榜 批量回滚 动态 清单'
GROUPS = {
    'scripts': 'collect_books collect_movies collect_movies_public collect_extras prepare cover_sources review_sources refresh_reviews import_batch enrich import_media local_pg setup_api migrate_api migrate_v5 catalog_docs',
    'pilot': 'check verify_pg audit_pg audit_final movie_sample',
    'demo': 'instance site_run check_site check_clean_site',
}
def read(rel):
    p = ROOT / rel
    if p.is_symlink() or p.resolve() != p or not p.is_file():
        raise ValueError(rel)
    return p.read_bytes()

def files(core=False):
    rows = load_batch()
    if Counter(w['kind'] for w in rows) != {'movie':50,'book':50}:
        raise ValueError('wrong selection')
    names = ['启动全站演示.cmd','requirements.txt','pilot/requirements.txt','pilot/observations.json','schema.sql',
             'design/api_permissions.sql','design/cover_sources.json','design/database.html',
             'design/database.template.html','demo/verify_rankings.sql','docs/openapi.json',
             'private/clean/works.json','private/clean/quality.json','private/clean/details.json']
    for directory, modules in GROUPS.items():
        names.extend(f'{directory}/{m}.py' for m in modules.split())
    for directory, patterns in [('backend',['*.py']),('frontend',['*.svg','*.js','*.html','*.css']),
                                ('tests',['test_*.py','conftest.py'])]:
        names.extend(p.relative_to(ROOT).as_posix() for pat in patterns for p in (ROOT/directory).glob(pat))
    for w in rows:
        key = w['kind']+'-'+w['id']
        if not re.fullmatch(r'(movie|book)-[0-9]+',key):
            raise ValueError(key)
        image = json.loads(read('private/artwork/'+key+'.json'))['file']
        if not re.fullmatch(key+r'\.(jpg|png|webp)',image):
            raise ValueError(image)
        names.extend(['private/clean/attribution/'+key+'.json','private/artwork/'+image,
                      'private/artwork/'+key+'.json'])
    result = {n: read(n) for n in sorted(names)}
    if core:
        return result
    for n in ['README.md','design/database-preview.png',
              'docs/evidence.txt', *[f'docs/{page}.md' for page in PAGES],
              *[f'private/site/{s}.png' for s in SCREEN.split()]]:
        result[n] = read(n)
    # Keep prompt wording. Remove only local identifiers and links into the development archive.
    log = read('docs/AI使用日志.md').decode('utf8').split('## 后续追加格式')[0]
    log = re.sub(r'C:\\Users\\[^\\\x60\s]+',r'%USERPROFILE%',log,flags=re.I)
    log = re.sub(r'chatgpt-conversation://[\w-]+','会话编号已隐去',log)
    log = re.sub(r'\[([^\]\n]+)\]\((?!https?://)([^)\n]+)\)',r'\1',log)
    result['docs/AI使用日志.md'] = log.replace('# AI 使用日志','# AI 使用日志\n\n课程副本已隐去系统用户名、会话编号和本机历史文件链接。阶段性结论按当时情况保留，最终结果见[完成报告](report.md)。',1).encode()
    result['.gitignore'] = b'.env\n.venv/\n__pycache__/\n*.py[cod]\n.pytest_cache/\n/private/*\n!/private/clean/\n!/private/artwork/\n!/private/site/\n/private/clean/db-check.json\n'
    result['.gitattributes'] = b'/private/clean/** -text\n/private/artwork/** -text\n*.jpg binary\n*.png binary\n*.pdf binary\n'
    for name, data in result.items():
        if name.endswith(('.md','.json','.txt','.py','.js','.html','.sql')):
            s = data.decode('utf8')
            if re.search(r'[A-Za-z]:[\\/](Users[\\/]|学校文件)|-----BEGIN .*PRIVATE KEY',s,re.I):
                raise ValueError('local path or secret: '+name)
            if name.endswith('.md'):
                for href in re.findall(r'\]\(([^()\n]+)\)',s):
                    if href.startswith(('https://','http://','#','mailto:')):
                        continue
                    key = ((ROOT/name).parent / unquote(href.split('#')[0])).resolve().relative_to(ROOT).as_posix()
                    if key not in result and not any(f.startswith(key+'/') for f in result):
                        raise ValueError((name,key))
    result['SHA256SUMS.txt'] = ''.join(f'{sha256(data).hexdigest()}  {n}\n' for n,data in sorted(result.items())).encode()
    return result

def archive(data, path):
    with ZipFile(path,'w',ZIP_DEFLATED,compresslevel=7) as z:
        for n,d in sorted(data.items()):
            z.writestr(NAME+'/'+n,d)
    with ZipFile(path) as z:
        if z.testzip() or len(z.namelist()) != len(data):
            raise ValueError('invalid zip')

def main():
    global OUT
    p = argparse.ArgumentParser()
    p.add_argument('--trial',action='store_true')
    p.add_argument('--edition', help='在交付目录下另存新版本，不覆盖已有文件')
    args = p.parse_args()
    if args.edition:
        if not re.fullmatch(r'[\w-]{1,36}',args.edition):
            p.error('版本名只允许中文、字母、数字、下划线和连字符')
        OUT = OUT/args.edition
    data = files(args.trial)
    if args.trial:
        dest = Path(tempfile.mkdtemp(dir=ROOT/'private',prefix='submission_trial_'))
        archive(data,dest/'check.zip')
        with ZipFile(dest/'check.zip') as z:
            z.extractall(dest)
        print(dest/NAME)
        return
    if OUT.resolve()!=OUT or (OUT/NAME).resolve()!=OUT/NAME:
        raise ValueError('unexpected destination')
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as folder:
        tmp = Path(folder)
        archive(data,tmp/'release.zip')
        with ZipFile(tmp/'release.zip') as z:
            z.extractall(tmp)
        for n,d in data.items():
            if (tmp/NAME/n).read_bytes()!=d:
                raise ValueError(n)
        # Avoid overwriting any student edits, local credentials, or a running copy.
        if any((OUT/n).exists() for n in [NAME,NAME+'.zip']):
            raise FileExistsError('先将原交付文件夹与压缩包另存，保留已有修改。')
        (tmp/NAME).rename(OUT/NAME)
        (tmp/'release.zip').rename(OUT/(NAME+'.zip'))
    print(len(data),'files validated, CRC and relative links OK', OUT)
if __name__=='__main__':
    main()
