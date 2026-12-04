#!/data/data/com.termux/files/usr/bin/env python3
"""OpenCode Termux launcher & updater (native glibc loader, no proot)."""

import argparse
import base64
import hashlib
import json
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import re
from pathlib import Path

REPO = "anomalyco/opencode"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"

RTK_REPO = "rtk-ai/rtk"
RTK_API_LATEST = f"https://api.github.com/repos/{RTK_REPO}/releases/latest"

WORKSPACE = Path.home() / "oc-ws"
APP_DIR = Path.home() / ".local" / "share" / "opencode"
BIN_PATH = APP_DIR / "opencode"
VERSION_FILE = APP_DIR / "version.txt"
PASSWORD_FILE = APP_DIR / "server_password"

PREFIX = Path(os.environ.get("PREFIX", "/data/data/com.termux/files/usr"))
GLIBC_LIB = PREFIX / "glibc" / "lib"
GLIBC_RESOLV = PREFIX / "glibc" / "etc" / "resolv.conf"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4096

API_RELEASES = f"https://api.github.com/repos/{REPO}/releases"
V2_TAG_RE = re.compile(r"^v[2-9]\d*\.\d+\.\d+$")

# rtk 装在 $PREFIX/bin，插件只从 OpenCode 进程的 PATH 里找它
RTK_BIN = PREFIX / "bin" / "rtk"
RTK_TAG_RE = re.compile(r"^v?\d+\.\d+\.\d+$")
RTK_VERSION_RE = re.compile(r"(\d+\.\d+\.\d+)")

# rtk 的 OpenCode 集成文件（尊重 XDG_CONFIG_HOME）
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
RTK_CONFIG_DIR = XDG_CONFIG / "rtk"
RTK_CONFIG = RTK_CONFIG_DIR / "config.toml"
RTK_FILTERS = RTK_CONFIG_DIR / "filters.toml"
RTK_PLUGIN = XDG_CONFIG / "opencode" / "plugins" / "rtk.ts"

# rtk init 生成的默认 filters 模板（与 rtk 1.3.0 一致）
RTK_FILTERS_TEMPLATE = r"""# User-global RTK filters — apply to all your projects.
# Project-local .rtk/filters.toml takes precedence over these.
# Docs: https://github.com/rtk-ai/rtk#custom-filters
schema_version = 1

# Example: suppress noise from a tool you use everywhere
# [filters.my-global-tool]
# description = "Compact my-global-tool output"
# match_command = "^my-global-tool\\b"
# strip_ansi = true
# strip_lines_matching = ["^\\s*$"]
# max_lines = 40
"""



def arch_info() -> tuple[str, str]:
    machine = platform.machine().lower()
    if machine in ("aarch64", "arm64"):
        return "arm64", "ld-linux-aarch64.so.1"
    if machine in ("x86_64", "amd64"):
        return "x64", "ld-linux-x86-64.so.2"
    sys.exit(f"Unsupported architecture: {machine}")


def rtk_asset_name() -> str:
    machine = platform.machine().lower()
    if machine in ("aarch64", "arm64"):
        return "rtk-aarch64-unknown-linux-musl.tar.gz"
    if machine in ("x86_64", "amd64"):
        return "rtk-x86_64-unknown-linux-musl.tar.gz"
    sys.exit(f"Unsupported architecture: {machine}")


def ensure_glibc() -> Path:
    _, loader_name = arch_info()
    loader = GLIBC_LIB / loader_name
    if not loader.exists():
        sys.exit(
            f"Missing Termux glibc loader: {loader}\n"
            "Run: pkg install -y glibc-repo && pkg install -y glibc"
        )
    if not GLIBC_RESOLV.exists():
        try:
            GLIBC_RESOLV.parent.mkdir(parents=True, exist_ok=True)
            GLIBC_RESOLV.write_text("nameserver 1.1.1.1\nnameserver 8.8.8.8\n")
        except OSError:
            pass
    return loader


def get_or_create_password() -> str:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    if PASSWORD_FILE.exists():
        pwd = PASSWORD_FILE.read_text().strip()
        if pwd:
            return pwd
    pwd = secrets.token_urlsafe(18)
    PASSWORD_FILE.write_text(pwd + "\n")
    os.chmod(PASSWORD_FILE, 0o600)
    return pwd


def _github_request(url: str) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "oc-termux-launcher",
        },
    )


def _http_read(url: str, attempts: int = 4, timeout: int = 30) -> bytes:
    """GET with retries: 5xx / 连接错误重试，403/429（限流）也退避重试。"""
    last: object = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(_github_request(url), timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code not in (403, 429, 500, 502, 503, 504):
                raise
            wait = 5 * attempt if exc.code in (403, 429) else 2 * attempt
            print(f"GitHub API {exc.code} on {url} (attempt {attempt}/{attempts}); retrying in {wait}s...")
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            last = exc
            print(f"Request failed on {url} (attempt {attempt}/{attempts}): {exc}")
            wait = 2 * attempt
        if attempt < attempts:
            time.sleep(wait)
    sys.exit(f"GitHub request failed after {attempts} attempts: {url} ({last})")


def http_get_json(url: str) -> object:
    return json.loads(_http_read(url).decode("utf-8"))


def http_get_text(url: str) -> str:
    return _http_read(url).decode("utf-8", "replace")


def download_file(url: str, dest: Path) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "oc-termux-launcher"})
    hasher = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as f:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while chunk := resp.read(256 * 1024):
            f.write(chunk)
            hasher.update(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 / total
                print(
                    f"\rDownloading: {done / 1e6:.1f}/{total / 1e6:.1f} MB ({pct:.0f}%)",
                    end="",
                    flush=True,
                )
    print()
    return hasher.hexdigest()


def iter_releases(pages: int = 5, per_page: int = 100):
    """逐页翻 release 列表（每页最多 100），最多 pages 页。"""
    for page in range(1, pages + 1):
        url = f"{API_RELEASES}?per_page={per_page}&page={page}"
        releases = http_get_json(url)
        if not isinstance(releases, list) or not releases:
            return
        yield from releases
        if len(releases) < per_page:
            return


def find_latest_v2_release(asset_name: str) -> tuple[dict, dict]:
    for rel in iter_releases():
        if rel.get("draft"):
            continue
        if not V2_TAG_RE.match(rel.get("tag_name", "")):
            continue
        asset = next((a for a in rel.get("assets", []) if a["name"] == asset_name), None)
        if asset:
            return rel, asset

    # 兜底：分页没命中时，直接看 releases/latest
    try:
        rel = http_get_json(API_LATEST)
    except (SystemExit, urllib.error.HTTPError):
        rel = None
    if isinstance(rel, dict) and V2_TAG_RE.match(rel.get("tag_name", "")):
        asset = next((a for a in rel.get("assets", []) if a["name"] == asset_name), None)
        if asset:
            print(f"Falling back to latest release: {rel['tag_name']}")
            return rel, asset

    sys.exit(f"No v2+ release with {asset_name} found")


def update_opencode(force: bool = False) -> None:
    arch, _ = arch_info()
    asset_name = f"opencode-linux-{arch}.tar.gz"
    APP_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Checking latest v2 release of {REPO}...")
    release, asset = find_latest_v2_release(asset_name)
    latest_tag = release["tag_name"]
    current_tag = VERSION_FILE.read_text().strip() if VERSION_FILE.exists() else None

    if not force and current_tag == latest_tag and BIN_PATH.exists():
        print(f"Already up to date: {latest_tag}")
        return

    tar_path = APP_DIR / f"{asset_name}.tmp"
    tmp_bin = BIN_PATH.with_suffix(".tmp")

    try:
        print(f"Updating OpenCode: {current_tag or 'none'} -> {latest_tag}")
        sha256 = download_file(asset["browser_download_url"], tar_path)

        expected = (asset.get("digest") or "").removeprefix("sha256:")
        if expected and sha256 != expected:
            sys.exit(f"SHA256 mismatch: expected {expected}, got {sha256}")

        with tarfile.open(tar_path, "r:gz") as tf:
            member = next(
                (m for m in tf.getmembers() if m.isfile() and Path(m.name).name == "opencode"),
                None,
            )
            if not member:
                sys.exit("Could not find 'opencode' binary inside archive")
            src = tf.extractfile(member)
            assert src is not None
            with src, open(tmp_bin, "wb") as dst:
                shutil.copyfileobj(src, dst)

        os.chmod(tmp_bin, 0o755)
        os.replace(tmp_bin, BIN_PATH)
        VERSION_FILE.write_text(latest_tag + "\n")
        print(f"Installed OpenCode {latest_tag} -> {BIN_PATH}")
    finally:
        tar_path.unlink(missing_ok=True)
        tmp_bin.unlink(missing_ok=True)


def current_rtk_version() -> str | None:
    if not RTK_BIN.exists():
        return None
    try:
        out = subprocess.run(
            [str(RTK_BIN), "--version"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = RTK_VERSION_RE.search(out.stdout or "")
    return match.group(1) if match else None


def find_latest_rtk_release(asset_name: str) -> tuple[dict, dict]:
    rel = http_get_json(RTK_API_LATEST)
    if not isinstance(rel, dict) or not RTK_TAG_RE.match(rel.get("tag_name", "")):
        sys.exit(f"No usable rtk release found for {asset_name}")
    asset = next((a for a in rel.get("assets", []) if a["name"] == asset_name), None)
    if not asset:
        sys.exit(f"No rtk release with {asset_name}")
    return rel, asset


def rtk_checksum(release: dict, asset: dict, asset_name: str) -> str | None:
    digest = (asset.get("digest") or "").removeprefix("sha256:")
    if digest:
        return digest
    checksums = next(
        (a for a in release.get("assets", []) if a["name"] == "checksums.txt"), None
    )
    if not checksums:
        return None
    for line in http_get_text(checksums["browser_download_url"]).splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == asset_name:
            return parts[0]
    return None


def update_rtk(force: bool = False) -> None:
    asset_name = rtk_asset_name()
    print(f"Checking latest release of {RTK_REPO}...")
    release, asset = find_latest_rtk_release(asset_name)
    latest = release["tag_name"].lstrip("v")
    current = current_rtk_version()

    if not force and current == latest:
        print(f"rtk up to date: {current} ({RTK_BIN})")
        ensure_rtk_integration(latest)
        return

    dest_dir = RTK_BIN.parent
    if not dest_dir.exists():
        sys.exit(f"rtk install directory is missing: {dest_dir}")
    if not os.access(dest_dir, os.W_OK):
        sys.exit(f"rtk install directory is not writable: {dest_dir}")

    APP_DIR.mkdir(parents=True, exist_ok=True)
    tar_path = APP_DIR / f"{asset_name}.tmp"
    tmp_bin = dest_dir / f".rtk.tmp.{os.getpid()}"

    try:
        print(f"Updating rtk: {current or 'none'} -> {latest}")
        sha256 = download_file(asset["browser_download_url"], tar_path)
        expected = rtk_checksum(release, asset, asset_name)
        if expected and sha256 != expected:
            sys.exit(f"SHA256 mismatch: expected {expected}, got {sha256}")

        with tarfile.open(tar_path, "r:gz") as tf:
            member = next(
                (m for m in tf.getmembers() if m.isfile() and Path(m.name).name == "rtk"),
                None,
            )
            if not member:
                sys.exit("Could not find 'rtk' binary inside archive")
            src = tf.extractfile(member)
            assert src is not None
            with src, open(tmp_bin, "wb") as dst:
                shutil.copyfileobj(src, dst)

        os.chmod(tmp_bin, 0o755)
        os.replace(tmp_bin, RTK_BIN)
        print(f"Installed rtk {latest} -> {RTK_BIN}")
    finally:
        tar_path.unlink(missing_ok=True)
        tmp_bin.unlink(missing_ok=True)

    ensure_rtk_integration(latest)


def _download_rtk_plugin(version: str) -> str | None:
    """按 rtk 版本从仓库拉 hooks/opencode/rtk.ts；找不到就返回 None。"""
    for ref in (f"v{version}", version):
        url = f"https://raw.githubusercontent.com/{RTK_REPO}/{ref}/hooks/opencode/rtk.ts"
        try:
            text = http_get_text(url)
        except (urllib.error.HTTPError, SystemExit):
            continue
        if "export default" in text and "RtkOpenCodePlugin" in text:
            return text
    return None


def ensure_rtk_integration(version: str | None = None) -> None:
    """同步 rtk 的 OpenCode 插件和默认配置，不覆盖用户已有配置。"""
    if not RTK_BIN.exists():
        return
    version = version or current_rtk_version()
    if not version:
        print("rtk: 无法确定版本，跳过插件同步")
        return

    # 1. 插件：内容相同就不写；不调用 rtk init，避免它顺带改 ~/.claude
    text = _download_rtk_plugin(version)
    if text:
        old = RTK_PLUGIN.read_text(errors="replace") if RTK_PLUGIN.exists() else None
        if old == text:
            print(f"rtk plugin up to date: {RTK_PLUGIN}")
        else:
            RTK_PLUGIN.parent.mkdir(parents=True, exist_ok=True)
            tmp = RTK_PLUGIN.with_suffix(".tmp")
            tmp.write_text(text)
            os.chmod(tmp, 0o644)
            os.replace(tmp, RTK_PLUGIN)
            print(f"Installed rtk OpenCode plugin ({version}) -> {RTK_PLUGIN}")
    else:
        print(f"rtk plugin: 无法获取 {version} 的 hooks/opencode/rtk.ts，已跳过")

    # 2. config：只在缺失时创建（rtk config --create 会覆盖已有文件）
    if not RTK_CONFIG.exists():
        run = subprocess.run(
            [str(RTK_BIN), "config", "--create"], capture_output=True, text=True
        )
        if run.returncode != 0:
            print(f"rtk config: 创建失败：{(run.stderr or run.stdout).strip()}")
        else:
            print(f"Created rtk config: {RTK_CONFIG}")

    # 3. filters：只在缺失时写默认模板
    if not RTK_FILTERS.exists():
        RTK_FILTERS.parent.mkdir(parents=True, exist_ok=True)
        RTK_FILTERS.write_text(RTK_FILTERS_TEMPLATE)
        os.chmod(RTK_FILTERS, 0o600)
        print(f"Created rtk filters: {RTK_FILTERS}")


def port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


def server_url(port: int) -> str:
    return f"http://{DEFAULT_HOST}:{port}"


def server_ready(port: int, password: str) -> bool:
    """端口开着且密码能过，才算“我们的服务已经起来了”。"""
    if not port_open(DEFAULT_HOST, port):
        return False
    token = base64.b64encode(f"opencode:{password}".encode()).decode()
    req = urllib.request.Request(
        f"{server_url(port)}/api/info", headers={"Authorization": f"Basic {token}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, socket.timeout):
        return False


def run_cli(argv: list[str], port: int) -> None:
    """把 oc.py 不能自举的子命令（models/auth/session/...）转给已在跑的 serve。"""
    loader = ensure_glibc()
    if not BIN_PATH.exists():
        sys.exit("OpenCode is not installed yet; run: python3 oc.py")
    password = get_or_create_password()
    if not server_ready(port, password):
        sys.exit(
            f"OpenCode server is not running at {server_url(port)}.\n"
            f"Start it first: python3 oc.py --port {port}"
        )

    cmd = [str(loader), "--library-path", str(GLIBC_LIB), str(BIN_PATH)]
    if not any(a == "--server" or a.startswith("--server=") for a in argv):
        cmd += ["--server", server_url(port)]
    cmd += argv

    env = os.environ.copy()
    env.pop("LD_PRELOAD", None)
    env.pop("LD_LIBRARY_PATH", None)
    env["OPENCODE_PASSWORD"] = password
    env["OPENCODE_SERVER_PASSWORD"] = password

    try:
        os.execve(cmd[0], cmd, env)
    except OSError as exc:
        sys.exit(f"Failed to run opencode CLI: {exc}")


def run_server(port: int) -> None:
    loader = ensure_glibc()
    WORKSPACE.mkdir(parents=True, exist_ok=True)

    if not BIN_PATH.exists():
        update_opencode()

    if not RTK_BIN.exists():
        print("Hint: rtk is not installed; run `python3 oc.py rtk` to enable the rtk plugin.")
    elif not RTK_PLUGIN.exists():
        print("Hint: rtk OpenCode plugin is missing; run `python3 oc.py rtk` to install it.")

    url = f"http://{DEFAULT_HOST}:{port}"
    password = get_or_create_password()

    if port_open(DEFAULT_HOST, port):
        if server_ready(port, password):
            print(f"Server already listening at {url}")
            print(f"Username: opencode  |  Password: {password}")
            return
        sys.exit(
            f"Port {port} is already in use, but nothing answers there as our OpenCode server.\n"
            "Stop whatever is using it, or start with another --port."
        )

    env = os.environ.copy()
    # 必须清除 LD_PRELOAD（Termux 的 bionic libtermux-exec 会导致 glibc loader 报错）
    # 不设置全局 LD_LIBRARY_PATH，确保子进程 git/rg/bash 继续使用原生 bionic
    env.pop("LD_PRELOAD", None)
    env.pop("LD_LIBRARY_PATH", None)
    env["OPENCODE_PASSWORD"] = password
    env["OPENCODE_SERVER_PASSWORD"] = password

    cmd = [
        str(loader),
        "--library-path",
        str(GLIBC_LIB),
        str(BIN_PATH),
        "serve",
        "--hostname",
        DEFAULT_HOST,
        "--port",
        str(port),
    ]

    print(f"Workspace : {WORKSPACE}")
    print(f"URL       : {url}")
    print("Username  : opencode")
    print(f"Password  : {password}")
    print("Starting OpenCode server... (Ctrl+C to stop)")

    proc = subprocess.Popen(cmd, cwd=WORKSPACE, env=env)

    def handle_signal(signum, _frame):
        if proc.poll() is None:
            proc.terminate()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    deadline = time.monotonic() + 20.0
    started = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            sys.exit(proc.returncode)
        if port_open(DEFAULT_HOST, port):
            started = True
            break
        time.sleep(0.25)

    if not started:
        print(f"Server did not open port {port} within 20s; check output above.")

    try:
        sys.exit(proc.wait())
    except KeyboardInterrupt:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run or update OpenCode on Termux.",
        epilog=(
            "Examples:\n"
            "  python3 oc.py                 # start the server\n"
            "  python3 oc.py update          # update opencode + rtk\n"
            "  python3 oc.py rtk             # update rtk + sync the OpenCode plugin\n"
            "  python3 oc.py cli models      # run a CLI subcommand against the running server"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "command", nargs="?", choices=["update", "rtk", "cli"], help="Optional subcommand"
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Local port (default: 4096)")
    parser.add_argument("--force", action="store_true", help="Force re-download on update")
    args, extra = parser.parse_known_args()

    if args.command == "cli":
        run_cli(extra, args.port)
    elif extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    elif args.command == "update":
        update_opencode(force=args.force)
        update_rtk(force=args.force)
    elif args.command == "rtk":
        update_rtk(force=args.force)
    else:
        run_server(args.port)


if __name__ == "__main__":
    main()
