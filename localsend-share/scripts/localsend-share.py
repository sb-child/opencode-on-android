#!/data/data/com.termux/files/usr/bin/env python3
"""localsend-share.py

把 Termux 里的文件 / 目录 / 文本交给本机 LocalSend 分享。

依赖：python3（标准库）、rish（root shell，必需）。
文件会先落到 LocalSend 自己的 cache 目录（它能读），再用 ACTION_SEND intent 拉起 LocalSend。

注意：不要用 --stage storage。LocalSend 没有存储访问权限，读 /storage 下别的 App
写的文件会 "Permission denied (os error 13)"，传输必然失败。

用法示例：
    localsend-share.py ~/notes.md
    localsend-share.py ~/project                 # 目录会自动打包（默认 zip）
    localsend-share.py ~/project --format tar.gz
    localsend-share.py --text "hello 中文"
    localsend-share.py a.txt b.md c/
    localsend-share.py --clean --days 3          # 清理旧的 staging 文件
"""

import argparse
import fnmatch
import mimetypes
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import zipfile
from datetime import datetime

APP_ID = "org.localsend.localsend_app"
COMPONENT = f"{APP_ID}/.MainActivity"
ACTION = "android.intent.action.SEND"
EXTRA_STREAM = "android.intent.extra.STREAM"
EXTRA_TEXT = "android.intent.extra.TEXT"

STORAGE_STAGE = "/storage/emulated/0/Download/LocalSendShare"
APP_STAGE = f"/data/data/{APP_ID}/cache/share"

TEXT_LIMIT = 64 * 1024
DEFAULT_EXCLUDES = [
    ".git", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    ".mypy_cache", ".pytest_cache", ".dart_tool", ".gradle", "build",
    ".DS_Store", "*.pyc", "*.class", "*.o", "*.so",
]

MIME_OVERRIDES = {
    ".md": "text/plain", ".markdown": "text/plain", ".txt": "text/plain",
    ".log": "text/plain", ".conf": "text/plain", ".ini": "text/plain",
    ".py": "text/plain", ".sh": "text/plain", ".yml": "text/plain",
    ".yaml": "text/plain", ".toml": "text/plain", ".json": "application/json",
    ".diff": "text/plain", ".patch": "text/plain",
    ".apk": "application/vnd.android.package-archive",
    ".zip": "application/zip", ".tar": "application/x-tar",
    ".gz": "application/gzip", ".tgz": "application/gzip",
    ".7z": "application/x-7z-compressed",
}

VERBOSE = False


def log(*a):
    print(*a, flush=True)


def debug(*a):
    if VERBOSE:
        print(*a, flush=True)


# ---------------------------------------------------------------- rish 封装

def find_rish():
    exe = shutil.which("rish")
    if exe:
        return exe
    cand = os.path.expanduser("~/.local/share/rish/rish")
    if os.path.exists(cand):
        return cand
    return None


def run_rish(cmd, check=True):
    exe = find_rish()
    if not exe:
        sys.exit("找不到 rish。请确认已安装（~/bin/rish 或 $PREFIX/bin/rish）。")
    env = os.environ.copy()
    # 直接用 ~/.local/share/rish/rish 时需要显式指定宿主 app id
    env.setdefault("RISH_APPLICATION_ID", "com.termux")
    debug(f"[rish] {cmd.splitlines()[0]}")
    p = subprocess.run([exe, "-c", cmd], capture_output=True, text=True, env=env)
    if check and p.returncode != 0:
        sys.exit(f"rish 执行失败（{p.returncode}）：{cmd}\n{p.stderr or p.stdout}")
    return p


# ---------------------------------------------------------------- 准备工作

def mime_for(path):
    ext = os.path.splitext(path)[1].lower()
    return MIME_OVERRIDES.get(ext) or mimetypes.guess_type(path)[0] or "*/*"


def is_excluded(rel_path, patterns):
    parts = rel_path.split(os.sep)
    for pat in patterns:
        if any(fnmatch.fnmatch(p, pat) for p in parts):
            return True
    return False


def walk_tree(root, patterns):
    """产出 (绝对路径, 相对 root 的路径)，跳过被排除的项。"""
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        dirnames[:] = [
            d for d in dirnames
            if not is_excluded(d if rel_dir == "." else os.path.join(rel_dir, d), patterns)
        ]
        for f in filenames:
            rel = f if rel_dir == "." else os.path.join(rel_dir, f)
            if is_excluded(rel, patterns):
                continue
            yield os.path.join(dirpath, f), rel


def make_archive(src, fmt, patterns):
    """把目录打包，返回临时文件路径。"""
    base = os.path.basename(src.rstrip("/")) or "archive"
    tmpdir = tempfile.mkdtemp(prefix="localsend-share-")
    out = os.path.join(tmpdir, f"{base}.{fmt}")

    if fmt == "zip":
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for full, rel in walk_tree(src, patterns):
                z.write(full, os.path.join(base, rel))
    else:
        mode = "w:gz" if fmt == "tar.gz" else "w"
        with tarfile.open(out, mode) as t:
            seen_dirs = set()
            for full, rel in walk_tree(src, patterns):
                arc = os.path.join(base, rel)
                d = os.path.dirname(arc)
                while d and d not in seen_dirs:
                    seen_dirs.add(d)
                    info = tarfile.TarInfo(d + "/")
                    info.mode = 0o755
                    info.uid = info.gid = 0
                    info.uname = info.gname = "root"
                    info.mtime = int(time.time())
                    t.addfile(info)
                    d = os.path.dirname(d)
                info = t.gettarinfo(full, arcname=arc)
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                info.mode = 0o755 if info.isdir() else 0o644
                with open(full, "rb") as fh:
                    t.addfile(info, fh)
    debug(f"打包完成：{out} ({os.path.getsize(out)} B)")
    return out


def _rish_out(p):
    """合并 rish 的 stdout/stderr：它偶尔会把命令输出写到 stderr。"""
    return f"{p.stdout or ''}\n{p.stderr or ''}"


_APP_UID: str | None = None


def app_uid():
    """返回 LocalSend 的 uid。

    先用 `stat -c %u`，失败再退回 `ls -nd`。两者都拿不到就中止，绝不
    静默回退成 1000：那会让暂存文件变成 system 所有、App 读不了。
    结果缓存，避免每个文件都多一次 rish 往返。
    """
    global _APP_UID
    if _APP_UID:
        return _APP_UID

    p = run_rish(f"stat -c %u /data/data/{APP_ID}", check=False)
    text = _rish_out(p).strip()
    first = text.splitlines()[0].strip() if text else ""
    if first.isdigit():
        _APP_UID = first
        return first

    p = run_rish(f"ls -nd /data/data/{APP_ID}", check=False)
    fields = _rish_out(p).split()
    if len(fields) >= 3 and fields[2].isdigit():
        _APP_UID = fields[2]
        return fields[2]

    sys.exit(f"无法确定 {APP_ID} 的 uid，已中止（避免暂存出 LocalSend 读不了的文件）")


def stage(local_path, stage_mode):
    """把文件放到 LocalSend 能读到的位置，返回新的绝对路径。"""
    name = os.path.basename(local_path)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if stage_mode == "app":
        dst_dir = f"{APP_STAGE}/{stamp}"
        dst = f"{dst_dir}/{name}"
        uid = app_uid()
        # 一次 rish 里完成拷贝、改属主、改权限和校验，避免每文件 3 次往返
        p = run_rish(
            f"mkdir -p {shlex.quote(dst_dir)} && "
            f"cp -f {shlex.quote(local_path)} {shlex.quote(dst)} && "
            f"chown {uid}:{uid} {shlex.quote(dst)} && "
            f"chmod 600 {shlex.quote(dst)} && "
            f"stat -c %u {shlex.quote(dst)}",
            check=False,
        )
        if p.returncode != 0:
            sys.exit(f"暂存文件失败（rish 返回码 {p.returncode}）：\n{_rish_out(p).strip()}")
        text = (p.stdout or "").strip() or _rish_out(p).strip()
        actual = text.splitlines()[-1].strip() if text else ""
        if actual != uid:
            sys.exit(f"暂存文件所有者校验失败（期望 {uid}，实际 {actual or '未知'}）：{dst}")
    else:
        dst = f"{STORAGE_STAGE}/{stamp}-{name}"
        os.makedirs(STORAGE_STAGE, exist_ok=True)
        shutil.copy2(local_path, dst)
        log("警告：--stage storage 下 LocalSend 无权限读取，传输会失败（仅当你确认对端是"
            "不支持 SAF 的特殊环境时再用）")
    log(f"已暂存：{dst}")
    return dst


# ---------------------------------------------------------------- 分享动作

def share_files(staged_paths, fresh=False, delay=0.1):
    """把整批 intent 放进同一次 rish 调用里发完。

    这样 LocalSend 只在最后才被拉起，文件已经全部到位，不会出现
    “App 打开了、文件还在一个个拷”的空窗；也省掉每个文件的 rish 往返。
    fresh=True 时第一条 intent 带 CLEAR_TASK|NEW_TASK，直接重置旧队列。
    """
    if not staged_paths:
        return
    parts = []
    if fresh:
        parts.append(f"am force-stop {APP_ID}")
    for i, path in enumerate(staged_paths):
        uri = "file://" + urllib.parse.quote(path, safe="/")
        flags = " -f 0x10008000" if (fresh and i == 0) else ""
        parts.append(
            f"am start -a {ACTION} -t {shlex.quote(mime_for(path))} "
            f"--eu {EXTRA_STREAM} {shlex.quote(uri)} -n {COMPONENT}{flags}"
        )
        if i < len(staged_paths) - 1:
            parts.append(f"sleep {delay}")
    p = run_rish(" ; ".join(parts), check=False)
    out = _rish_out(p)
    if "Error" in out:
        sys.exit(f"拉起 LocalSend 失败：{out.strip()}")


def share_text(text, fresh=False):
    if len(text.encode("utf-8")) > TEXT_LIMIT:
        tmp = tempfile.mkdtemp(prefix="localsend-share-")
        path = os.path.join(tmp, f"message-{datetime.now():%H%M%S}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        log(f"文本超过 {TEXT_LIMIT // 1024} KB，已转成文件")
        return path
    parts = []
    if fresh:
        parts.append(f"am force-stop {APP_ID}")
    # 文本可能含换行/引号/中文，必须用 shlex.quote 交给 rish 的 sh 解析；
    # 不能直接调 am，普通 Termux 从后台拉 Activity 会被 BAL 静默吞掉。
    flags = " -f 0x10008000" if fresh else ""
    parts.append(
        f"am start -a {ACTION} -t text/plain --es {EXTRA_TEXT} "
        f"{shlex.quote(text)}{flags} -n {COMPONENT}"
    )
    p = run_rish(" ; ".join(parts), check=False)
    out = _rish_out(p)
    if p.returncode != 0 or "Error" in out:
        sys.exit(f"拉起 LocalSend 失败：{out.strip()}")
    log("已把文本交给 LocalSend（它会当成一个 txt 条目），选设备发送即可。")
    return None


def clean_stage(days, dry_run):
    removed = 0
    def sweep(root, via_rish):
        nonlocal removed
        if via_rish:
            p = run_rish(f"find {shlex.quote(root)} -mindepth 1 -maxdepth 1 -mtime +{days} -print 2>/dev/null", check=False)
            entries = [x for x in p.stdout.splitlines() if x.strip()]
            for e in entries:
                log(("会删除" if dry_run else "删除") + f"：{e}")
                if not dry_run:
                    run_rish(f"rm -rf {shlex.quote(e)}", check=False)
                removed += 1
        else:
            if not os.path.isdir(root):
                return
            cutoff = time.time() - days * 86400
            for e in os.listdir(root):
                full = os.path.join(root, e)
                try:
                    if os.path.getmtime(full) > cutoff:
                        continue
                except OSError:
                    continue
                log(("会删除" if dry_run else "删除") + f"：{full}")
                if not dry_run:
                    shutil.rmtree(full) if os.path.isdir(full) else os.remove(full)
                removed += 1

    sweep(STORAGE_STAGE, via_rish=False)
    sweep(APP_STAGE, via_rish=True)
    log(f"共 {removed} 项" + ("（dry-run，未改动）" if dry_run else ""))


# ---------------------------------------------------------------- main

def main():
    global VERBOSE
    ap = argparse.ArgumentParser(
        description="把 Termux 里的文件/目录/文本分享给本机 LocalSend",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("用法示例：")[1] if "用法示例：" in __doc__ else None,
    )
    ap.add_argument("paths", nargs="*", help="要分享的文件或目录")
    ap.add_argument("-t", "--text", help="直接分享一段文本")
    ap.add_argument("--format", choices=["zip", "tar", "tar.gz"], default="zip",
                    help="目录打包格式（默认 zip）")
    ap.add_argument("--stage", choices=["app", "storage"], default="app",
                    help="暂存位置：app=LocalSend 的 cache（默认，唯一可靠）；"
                         "storage=/Download/LocalSendShare（LocalSend 无权限读，会失败）")
    ap.add_argument("--exclude", action="append", default=[],
                    help="打包时额外排除的 name/glob，可重复")
    ap.add_argument("--no-default-excludes", action="store_true",
                    help="不排除 .git/node_modules 等默认项")
    ap.add_argument("--delay", type=float, default=0.1,
                    help="多个 intent 之间的间隔秒数（默认 0.1；实测 0 也能追加）")
    ap.add_argument("--no-open", action="store_true", help="只暂存，不拉起 LocalSend")
    ap.add_argument("--fresh", action="store_true",
                    help="先重置 LocalSend 会话（CLEAR_TASK），清掉上次残留的待发队列")
    ap.add_argument("--clean", action="store_true", help="清理 staging 里的旧文件")
    ap.add_argument("--days", type=int, default=7, help="--clean 的保留天数（默认 7）")
    ap.add_argument("--dry-run", action="store_true", help="配合 --clean 只打印")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    VERBOSE = args.verbose

    if args.clean:
        clean_stage(args.days, args.dry_run)
        return

    if not args.paths and not args.text:
        ap.error("至少给一个路径，或用 --text")

    if args.text is not None and args.paths:
        ap.error("--text 不能和文件路径同时使用")

    if args.stage == "app" and not find_rish():
        sys.exit("--stage app 需要 rish")

    patterns = [] if args.no_default_excludes else list(DEFAULT_EXCLUDES)
    patterns += args.exclude

    # 文本优先（避免同时带文件时被 LocalSend 忽略）
    if args.text is not None:
        produced = share_text(args.text, fresh=args.fresh)
        if produced:
            staged = stage(produced, args.stage)
            if not args.no_open:
                share_files([staged], fresh=args.fresh, delay=args.delay)
                log("已在 LocalSend 中打开，选设备发送即可。")
        return

    jobs = []
    for raw in args.paths:
        path = os.path.abspath(os.path.expanduser(raw))
        if not os.path.exists(path):
            sys.exit(f"路径不存在：{path}")
        if os.path.isdir(path):
            log(f"打包目录：{path} -> .{args.format}")
            jobs.append(("archive", make_archive(path, args.format, patterns)))
        else:
            jobs.append(("file", path))

    # 先把所有文件都暂存好，再连续发 intent。
    # 否则第一个文件已经在 LocalSend 里等你点发送，第二个才姗姗来迟，
    # 很容易被拆成两个批次（看起来只剩一个文件）。
    staged_jobs = []
    for i, (kind, local) in enumerate(jobs, 1):
        if len(jobs) > 1:
            log(f"[{i}/{len(jobs)}] {os.path.basename(local)}")
        staged_jobs.append(stage(local, args.stage))

    if args.no_open:
        log("未拉起 LocalSend（--no-open）。")
        return

    share_files(staged_jobs, fresh=args.fresh, delay=args.delay)
    if len(staged_jobs) > 1:
        log(f"已在 LocalSend 中加入 {len(staged_jobs)} 个文件，选设备发送即可。")
    else:
        log("已在 LocalSend 中打开，选设备发送即可。")


if __name__ == "__main__":
    main()
