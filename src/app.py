# -*- coding: utf-8 -*-
"""林西县第二小学教学资源平台 —— Flask 后端

页面统一放在网站根目录（/、/index.html、/admin.html、/init.html），
页面之间用同级相对路径互链；前端调用的接口一律写成不带前导斜杠的 api/xxx。
"""
import functools
import json
import os
import re
import shutil
import time
from pathlib import Path

from flask import (Flask, Response, abort, jsonify, redirect, request,
                   send_file, session)

import db

BASE_DIR = Path(__file__).resolve().parent
MAX_BODY = db.MAX_FILE_BYTES + 16 * 1024 * 1024   # 预留 multipart 边界开销

# 后端版本号：与前台 / 后台页面里的 CLIENT_VERSION 必须一致。
# 用途：上传报 405 时，一眼判断服务器上跑的 app.py 是不是最新版。
APP_VERSION = '1.3.0'
APP_BUILD = '2026-11-07'
APP_FEATURES = ('chunk-upload', 'range-preview', 'dict-sync', 'password', 'version-check')

app = Flask(__name__, static_folder=None)
app.config.update(
    MAX_CONTENT_LENGTH=MAX_BODY,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    JSON_AS_ASCII=False,
)
app.json.ensure_ascii = False
app.secret_key = db.get_secret()
app.teardown_appcontext(db.close_conn)

DICT_MAP = {
    'subject': ('subjects', 'subject_id', '学科'),
    'grade': ('grades', 'grade_id', '年级'),
    'category': ('categories', 'category_id', '资源分类'),
}


# ---------------------------------------------------------------- 通用
@app.before_request
def before():
    app.secret_key = db.get_secret()          # 多进程 gunicorn 下保持一致
    path = request.path
    init_apis = ('/api/init/status', '/api/init/test', '/api/init/run', '/api/version')
    if path.startswith('/api/') and path not in init_apis and not db.db_ready():
        return jsonify(ok=False, error='系统尚未初始化，请先访问 init.html 完成数据库初始化'), 503


@app.errorhandler(413)
def too_large(_e):
    return jsonify(ok=False, error='文件超过 10G 上限，不允许上传'), 413


@app.errorhandler(404)
def not_found(_e):
    if request.path.startswith('/api/'):
        return jsonify(ok=False, error='接口不存在（后端版本 %s，可能是旧版代码）' % APP_VERSION,
                       version=APP_VERSION), 404
    return Response('页面不存在', status=404, mimetype='text/plain; charset=utf-8')


@app.errorhandler(405)
def method_not_allowed(_e):
    """405 最常见的原因：服务器上跑的还是旧版 app.py。

    旧版只有 PUT/DELETE 的 api/admin/resources/<rid> 规则，POST 到
    api/admin/resources/chunk 会被当成 rid="chunk" 匹配上，于是返回 405。
    """
    if request.path.startswith('/api/'):
        msg = ('该接口不支持 %s 请求。若是后台上传文件时报这个错，说明服务器上的 app.py 不是最新版'
               '（缺少 api/admin/resources/chunk 分片上传接口）；请重新上传 app.py、db.py，'
               '在宝塔「Python 项目」里点「重启」，再按 Ctrl+F5 刷新页面重试。'
               '当前后端版本：%s' % (request.method, APP_VERSION))
        return jsonify(ok=False, error=msg, version=APP_VERSION), 405
    return Response('请求方法不被允许', status=405, mimetype='text/plain; charset=utf-8')


@app.after_request
def stamp_version(resp):
    """每个响应都带版本号：浏览器 F12 → 网络 → 响应头即可确认服务器版本。"""
    resp.headers['X-App-Version'] = APP_VERSION
    return resp


def ok(**kwargs):
    data = {'ok': True}
    data.update(kwargs)
    return jsonify(data)


def fail(message, code=400):
    return jsonify(ok=False, error=message), code


def admin_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get('authed'):
            return fail('登录已失效，请重新输入管理密码', 401)
        return fn(*args, **kwargs)
    return wrapper


def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def page_file(name):
    path = BASE_DIR / name
    if not path.exists():
        abort(404)
    return send_file(str(path), mimetype='text/html; charset=utf-8', conditional=True)


# ---------------------------------------------------------------- 版本自检（无需初始化）
@app.route('/api/version')
def api_version():
    """服务器实际运行的代码版本；前台/后台页面用它判断部署是否已更新。"""
    return ok(version=APP_VERSION, build=APP_BUILD, features=list(APP_FEATURES),
              max_file_bytes=db.MAX_FILE_BYTES)


# ---------------------------------------------------------------- 页面（同级相对路径互链）
@app.route('/')
@app.route('/index.html')
def page_index():
    if not db.db_ready():
        return redirect('init.html', code=302)
    return page_file('index.html')


@app.route('/admin.html')
def page_admin():
    if not db.db_ready():
        return redirect('init.html', code=302)
    return page_file('admin.html')


@app.route('/init.html')
def page_init():
    return page_file('init.html')


# ---------------------------------------------------------------- 初始化
@app.route('/api/init/status')
def init_status():
    cfg = db.load_config()
    if not (cfg and cfg.get('initialized')):
        return ok(initialized=False, tables=db.TABLES, db=db.public_db_info())
    try:
        conn = db.connect()
        cur = conn.cursor()
        cur.execute('SELECT COUNT(*) AS c FROM settings')
        cur.fetchone()
        cur.close()
        conn.close()
        return ok(initialized=True, tables=db.TABLES, db=db.public_db_info(),
                  init_time=cfg.get('init_time', ''))
    except Exception as exc:
        return ok(initialized=False, tables=db.TABLES, db=db.public_db_info(),
                  error='数据库连接失败：' + str(exc))


@app.route('/api/init/test', methods=['POST'])
def init_test():
    cfg = json_body()
    try:
        version = db.test_connection(cfg)
        return ok(message='连接成功', version=version)
    except Exception as exc:
        return fail('连接失败：' + str(exc))


@app.route('/api/init/run', methods=['POST'])
def init_run():
    cfg = json_body()
    logs = []
    try:
        db.initialize(cfg, logs)
        app.secret_key = db.get_secret()
        return ok(logs=logs, tables=db.TABLES)
    except Exception as exc:
        logs.append({'text': '初始化失败：' + str(exc), 'kind': 'warn'})
        return jsonify(ok=False, error=str(exc), logs=logs), 400


# ---------------------------------------------------------------- 前台
RESOURCE_SELECT = (
    'SELECT r.*, c.name AS category_name, g.name AS grade_name, s.name AS subject_name '
    'FROM resources r '
    'LEFT JOIN categories c ON c.id = r.category_id '
    'LEFT JOIN grades g ON g.id = r.grade_id '
    'LEFT JOIN subjects s ON s.id = r.subject_id '
)


def build_where(args, by_id=False):
    where, params = [], []
    kw = (args.get('search') or '').strip()
    if kw:
        where.append('(r.name LIKE %s OR r.teacher LIKE %s OR s.name LIKE %s OR c.name LIKE %s)')
        like = '%' + kw + '%'
        params.extend([like, like, like, like])
    for key, col in (('category', 'c.name'), ('grade', 'g.name'), ('subject', 's.name')):
        value = (args.get(key) or '').strip()
        if value:
            where.append(col + ' = %s')
            params.append(value)
    if by_id and (args.get('category_id') or '').strip():
        where.append('r.category_id = %s')
        params.append(args.get('category_id'))
    return (' AND '.join(where) if where else '1=1'), params


def public_item(r):
    """前台字段：不返回下载数量（第 15 条：仅后台显示）。"""
    return {
        'id': r['id'],
        'name': r['name'],
        'teacher': r['teacher'],
        'category': r['category_name'] or '—',
        'grade': r['grade_name'] or '—',
        'subject': r['subject_name'] or '—',
        'format': (r['file_ext'] or '文件').upper(),
        'is_video': bool(r['is_video']),
        'video_url': r['video_url'] or '',
        'file_size': r['file_size'],
        'has_file': bool(r['stored_name']),
    }


def admin_item(r):
    return {
        'id': r['id'],
        'name': r['name'],
        'teacher': r['teacher'],
        'category_id': r['category_id'],
        'grade_id': r['grade_id'],
        'subject_id': r['subject_id'],
        'category': r['category_name'] or '—',
        'grade': r['grade_name'] or '—',
        'subject': r['subject_name'] or '—',
        'stored_name': r['stored_name'],
        'original_name': r['original_name'],
        'file_ext': r['file_ext'],
        'upload_time': r['upload_time'],
        'file_size': r['file_size'],
        'downloads': r['download_count'],
        'has_file': bool(r['stored_name']),
    }


def list_resources(args, by_id=False, page_size=8):
    where, params = build_where(args, by_id=by_id)
    try:
        page = max(1, int(args.get('page', 1)))
    except Exception:
        page = 1
    size = max(1, min(50, int(page_size)))
    total = db.query_one('SELECT COUNT(*) AS c FROM resources r '
                         'LEFT JOIN categories c ON c.id = r.category_id '
                         'LEFT JOIN grades g ON g.id = r.grade_id '
                         'LEFT JOIN subjects s ON s.id = r.subject_id '
                         'WHERE ' + where, tuple(params))['c']
    pages = max(1, (total + size - 1) // size)
    if page > pages:
        page = pages
    rows = db.query(RESOURCE_SELECT + ' WHERE ' + where +
                    ' ORDER BY r.upload_time DESC, r.id DESC LIMIT %s OFFSET %s',
                    tuple(params) + (size, (page - 1) * size))
    return rows, total, pages, page


@app.route('/api/meta')
def api_meta():
    total = db.query_one('SELECT COUNT(*) AS c FROM resources')['c']
    return ok(
        total=total,
        subjects=[x['name'] for x in db.query('SELECT name FROM subjects ORDER BY id')],
        grades=[x['name'] for x in db.query('SELECT name FROM grades ORDER BY id')],
        categories=[x['name'] for x in db.query('SELECT name FROM categories ORDER BY id')],
    )


@app.route('/api/resources')
def api_resources():
    try:
        size = int(request.args.get('page_size', 8))
    except Exception:
        size = 8
    rows, total, pages, page = list_resources(request.args, page_size=size)
    return ok(items=[public_item(r) for r in rows], total=total,
              page=page, pages=pages, page_size=size)


@app.route('/api/files/<rid>')
def api_file(rid):
    row = db.query_one('SELECT * FROM resources WHERE id=%s', (rid,))
    if not row or not row['stored_name']:
        abort(404)
    path = db.UPLOAD_DIR / row['stored_name']
    if not path.exists():
        abort(404)
    return send_file(str(path), conditional=True)     # 支持视频拖动 Range 请求


@app.route('/api/download/<rid>')
def api_download(rid):
    row = db.query_one('SELECT * FROM resources WHERE id=%s', (rid,))
    if not row:
        abort(404)
    db.execute('UPDATE resources SET download_count = download_count + 1 WHERE id=%s', (rid,))
    path = db.UPLOAD_DIR / row['stored_name'] if row['stored_name'] else None
    if path and path.exists():
        return send_file(str(path), as_attachment=True,
                         download_name=row['original_name'] or row['stored_name'],
                         conditional=True)
    # 演示资源没有真实文件：仍返回一个说明附件，保证点击下载不会出现 JSON/报错页
    text = ('该资源为系统初始化时写入的演示数据，暂无实际文件。\n'
            '请在管理后台删除演示资源，并上传真实文件后即可正常下载。\n\n'
            '资源名称：' + row['name'] + '\n').encode('utf-8')
    return Response(text, mimetype='text/plain; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="demo-notice.txt"'})


# ---------------------------------------------------------------- 后台：登录
@app.route('/api/admin/session')
def admin_session():
    return ok(authed=bool(session.get('authed')))


@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    pwd = str(json_body().get('password', ''))
    if pwd == db.get_setting('password', 'admin123'):
        session['authed'] = True
        return ok()
    return fail('密码错误，请重新输入', 401)


@app.route('/api/admin/logout', methods=['POST'])
def admin_logout():
    session.pop('authed', None)
    return ok()


@app.route('/api/admin/password', methods=['POST'])
@admin_required
def admin_password():
    data = json_body()
    old, new = str(data.get('old', '')), str(data.get('new', ''))
    if old != db.get_setting('password', 'admin123'):
        return fail('当前密码错误')
    if not new:
        return fail('请输入新密码')
    db.set_setting('password', new)
    return ok()


# ---------------------------------------------------------------- 后台：字典
def dict_kind(kind):
    if kind not in DICT_MAP:
        abort(404)
    return DICT_MAP[kind]


@app.route('/api/admin/options')
@admin_required
def admin_options():
    return ok(
        subjects=db.query('SELECT id, name FROM subjects ORDER BY id'),
        grades=db.query('SELECT id, name FROM grades ORDER BY id'),
        categories=db.query('SELECT id, name FROM categories ORDER BY id'),
    )


@app.route('/api/admin/dict/<kind>')
@admin_required
def dict_list(kind):
    table, ref, _label = dict_kind(kind)
    rows = db.query('SELECT d.id, d.name, '
                    '(SELECT COUNT(*) FROM resources r WHERE r.' + ref + ' = d.id) AS cnt '
                    'FROM ' + table + ' d ORDER BY d.id')
    return ok(items=[{'id': r['id'], 'name': r['name'], 'count': r['cnt']} for r in rows])


@app.route('/api/admin/dict/<kind>', methods=['POST'])
@admin_required
def dict_create(kind):
    table, _ref, label = dict_kind(kind)
    name = str(json_body().get('name', '')).strip()
    if not name:
        return fail('请输入' + label + '名称')
    if db.query_one('SELECT id FROM ' + table + ' WHERE name=%s', (name,)):
        return fail('已存在同名' + label)
    uid = db.gen_unique_id()
    db.execute('INSERT INTO ' + table + ' (id, name, created_at) VALUES (%s, %s, %s)',
               (uid, name, db.now_str()))
    return ok(id=uid, name=name)


@app.route('/api/admin/dict/<kind>/<did>', methods=['PUT'])
@admin_required
def dict_update(kind, did):
    table, _ref, label = dict_kind(kind)
    name = str(json_body().get('name', '')).strip()
    if not name:
        return fail('请输入' + label + '名称')
    if not db.query_one('SELECT id FROM ' + table + ' WHERE id=%s', (did,)):
        return fail('记录不存在', 404)
    dup = db.query_one('SELECT id FROM ' + table + ' WHERE name=%s AND id<>%s', (name, did))
    if dup:
        return fail('已存在同名' + label)
    db.execute('UPDATE ' + table + ' SET name=%s WHERE id=%s', (name, did))
    return ok()


@app.route('/api/admin/dict/<kind>/<did>', methods=['DELETE'])
@admin_required
def dict_delete(kind, did):
    table, ref, label = dict_kind(kind)
    item = db.query_one('SELECT name FROM ' + table + ' WHERE id=%s', (did,))
    if not item:
        return fail('记录不存在', 404)
    used = db.query_one('SELECT COUNT(*) AS c FROM resources WHERE ' + ref + '=%s', (did,))['c']
    if used:
        return fail('该' + label + '下仍存在 ' + str(used) + ' 个资源，禁止删除', 409)
    db.execute('DELETE FROM ' + table + ' WHERE id=%s', (did,))
    return ok()


# ---------------------------------------------------------------- 后台：资源
@app.route('/api/admin/resources')
@admin_required
def admin_resources():
    rows, total, pages, page = list_resources(request.args, by_id=True, page_size=10)
    return ok(items=[admin_item(r) for r in rows], total=total,
              page=page, pages=pages, page_size=10)


@app.route('/api/admin/resources/check', methods=['POST'])
@admin_required
def resource_check():
    """第 13/21 条：选中文件后立即按内容判断重复、并校验 10G 上限。"""
    data = json_body()
    try:
        size = int(data.get('size', 0))
    except Exception:
        size = 0
    quick = str(data.get('quick_hash', ''))
    if size > db.MAX_FILE_BYTES:
        return ok(exists=False, oversize=True, message='文件超过 10G 上限，不允许上传')
    row = None
    if quick:
        row = db.query_one(
            "SELECT id, name FROM resources WHERE quick_hash=%s AND file_size=%s AND quick_hash<>''",
            (quick, size))
    return ok(exists=bool(row), oversize=False,
              message='所选文件内容已存在，不允许再次上传' if row else '')


@app.route('/api/admin/resources', methods=['POST'])
@admin_required
def resource_upload():
    f = request.files.get('file')
    if f is None or not f.filename:
        return fail('请先选择要上传的文件')
    name = (request.form.get('name') or '').strip()
    teacher = (request.form.get('teacher') or '').strip()
    category_id = (request.form.get('category_id') or '').strip()
    grade_id = (request.form.get('grade_id') or '').strip()
    subject_id = (request.form.get('subject_id') or '').strip()
    if not name:
        return fail('请填写资源名称')
    if not teacher:
        return fail('请填写分享人')
    if not (category_id and grade_id and subject_id):
        return fail('请选择资源分类、年级与学科')
    for table, did in (('categories', category_id), ('grades', grade_id), ('subjects', subject_id)):
        if not db.query_one('SELECT id FROM ' + table + ' WHERE id=%s', (did,)):
            return fail('所选分类 / 年级 / 学科不存在')

    db.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    uid = db.gen_unique_id()
    tmp = db.UPLOAD_DIR / ('.tmp_' + uid)
    try:
        # 流式写盘并同步计算哈希，避免「写一遍再读一遍」导致大文件长时间无响应
        size, full_hash, quick_hash = db.save_upload_stream(
            f.stream, str(tmp), db.MAX_FILE_BYTES)
        dup = db.query_one(
            "SELECT id FROM resources WHERE file_hash=%s AND file_size=%s AND file_hash<>''",
            (full_hash, size))
        if dup:
            return fail('文件内容已存在，不允许再次上传', 409)

        ext = db.ext_of(f.filename)
        stored_name = uid + ('.' + ext if ext else '')
        final_path = db.UPLOAD_DIR / stored_name
        tmp.rename(final_path)
        tmp = None
        db.execute(
            'INSERT INTO resources (id, name, teacher, category_id, grade_id, subject_id, '
            'stored_name, original_name, file_ext, file_hash, quick_hash, file_size, is_video, '
            'is_demo, upload_time, download_count, video_url) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (uid, name, teacher, category_id, grade_id, subject_id,
             stored_name, f.filename, ext, full_hash, quick_hash, size,
             1 if ext in db.VIDEO_EXTS else 0, 0, db.now_str(), 0, ''))
        return ok(id=uid, stored_name=stored_name, file_size=size)
    except db.UploadTooLarge as exc:
        return fail(str(exc), 413)
    finally:
        if tmp is not None and tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass


def cleanup_stale_chunks(max_age=12 * 3600):
    """清理异常中断残留的分片目录，避免垃圾堆积。"""
    root = db.UPLOAD_DIR / '.chunks'
    if not root.exists():
        return
    now = time.time()
    for item in root.iterdir():
        try:
            if item.is_dir() and now - item.stat().st_mtime > max_age:
                shutil.rmtree(str(item), ignore_errors=True)
        except Exception:
            pass


@app.route('/api/admin/resources/chunk', methods=['POST'])
@admin_required
def resource_chunk():
    """分片上传：每片 4MB，单个请求体很小，不受 Nginx / 代理大请求体限制影响。"""
    upload_id = (request.form.get('upload_id') or '').strip()
    if not re.match(r'^[A-Za-z0-9_-]{1,64}$', upload_id):
        return fail('上传标识不合法')
    try:
        index = int(request.form.get('index', '-1'))
        total = int(request.form.get('total', '-1'))
    except Exception:
        return fail('分片序号不合法')
    if index < 0 or total < 1 or index >= total or total > 20000:
        return fail('分片序号超出范围')
    part = request.files.get('chunk')
    if part is None:
        return fail('缺少分片数据')
    if index == 0:
        cleanup_stale_chunks()
    folder = db.UPLOAD_DIR / '.chunks' / upload_id
    folder.mkdir(parents=True, exist_ok=True)
    part.save(str(folder / (str(index) + '.part')))
    return ok(index=index)


@app.route('/api/admin/resources/complete', methods=['POST'])
@admin_required
def resource_complete():
    """全部分片上传完成后合并、按完整内容判重并入库。"""
    upload_id = (request.form.get('upload_id') or '').strip()
    if not re.match(r'^[A-Za-z0-9_-]{1,64}$', upload_id):
        return fail('上传标识不合法')
    try:
        total = int(request.form.get('total', '0'))
    except Exception:
        return fail('分片总数不合法')
    if total < 1 or total > 20000:
        return fail('分片总数超出范围')
    name = (request.form.get('name') or '').strip()
    teacher = (request.form.get('teacher') or '').strip()
    original_name = (request.form.get('original_name') or '').strip() or 'upload.bin'
    category_id = (request.form.get('category_id') or '').strip()
    grade_id = (request.form.get('grade_id') or '').strip()
    subject_id = (request.form.get('subject_id') or '').strip()
    if not name:
        return fail('请填写资源名称')
    if not teacher:
        return fail('请填写分享人')
    if not (category_id and grade_id and subject_id):
        return fail('请选择资源分类、年级与学科')
    for table, did in (('categories', category_id), ('grades', grade_id), ('subjects', subject_id)):
        if not db.query_one('SELECT id FROM ' + table + ' WHERE id=%s', (did,)):
            return fail('所选分类 / 年级 / 学科不存在')

    folder = db.UPLOAD_DIR / '.chunks' / upload_id
    parts = [folder / (str(i) + '.part') for i in range(total)]
    if not all(p.exists() for p in parts):
        return fail('分片不完整，请重新上传', 409)

    uid = db.gen_unique_id()
    ext = db.ext_of(original_name)
    stored_name = uid + ('.' + ext if ext else '')
    final_path = db.UPLOAD_DIR / stored_name
    try:
        size, full_hash, quick_hash = db.merge_chunks(parts, str(final_path), db.MAX_FILE_BYTES)
    except db.UploadTooLarge as exc:
        final_path.unlink(missing_ok=True)
        shutil.rmtree(str(folder), ignore_errors=True)
        return fail(str(exc), 413)
    dup = db.query_one(
        "SELECT id FROM resources WHERE file_hash=%s AND file_size=%s AND file_hash<>''",
        (full_hash, size))
    if dup:
        final_path.unlink(missing_ok=True)
        shutil.rmtree(str(folder), ignore_errors=True)
        return fail('文件内容已存在，不允许再次上传', 409)
    db.execute(
        'INSERT INTO resources (id, name, teacher, category_id, grade_id, subject_id, '
        'stored_name, original_name, file_ext, file_hash, quick_hash, file_size, is_video, '
        'is_demo, upload_time, download_count, video_url) '
        'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
        (uid, name, teacher, category_id, grade_id, subject_id,
         stored_name, original_name, ext, full_hash, quick_hash, size,
         1 if ext in db.VIDEO_EXTS else 0, 0, db.now_str(), 0, ''))
    shutil.rmtree(str(folder), ignore_errors=True)
    return ok(id=uid, stored_name=stored_name, file_size=size)


@app.route('/api/admin/resources/<rid>', methods=['PUT'])
@admin_required
def resource_update(rid):
    """第 12 条：只改文字信息，不替换文件；时间、大小、下载数量由系统维护。"""
    if not db.query_one('SELECT id FROM resources WHERE id=%s', (rid,)):
        return fail('资源不存在', 404)
    data = json_body()
    name = str(data.get('name', '')).strip()
    teacher = str(data.get('teacher', '')).strip()
    category_id = str(data.get('category_id', '')).strip()
    grade_id = str(data.get('grade_id', '')).strip()
    subject_id = str(data.get('subject_id', '')).strip()
    if not name:
        return fail('请填写资源名称')
    if not teacher:
        return fail('请填写分享人')
    if not (category_id and grade_id and subject_id):
        return fail('请选择资源分类、年级与学科')
    for table, did in (('categories', category_id), ('grades', grade_id), ('subjects', subject_id)):
        if not db.query_one('SELECT id FROM ' + table + ' WHERE id=%s', (did,)):
            return fail('所选分类 / 年级 / 学科不存在')
    db.execute('UPDATE resources SET name=%s, teacher=%s, category_id=%s, grade_id=%s, '
               'subject_id=%s WHERE id=%s',
               (name, teacher, category_id, grade_id, subject_id, rid))
    return ok()


@app.route('/api/admin/resources/<rid>', methods=['DELETE'])
@admin_required
def resource_delete(rid):
    row = db.query_one('SELECT stored_name FROM resources WHERE id=%s', (rid,))
    if not row:
        return fail('资源不存在', 404)
    db.execute('DELETE FROM resources WHERE id=%s', (rid,))
    if row['stored_name']:
        path = db.UPLOAD_DIR / row['stored_name']
        if path.exists():
            try:
                path.unlink()
            except Exception:
                pass
    return ok()


# ---------------------------------------------------------------- 直接运行（开发调试用）
if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False, threaded=True)
