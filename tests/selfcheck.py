#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lx2-resource-platform 静态自检：六场景，无需 MySQL 运行时。

用法：
  python tests/selfcheck.py                  运行六场景静态自检
  python tests/selfcheck.py --archive X.Y.Z  幂等归档当前版本（已存在快照则拒绝）

退出码：0 = 全部通过；1 = 存在失败。
"""
import hashlib
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
DOCS = os.path.join(ROOT, "docs")
RELEASE = os.path.join(ROOT, "releases", "v1.3.0")
ZIP = os.path.join(RELEASE, "lx2res_部署包_1.3.0.zip")
VERSION = "1.3.0"

results = []


def report(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""))


def rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


def scenario1():
    """场景1：Python 与入口文件完整性。"""
    py_files = []
    for dp, dn, fn in os.walk(SRC):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            if f.endswith(".py"):
                py_files.append(os.path.join(dp, f))
    bad = []
    for p in py_files:
        if os.path.basename(p) == "__init__.py":
            continue
        if not open(p, encoding="utf-8", errors="ignore").read().strip():
            bad.append(rel(p) + ": empty")
    for entry in ["app.py", "db.py", "wsgi.py", "index.html", "admin.html", "init.html"]:
        if not os.path.exists(os.path.join(SRC, entry)):
            bad.append("missing entry: " + entry)
    report("S1 Python与入口完整性", not bad,
           "py_files=%d, issues=%d%s" % (len(py_files), len(bad), (" | " + "; ".join(bad[:5])) if bad else ""))


def scenario2():
    """场景2：路径无前导斜杠、无硬编码磁盘路径。"""
    issues = []
    checked = 0
    for dp, dn, fn in os.walk(SRC):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            if not f.endswith((".py", ".html")):
                continue
            p = os.path.join(dp, f)
            s = open(p, encoding="utf-8", errors="ignore").read()
            # 硬编码本机路径
            if re.search(r"[A-Za-z]:\\\\?Work[Bb]uddy|/workspace/", s):
                issues.append("hardcoded path: " + rel(p))
            # api 路由前导斜杠（Flask 路由 @app.route('/api/...') 是服务端路由，允许；
            # 只检查 fetch/url 中的前导斜杠）
            for m in re.findall(r"fetch\(\s*['\"]([^'\"]+)['\"]", s):
                checked += 1
                if m.startswith("/api/") or m.startswith("/"):
                    issues.append("absolute fetch path: " + rel(p) + ": " + m)
    report("S2 路径引用规范", not issues,
           "fetch_checked=%d, issues=%d%s" % (checked, len(issues), (" | " + "; ".join(issues[:5])) if issues else ""))


def scenario3():
    """场景3：部署包完整性与源码一致性。"""
    if not os.path.exists(ZIP):
        report("S3 部署包与源码一致性", False, "zip missing")
        return
    try:
        with zipfile.ZipFile(ZIP) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            disk = {}
            for f in os.listdir(SRC):
                p = os.path.join(SRC, f)
                if os.path.isfile(p):
                    disk[f] = p
            bad = []
            # 部署包专有文件（需求/部署文档/依赖清单/自检脚本），与 Web 源码目录不同属合理差异
            deploy_only = {"requirements.txt", "部署自检.sh", "部署操作手册_一次成功版.md", "宝塔面板部署文档.md"}
            for n in names:
                nk = n.replace("\\", "/")
                if nk not in disk:
                    if nk not in deploy_only:
                        bad.append("zip-only: " + n)
                elif hashlib.sha256(z.read(n)).hexdigest() != hashlib.sha256(open(disk[nk], "rb").read()).hexdigest():
                    bad.append("diff: " + n)
            for n in disk:
                if n not in names:
                    bad.append("disk-only: " + n)
            report("S3 部署包与源码一致性", not bad,
                   "entries=%d, src=%d, issues=%d%s" % (len(names), len(disk), len(bad), (" | " + "; ".join(bad[:5])) if bad else ""))
    except zipfile.BadZipFile as e:
        report("S3 部署包与源码一致性", False, "bad zip: " + str(e))


def scenario4():
    """场景4：敏感文件排除。"""
    issues = []
    for p in [os.path.join(SRC, "config.json"), os.path.join(ROOT, "config.json")]:
        if os.path.exists(p):
            issues.append("config.json present: " + rel(p))
    gi = os.path.join(ROOT, ".gitignore")
    if not os.path.exists(gi):
        issues.append(".gitignore missing")
    else:
        g = open(gi, encoding="utf-8").read()
        for token in ["config.json", "*.db", "data/", "*.zip"]:
            if token not in g:
                issues.append("gitignore missing: " + token)
    report("S4 敏感文件排除", not issues,
           "issues=%d%s" % (len(issues), (" | " + "; ".join(issues[:5])) if issues else ""))


def scenario5():
    """场景5：版本号四处一致（APP_VERSION / CLIENT_VERSION / 文档 / 部署包名）。"""
    issues = []
    app = os.path.join(SRC, "app.py")
    if not os.path.exists(app) or ("APP_VERSION" not in open(app, encoding="utf-8").read()
                                   or ("'" + VERSION + "'") not in open(app, encoding="utf-8").read()):
        issues.append("APP_VERSION != " + VERSION)
    admin = os.path.join(SRC, "admin.html")
    if not os.path.exists(admin) or ("CLIENT_VERSION" not in open(admin, encoding="utf-8").read()
                                     or VERSION not in open(admin, encoding="utf-8").read()):
        issues.append("CLIENT_VERSION != " + VERSION)
    for t in ["docs/系统功能与需求说明.md", "docs/AI_HANDOFF.md", "docs/版本总览.md", "CHANGELOG.md", "README.md"]:
        p = os.path.join(ROOT, t)
        if not os.path.exists(p):
            issues.append("missing: " + t)
        elif VERSION not in open(p, encoding="utf-8", errors="ignore").read():
            issues.append("version mismatch: " + t)
    if VERSION not in os.path.basename(ZIP):
        issues.append("zip name version mismatch")
    if os.path.basename(RELEASE) != "v" + VERSION:
        issues.append("release dir mismatch")
    report("S5 版本号一致性", not issues,
           "version=%s, issues=%d%s" % (VERSION, len(issues), (" | " + "; ".join(issues[:5])) if issues else ""))


def scenario6():
    """场景6：文档与归档完整性 + 过时文档标注。"""
    required = ["README.md", "CHANGELOG.md", "requirements.txt", "tools/部署自检.sh",
                "docs/系统功能与需求说明.md", "docs/宝塔面板部署文档.md", "docs/部署操作手册_一次成功版.md",
                "docs/需求记录.md", "docs/对话交接文档.md", "docs/开发文档.md", "docs/AI_HANDOFF.md", "docs/版本总览.md"]
    issues = []
    for t in required:
        if not os.path.exists(os.path.join(ROOT, t)):
            issues.append("missing: " + t)
    h = os.path.join(DOCS, "AI_HANDOFF.md")
    if os.path.exists(h):
        s = open(h, encoding="utf-8", errors="ignore").read()
        for section in ["30 秒速览", "业务硬约束", "代码地图", "完整规则", "决策记录",
                        "已知坑", "常见任务 Recipe", "验收清单", "交接清单"]:
            if section not in s:
                issues.append("AI_HANDOFF missing section: " + section)
        if "严重过时" not in s and "已过时" not in s:
            issues.append("AI_HANDOFF does not flag outdated handoff doc")
    for f in ["SHA256SUMS.txt", "功能说明.md", "CHANGELOG.md"]:
        if not os.path.exists(os.path.join(RELEASE, f)):
            issues.append("release missing: " + f)
    report("S6 文档与归档完整性", not issues,
           "issues=%d%s" % (len(issues), (" | " + "; ".join(issues[:6])) if issues else ""))


def scenario_archive(version):
    """幂等归档：同版本快照已存在则拒绝覆盖。"""
    vdir = "v" + version
    target = os.path.join(ROOT, "releases", vdir)
    if os.path.exists(os.path.join(target, "source")) and os.listdir(os.path.join(target, "source")):
        report("S7 归档幂等性", False, "snapshot already exists: " + vdir + " (refuse overwrite)")
        return
    os.makedirs(os.path.join(target, "source"), exist_ok=True)
    os.makedirs(os.path.join(target, "docs"), exist_ok=True)
    for f in os.listdir(SRC):
        p = os.path.join(SRC, f)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(target, "source", f))
    for f in ["系统功能与需求说明.md", "宝塔面板部署文档.md", "部署操作手册_一次成功版.md",
              "需求记录.md", "对话交接文档.md", "开发文档.md", "AI_HANDOFF.md", "版本总览.md"]:
        s = os.path.join(DOCS, f)
        if os.path.exists(s):
            shutil.copy2(s, os.path.join(target, "docs", f))
    shutil.copy2(os.path.join(ROOT, "CHANGELOG.md"), os.path.join(target, "CHANGELOG.md"))
    lines = []
    for dp, dn, fn in os.walk(target):
        dn.sort(); fn.sort()
        for f in fn:
            if f == "SHA256SUMS.txt":
                continue
            p = os.path.join(dp, f)
            lines.append("%s  %s" % (hashlib.sha256(open(p, "rb").read()).hexdigest(),
                                     os.path.relpath(p, target).replace("\\", "/")))
    with open(os.path.join(target, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    report("S7 归档幂等性", True, "created %s, checksums=%d" % (vdir, len(lines)))


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--archive":
        scenario_archive(sys.argv[2])
        return 0 if results and results[-1][1] else 1
    print("lx2-resource-platform selfcheck v%s" % VERSION)
    print("ROOT=%s" % ROOT)
    for fn in (scenario1, scenario2, scenario3, scenario4, scenario5, scenario6):
        try:
            fn()
        except Exception as e:
            report(fn.__name__, False, "exception: %r" % e)
    passed = sum(1 for _, ok, _ in results if ok)
    print("\nRESULT: %d/%d PASS" % (passed, len(results)))
    print("NOTE: MySQL 运行时初始化与接口自检待确认（本机无 MySQL）")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
