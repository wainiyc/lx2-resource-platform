#!/bin/bash
# 林西县第二小学教学资源平台 —— 服务器部署自检（只读，不修改任何文件）
# 用法：把本文件放到项目目录，或直接指定目录
#   bash 部署自检.sh                     # 默认检查脚本所在目录
#   bash 部署自检.sh /www/wwwroot/xxx    # 指定项目目录

DIR="${1:-$(cd "$(dirname "$0")" && pwd)}"
cd "$DIR" 2>/dev/null || { echo "目录不存在：$DIR"; exit 1; }

echo "=============================================="
echo " 部署自检  目录：$DIR"
echo " 时间：$(date '+%Y-%m-%d %H:%M:%S')"
echo "=============================================="

echo
echo "[0] 目录冲突检查（宝塔把「网站根目录」也算已占用路径）"
if grep -rqsF "root $DIR;" /www/server/panel/vhost/nginx 2>/dev/null \
   || grep -rqsF "root $DIR/;" /www/server/panel/vhost/nginx 2>/dev/null; then
  echo "  ⚠️ 这个目录同时是某个网站的根目录"
  echo "     → 添加 Python 项目时会提示「该路径已存在其他项目」，两个服务抢同一个目录"
  echo "     → 建议把代码放到独立目录（如 /www/wwwroot/lx2res_app），网站只做反向代理"
else
  echo "  ✅ 不是网站根目录，可以直接建 Python 项目"
fi

echo
echo "[1] 关键文件是否齐全"
for f in app.py db.py wsgi.py requirements.txt index.html admin.html init.html; do
  if [ -f "$f" ]; then
    printf '  ✅ %-18s %s  %s\n' "$f" "$(stat -c '%s' "$f")" "字节  $(stat -c '%y' "$f" | cut -c1-19)"
  else
    printf '  ❌ %-18s 缺失\n' "$f"
  fi
done

echo
echo "[2] 代码里的版本号（本地值）"
VER=$(grep -m1 "^APP_VERSION" app.py 2>/dev/null | sed "s/.*= *['\"]//; s/['\"].*//")
echo "  app.py  APP_VERSION = ${VER:-未读到}"
if grep -q "resources/chunk" app.py 2>/dev/null; then
  echo "  ✅ 含分片上传接口 resources/chunk"
else
  echo "  ❌ 不含分片上传接口 → 这是旧版 app.py，必须换成最新版"
fi
if grep -q "def api_version" app.py 2>/dev/null; then
  echo "  ✅ 含版本自检接口 /api/version"
else
  echo "  ❌ 不含 /api/version → 旧版 app.py"
fi

echo
echo "[3] Python 依赖与虚拟环境"
command -v python3 >/dev/null && echo "  $(python3 -V 2>&1)"
for v in venv .venv; do
  [ -x "$v/bin/python" ] && echo "  发现虚拟环境：$v（$($v/bin/python -V 2>&1)）"
done
"$( [ -x venv/bin/python ] && echo venv/bin/python || echo python3 )" - <<'PY' 2>/dev/null || echo "  ⚠️ 依赖不完整，请在项目里执行：pip install -r requirements.txt"
import importlib.metadata as md
for m in ('Flask', 'PyMySQL', 'gunicorn'):
    try:
        print('  %-9s %s' % (m, md.version(m)))
    except Exception:
        print('  %-9s 未安装' % m)
        raise SystemExit(1)
PY

echo
echo "[4] 5000 端口被谁占用、跑的是哪个目录"
HIT=$(ss -lntp 2>/dev/null | grep -w ':5000')
if [ -z "$HIT" ]; then
  echo "  ⚠️ 5000 端口没有进程在监听 → Python 项目没启动（站点会 502；若站点还没配反代，POST 会被 Nginx 直接回 405）"
else
  echo "  $HIT"
  PID=$(echo "$HIT" | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2)
  if [ -n "$PID" ]; then
    echo "  进程 $PID 的工作目录：$(readlink -f /proc/$PID/cwd 2>/dev/null)"
    echo "  启动命令：$(tr '\0' ' ' < /proc/$PID/cmdline 2>/dev/null)"
    echo "  ↑ 工作目录必须等于上面第 1 行的目录，否则 405 / 旧代码就是这么来的"
  fi
fi

echo
echo "[5] 后端实际返回的版本（绕过 Nginx）"
OUT=$(curl -s -m 5 http://127.0.0.1:5000/api/version)
if echo "$OUT" | grep -q '"version"'; then
  echo "  $OUT"
  echo "$OUT" | grep -q "\"version\":\"${VER}\"" && echo "  ✅ 与本地代码版本一致" || echo "  ❌ 与本地代码版本不一致 → 传了代码没重启"
else
  echo "  ❌ 无有效返回（空 / 404 / 连接失败）：$OUT"
  echo "     → 说明 5000 上跑的不是本目录这份最新代码，或项目未启动"
fi

echo
echo "[6] 权限（www 用户需要能写 config.json 与 uploads/）"
OWNER=$(stat -c '%U:%G' . 2>/dev/null)
echo "  目录属主：$OWNER $([ "$OWNER" = "www:www" ] && echo '✅' || echo '⚠️ 建议 chown -R www:www .')"
[ -f config.json ] && echo "  config.json：$(stat -c '%U:%G %a' config.json)（应为 www:www 600）" || echo "  config.json：未生成（还没在 init.html 完成初始化）"
[ -d uploads ] && echo "  uploads/：$(stat -c '%U:%G %a' uploads)  文件数 $(ls -1 uploads 2>/dev/null | wc -l)" || echo "  uploads/：不存在（mkdir -p uploads && chown www:www uploads）"
[ -d uploads ] && echo "  未合并分片：$(ls -1d uploads/.chunks/* 2>/dev/null | wc -l) 个临时目录（正常应为 0）"

echo
echo "[7] Nginx 反代与大文件参数"
CONF=$(grep -rl "proxy_pass.*127.0.0.1:5000" /www/server/panel/vhost/nginx 2>/dev/null | head -3)
if [ -n "$CONF" ]; then
  echo "  ✅ 反代配置：$CONF"
else
  echo "  ❌ 没找到指向 127.0.0.1:5000 的反向代理"
  echo "     → 站点若还是「纯静态」，POST 到静态文件会被 Nginx 自己回 405，"
  echo "       这正是「上传报 405 / 非 JSON 响应」的另一半原因（跟文件大小无关）"
  echo "     → 站点设置 → 反向代理 → 添加：目标 http://127.0.0.1:5000，路径 /"
fi
nginx -T 2>/dev/null | grep -m3 -n "client_max_body_size" | sed 's/^/  /'
echo "  （分片上传只需 ≥ 8m，建议 10240m）"

echo
echo "=============================================="
echo " 判读：第 4 项工作目录 = 当前目录、且第 5 项版本一致 → 后端就是最新代码"
echo "      若第 5 项 404 / 无 version → 覆盖 app.py、db.py 后到宝塔点「重启」"
echo "=============================================="
