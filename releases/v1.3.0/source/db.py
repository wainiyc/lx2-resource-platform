# -*- coding: utf-8 -*-
"""林西县第二小学教学资源平台 —— 数据库层

生产环境：MySQL（PyMySQL），连接信息由 init.html 初始化时写入 config.json。
测试开关：设置环境变量 LX2_DB_DRIVER=sqlite 时使用 sqlite3（仅用于本地自动化功能检查），
          可用 LX2_CONFIG_PATH / LX2_UPLOAD_DIR / LX2_SQLITE_PATH 指定临时路径。

所有建表 SQL 使用两种数据库都兼容的写法，主键统一为后端生成的字符串 ID，
因此同一套逻辑可在 MySQL 与 sqlite 下运行。
"""
import hashlib
import json
import os
import random
import re
import secrets
import sqlite3
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get('LX2_CONFIG_PATH', str(BASE_DIR / 'config.json')))
UPLOAD_DIR = Path(os.environ.get('LX2_UPLOAD_DIR', str(BASE_DIR / 'uploads')))
SQLITE_PATH = Path(os.environ.get('LX2_SQLITE_PATH', str(BASE_DIR / '.lx2_test.db')))
DRIVER = os.environ.get('LX2_DB_DRIVER', 'mysql').lower()

MAX_FILE_BYTES = 10 * 1024 * 1024 * 1024          # 第 21 条：10G = 10 × 1024 MB
DEMO_VIDEO = 'https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4'

TABLES = ['subjects', 'grades', 'categories', 'resources', 'settings']
TABLE_LABELS = {
    'subjects': '学科',
    'grades': '年级',
    'categories': '资源分类',
    'resources': '资源',
    'settings': '系统配置',
}

SUBJECT_SEED = ['语文', '数学', '英语', '科学', '道德与法治', '音乐', '美术', '体育', '信息技术']
GRADE_SEED = ['一年级', '二年级', '三年级', '四年级', '五年级', '六年级']
CATEGORY_SEED = ['课件', '教案', '试卷', '素材', '微课']

# 30 条演示资源：[名称, 分享人, 分类, 年级, 学科, 扩展名, 大小MB, 是否视频, 下载数]
RAW_SEED = [
    ['一年级语文上册《汉语拼音》教学课件', '张晓敏', '课件', '一年级', '语文', 'pptx', 8.7, 0, 37],
    ['三年级数学期末复习试卷（含答案）', '李国强', '试卷', '三年级', '数学', 'docx', 2.1, 0, 128],
    ['《圆的面积》课堂实录微课', '王海燕', '微课', '六年级', '数学', 'mp4', 52, 1, 52],
    ['四年级英语单词卡片素材包', '赵丽', '素材', '四年级', '英语', 'jpg', 3.1, 0, 9],
    ['五年级科学《植物的光合作用》教案', '孙明远', '教案', '五年级', '科学', 'pdf', 1.2, 0, 61],
    ['二年级语文古诗配画课件', '周雅琴', '课件', '二年级', '语文', 'pdf', 4.2, 0, 23],
    ['校园运动会精彩集锦', '吴斌', '素材', '三年级', '体育', 'mp4', 94, 1, 7],
    ['六年级数学易错题汇总表', '郑文华', '试卷', '六年级', '数学', 'xlsx', 0.65, 0, 86],
    ['《我们的班级》道德与法治课件', '冯雪', '课件', '四年级', '道德与法治', 'pptx', 6.3, 0, 18],
    ['五年级美术《水墨画入门》微课', '陈静', '微课', '五年级', '美术', 'mp4', 34, 1, 44],
    ['一年级数学 20 以内加减法练习', '褚红梅', '试卷', '一年级', '数学', 'docx', 1.8, 0, 133],
    ['六年级语文毕业复习资料汇编', '卫东升', '教案', '六年级', '语文', 'pdf', 2.1, 0, 71],
    ['三年级英语《My Family》对话课件', '蒋丽华', '课件', '三年级', '英语', 'pptx', 5.2, 0, 26],
    ['二年级数学《认识钟表》教案', '沈建国', '教案', '二年级', '数学', 'docx', 0.9, 0, 15],
    ['四年级科学《电路连接》实验素材', '韩晓芳', '素材', '四年级', '科学', 'jpg', 2.4, 0, 31],
    ['五年级语文《草船借箭》课件', '杨志强', '课件', '五年级', '语文', 'pptx', 7.8, 0, 58],
    ['一年级音乐《小星星》课堂实录微课', '朱美玲', '微课', '一年级', '音乐', 'mp4', 28, 1, 19],
    ['六年级英语毕业模拟试卷', '秦卫东', '试卷', '六年级', '英语', 'docx', 1.6, 0, 47],
    ['三年级道德与法治《安全出行》教案', '许红', '教案', '三年级', '道德与法治', 'pdf', 0.8, 0, 22],
    ['五年级体育《立定跳远》示范视频', '何建军', '素材', '五年级', '体育', 'mp4', 66, 1, 12],
    ['二年级美术《彩泥小动物》素材包', '吕秀兰', '素材', '二年级', '美术', 'jpg', 3.6, 0, 28],
    ['四年级数学《平行四边形》课件', '施国庆', '课件', '四年级', '数学', 'pptx', 6.9, 0, 39],
    ['一年级语文识字卡片素材', '张桂芳', '素材', '一年级', '语文', 'jpg', 1.3, 0, 17],
    ['六年级科学《地球的运动》课件', '孔祥瑞', '课件', '六年级', '科学', 'pptx', 8.1, 0, 33],
    ['三年级音乐《春天在哪里》微课', '曹丽娟', '微课', '三年级', '音乐', 'mp4', 22, 1, 24],
    ['五年级英语《My Weekend》教案', '严国栋', '教案', '五年级', '英语', 'pdf', 1.1, 0, 41],
    ['二年级体育《跳绳》活动视频', '华晓峰', '素材', '二年级', '体育', 'mp4', 45, 1, 8],
    ['四年级语文《观潮》课件', '金凤英', '课件', '四年级', '语文', 'pptx', 5.7, 0, 55],
    ['六年级信息技术《Scratch 入门》微课', '魏天明', '微课', '六年级', '信息技术', 'mp4', 38, 1, 29],
    ['三年级数学《时分秒》练习卷', '陶爱华', '试卷', '三年级', '数学', 'docx', 1.5, 0, 63],
]

DDL = {
    'subjects': """CREATE TABLE IF NOT EXISTS subjects (
        id VARCHAR(40) NOT NULL PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        created_at VARCHAR(30) NOT NULL
    )""",
    'grades': """CREATE TABLE IF NOT EXISTS grades (
        id VARCHAR(40) NOT NULL PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        created_at VARCHAR(30) NOT NULL
    )""",
    'categories': """CREATE TABLE IF NOT EXISTS categories (
        id VARCHAR(40) NOT NULL PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        created_at VARCHAR(30) NOT NULL
    )""",
    'resources': """CREATE TABLE IF NOT EXISTS resources (
        id VARCHAR(40) NOT NULL PRIMARY KEY,
        name VARCHAR(255) NOT NULL,
        teacher VARCHAR(100) NOT NULL,
        category_id VARCHAR(40) NOT NULL,
        grade_id VARCHAR(40) NOT NULL,
        subject_id VARCHAR(40) NOT NULL,
        stored_name VARCHAR(255) NOT NULL DEFAULT '',
        original_name VARCHAR(255) NOT NULL DEFAULT '',
        file_ext VARCHAR(20) NOT NULL DEFAULT '',
        file_hash VARCHAR(128) NOT NULL DEFAULT '',
        quick_hash VARCHAR(32) NOT NULL DEFAULT '',
        file_size BIGINT NOT NULL DEFAULT 0,
        is_video INTEGER NOT NULL DEFAULT 0,
        is_demo INTEGER NOT NULL DEFAULT 0,
        upload_time VARCHAR(30) NOT NULL,
        download_count INTEGER NOT NULL DEFAULT 0,
        video_url VARCHAR(500) NOT NULL DEFAULT ''
    )""",
    'settings': """CREATE TABLE IF NOT EXISTS settings (
        skey VARCHAR(60) NOT NULL PRIMARY KEY,
        svalue VARCHAR(500) NOT NULL
    )""",
}

VIDEO_EXTS = {'mp4', 'webm', 'mov', 'm4v', 'mkv', 'avi', 'mp3', 'wav'}


# ---------------------------------------------------------------- 配置
def load_config():
    if not CONFIG_PATH.exists():
        return None
    try:
        return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    except Exception:
        return None


def save_config(cfg):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        os.chmod(str(CONFIG_PATH), 0o600)   # 数据库密码仅本机可读
    except Exception:
        pass


def db_ready():
    cfg = load_config()
    return bool(cfg and cfg.get('initialized'))


def get_secret():
    cfg = load_config()
    if cfg and cfg.get('secret_key'):
        return cfg['secret_key']
    return 'lx2-temporary-secret-before-initialization'


def public_db_info():
    """返回可展示给前端的连接信息（绝不包含密码）。"""
    cfg = load_config() or {}
    return {
        'host': cfg.get('host', '127.0.0.1'),
        'port': cfg.get('port', 3306),
        'name': cfg.get('name', ''),
        'charset': cfg.get('charset', 'utf8mb4'),
        'user': cfg.get('user', 'root'),
    }


def check_db_name(name):
    return bool(re.match(r'^[A-Za-z0-9_]{1,64}$', name or ''))


# ---------------------------------------------------------------- 连接与 SQL
def connect(cfg=None, with_db=True):
    if DRIVER == 'sqlite':
        SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(SQLITE_PATH), timeout=30)
        conn.row_factory = sqlite3.Row
        return conn
    import pymysql
    cfg = cfg or load_config()
    if not cfg:
        raise RuntimeError('尚未配置数据库连接')
    kwargs = dict(
        host=cfg.get('host', '127.0.0.1'),
        port=int(cfg.get('port', 3306)),
        user=cfg.get('user', ''),
        password=cfg.get('password', ''),
        charset=cfg.get('charset', 'utf8mb4'),
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
        connect_timeout=10,
    )
    if with_db and cfg.get('name'):
        kwargs['database'] = cfg['name']
    return pymysql.connect(**kwargs)


def adapt(sql):
    return sql.replace('%s', '?') if DRIVER == 'sqlite' else sql


def get_conn():
    from flask import g
    if 'lx2_db' not in g:
        g.lx2_db = connect()
    return g.lx2_db


def close_conn(_exc=None):
    from flask import g
    conn = g.pop('lx2_db', None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def execute(sql, params=(), conn=None):
    own = conn is None
    c = conn or get_conn()
    cur = c.cursor()
    cur.execute(adapt(sql), params)
    last_id = getattr(cur, 'lastrowid', None)
    cur.close()
    if own:
        c.commit()
    return last_id


def query(sql, params=(), conn=None):
    c = conn or get_conn()
    cur = c.cursor()
    cur.execute(adapt(sql), params)
    rows = cur.fetchall()
    cur.close()
    return [dict(r) for r in rows]


def query_one(sql, params=(), conn=None):
    rows = query(sql, params, conn=conn)
    return rows[0] if rows else None


def get_setting(key, default=''):
    if not db_ready():
        return default
    row = query_one('SELECT svalue FROM settings WHERE skey=%s', (key,))
    return row['svalue'] if row else default


def set_setting(key, value):
    row = query_one('SELECT svalue FROM settings WHERE skey=%s', (key,))
    if row:
        execute('UPDATE settings SET svalue=%s WHERE skey=%s', (value, key))
    else:
        execute('INSERT INTO settings (skey, svalue) VALUES (%s, %s)', (key, value))


# ---------------------------------------------------------------- 工具
def gen_unique_id():
    """第 17 条：毫秒时间戳 + 随机数，保证唯一；同时作为存储文件名。"""
    return 'r' + str(int(time.time() * 1000)) + str(random.randint(1000, 9999))


def now_str():
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())


def fnv1a_bytes(data):
    """与前端 fnv1a() 完全一致的 32 位 FNV-1a，用于选中文件后立即判重。"""
    h = 0x811c9dc5
    for b in data:
        h ^= b
        h = (h * 0x01000193) & 0xffffffff
    return 'h%08x' % h


class UploadTooLarge(Exception):
    """上传文件超过大小上限。"""


def file_hashes(path, size):
    """返回 (完整 SHA-256, 快速指纹)；快速指纹只读取首尾各 4MB，10G 文件也不会卡住。"""
    chunk = 4 * 1024 * 1024
    sha = hashlib.sha256()
    with open(path, 'rb') as fp:
        head = fp.read(chunk)
        fp.seek(0)                      # 完整哈希必须包含前 4MB，不能从 4MB 之后才算
        while True:
            block = fp.read(1024 * 1024)
            if not block:
                break
            sha.update(block)
        tail = b''
        if size > chunk * 2:
            fp.seek(-chunk, 2)
            tail = fp.read(chunk)
    return sha.hexdigest(), fnv1a_bytes(head + tail)


def _consume_blocks(blocks, path, limit=None):
    """把任意来源的字节块顺序写入 path，同时算好完整 SHA-256 与首尾 4MB 快速指纹。"""
    chunk = 4 * 1024 * 1024
    sha = hashlib.sha256()
    head = bytearray()
    size = 0
    with open(path, 'wb') as out:
        for block in blocks:
            if not block:
                continue
            out.write(block)
            sha.update(block)
            if len(head) < chunk:
                head.extend(block[:chunk - len(head)])
            size += len(block)
            if limit is not None and size > limit:
                raise UploadTooLarge('文件超过 10G 上限，不允许上传')
    tail = b''
    if size > chunk * 2:
        with open(path, 'rb') as fp:
            fp.seek(-chunk, 2)
            tail = fp.read(chunk)
    return size, sha.hexdigest(), fnv1a_bytes(bytes(head) + tail)


def save_upload_stream(stream, path, limit=None):
    """流式保存上传文件（一次 I/O 完成），返回 (size, full_sha256, quick_hash)。"""
    def blocks():
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            yield block
    return _consume_blocks(blocks(), path, limit)


def merge_chunks(part_paths, path, limit=None):
    """按序合并分片并同步算哈希，返回 (size, full_sha256, quick_hash)。"""
    def blocks():
        for part in part_paths:
            with open(part, 'rb') as fp:
                while True:
                    block = fp.read(1024 * 1024)
                    if not block:
                        break
                    yield block
    return _consume_blocks(blocks(), path, limit)


def ext_of(name):
    m = re.search(r'\.([^.]+)$', name or '')
    return m.group(1).lower() if m else ''


# ---------------------------------------------------------------- 初始化
def test_connection(cfg):
    """只测试 MySQL 连接，不建库不改数据。返回服务器版本字符串。"""
    if not check_db_name(cfg.get('name', '')):
        raise ValueError('数据库名只能包含字母、数字与下划线')
    if DRIVER == 'sqlite':
        conn = connect()
        cur = conn.cursor()
        cur.execute('SELECT sqlite_version() AS v')
        v = cur.fetchone()[0]
        cur.close()
        conn.close()
        return 'SQLite（测试模式） ' + str(v)
    conn = connect(cfg, with_db=False)
    try:
        cur = conn.cursor()
        cur.execute('SELECT VERSION() AS v')
        row = cur.fetchone()
        cur.close()
        return str(row['v'] if isinstance(row, dict) else row[0])
    finally:
        conn.close()


def initialize(cfg, logs):
    """连接数据库并创建所需数据表、写入初始配置与演示数据。"""
    def log(text, kind='ok'):
        logs.append({'text': text, 'kind': kind})

    required = ['host', 'port', 'name', 'charset', 'user', 'password']
    for key in required:
        if not str(cfg.get(key, '')).strip():
            raise ValueError('缺少连接信息：' + key)
    if not check_db_name(cfg['name']):
        raise ValueError('数据库名只能包含字母、数字与下划线')
    try:
        port = int(cfg['port'])
        if not (1 <= port <= 65535):
            raise ValueError
    except Exception:
        raise ValueError('端口需为 1～65535 的数字')
    cfg = dict(cfg)
    cfg['port'] = port

    log('校验连接信息完成：' + str(cfg['host']) + ':' + str(port) + ' / ' + str(cfg['name']))
    version = test_connection(cfg)
    log('连接数据库服务器成功（' + version + '）')

    if DRIVER == 'mysql':
        # 宝塔面板创建的数据库账号通常只拥有该库权限，此时不应执行 CREATE DATABASE。
        # 先直连目标库，连得上就跳过建库；只有确实不存在时才尝试创建。
        probe = None
        try:
            probe = connect(cfg, with_db=True)
            probe.close()
            probe = None
            log('数据库 ' + str(cfg['name']) + ' 已存在且可连接，跳过建库')
        except Exception:
            if probe is not None:
                try:
                    probe.close()
                except Exception:
                    pass
            raw = connect(cfg, with_db=False)
            try:
                cur = raw.cursor()
                cur.execute('CREATE DATABASE IF NOT EXISTS `' + cfg['name'] +
                            '` CHARACTER SET ' + ('utf8mb4' if cfg['charset'] == 'utf8mb4' else 'utf8') +
                            ' COLLATE ' + ('utf8mb4_unicode_ci' if cfg['charset'] == 'utf8mb4' else 'utf8_general_ci'))
                cur.close()
                raw.commit()
            finally:
                raw.close()
            log('已创建数据库 ' + str(cfg['name']))
    else:
        log('测试模式：使用本地 sqlite 文件')

    conn = connect(cfg, with_db=True)
    try:
        for table in TABLES:
            cur = conn.cursor()
            cur.execute(DDL[table])
            cur.close()
            conn.commit()
            log('创建数据表 ' + table + '（' + TABLE_LABELS[table] + '）')

        created = now_str()
        for table, names in (('subjects', SUBJECT_SEED), ('grades', GRADE_SEED), ('categories', CATEGORY_SEED)):
            for i, nm in enumerate(names):
                row = query_one('SELECT id FROM ' + table + ' WHERE name=%s', (nm,), conn=conn)
                if not row:
                    execute('INSERT INTO ' + table + ' (id, name, created_at) VALUES (%s, %s, %s)',
                            (table[:1] + str(i + 1), nm, created), conn=conn)
        conn.commit()
        log('写入初始学科 / 年级 / 资源分类字典')

        for key, value in (('password', 'admin123'), ('initialized', '1')):
            row = query_one('SELECT svalue FROM settings WHERE skey=%s', (key,), conn=conn)
            if row:
                execute('UPDATE settings SET svalue=%s WHERE skey=%s', (value, key), conn=conn)
            else:
                execute('INSERT INTO settings (skey, svalue) VALUES (%s, %s)', (key, value), conn=conn)
        conn.commit()
        log('写入系统配置（后台初始密码 admin123）')

        cnt = query_one('SELECT COUNT(*) AS c FROM resources', conn=conn)
        if not cnt or cnt['c'] == 0:
            subj = {r['name']: r['id'] for r in query('SELECT id, name FROM subjects', conn=conn)}
            grad = {r['name']: r['id'] for r in query('SELECT id, name FROM grades', conn=conn)}
            cate = {r['name']: r['id'] for r in query('SELECT id, name FROM categories', conn=conn)}
            for i, r in enumerate(RAW_SEED):
                nm, teacher, cat, grade, subject, ext, size_mb, is_video, downloads = r
                p = lambda n: str(n).zfill(2)
                seed_time = '2026-11-' + p(i % 6 + 1) + ' ' + p((i * 3 + 8) % 24) + ':' + p((i * 7 + 5) % 60) + ':00'
                execute(
                    'INSERT INTO resources (id, name, teacher, category_id, grade_id, subject_id, '
                    'stored_name, original_name, file_ext, file_hash, quick_hash, file_size, is_video, '
                    'is_demo, upload_time, download_count, video_url) '
                    'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    ('demo' + str(i + 1), nm, teacher, cate.get(cat, ''), grad.get(grade, ''),
                     subj.get(subject, ''), '', nm + '.' + ext, ext, '', '',
                     int(size_mb * 1048576), 1 if is_video else 0, 1, seed_time, downloads,
                     DEMO_VIDEO if is_video else ''),
                    conn=conn)
            conn.commit()
            log('写入 30 条演示资源（无实际文件，可在后台删除）', 'info')
        else:
            log('资源表已有数据，跳过演示数据写入', 'info')

        log('数据表校验完成，共 ' + str(len(TABLES)) + ' 张表', 'info')
    finally:
        conn.close()

    save_config({
        'host': cfg['host'], 'port': port, 'name': cfg['name'], 'charset': cfg['charset'],
        'user': cfg['user'], 'password': cfg['password'],
        'initialized': True,
        'secret_key': secrets.token_hex(32),
        'init_time': now_str(),
    })
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    log('配置已写入 config.json，上传目录已就绪')
    log('初始化完成', 'ok')
    return True
