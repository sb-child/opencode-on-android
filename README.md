# OpenCode on Android

本教程可以教你怎么在你的安卓设备上运行完整的 OpenCode。

## 准备材料

- 在 [这里](https://github.com/termux/termux-app/releases) 下载的最新版 Termux。**Google Play 版不行**。
- 在 [这里](https://github.com/anomalyco/opencode-android/releases/tag/dev-latest) 下载的最新版 OpenCode for Android。**Google Play 版更新很慢**。
- 在 [这里](https://github.com/RikkaApps/Shizuku/releases) 下载的最新版 Shizuku。
- LocalSend，可选，见 [个性化](./customize.md) 的末尾。

## 初始化环境

**Shizuku**:

- 打开 Shizuku 并选择合适方式启动。
- 点击 **在终端应用中使用 Shizuku**，点击 **导出文件**，选择 `你的设备/Documents`，点击**使用此文件夹**。

**Termux**:

- 打开 Termux。确保你能上网。
- 第一次使用需要授予存储权限：执行 `termux-setup-storage`，在安卓弹窗里点允许。没有它，下面几步读不到 `Documents` / `Download`，会报“找不到文件”。
- 复制以下命令到终端执行:

```sh
set -e
termux-setup-storage || true
pkg update -y
pkg install -y glibc-repo
pkg install -y glibc
pkg install -y python git ripgrep
pkg install -y vim
pkg upgrade -y
pkg install -y libpixman
pkg install -y openssl-tool
SRC="$HOME/storage/documents"
[ -d "$SRC" ] || SRC="/storage/emulated/0/Documents"
DEST="$HOME/.local/share/rish"
ls -l "$SRC/rish" "$SRC/rish_shizuku.dex"
mkdir -p "$DEST" "$PREFIX/bin"
cp -f "$SRC/rish" "$SRC/rish_shizuku.dex" "$DEST/"
chmod 700 "$DEST/rish"
chmod 400 "$DEST/rish_shizuku.dex"
cat > "$PREFIX/bin/rish" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
export RISH_APPLICATION_ID=com.termux
exec "$HOME/.local/share/rish/rish" "$@"
EOF
chmod 755 "$PREFIX/bin/rish"
hash -r 2>/dev/null || true
rish -c 'id'
```

**OpenCode**:

- 下载 `oc.py` 到 `你的设备/Download`。
- 复制以下命令到 **Termux** 终端执行:

```sh
set -e
SRC="$HOME/storage/downloads/oc.py"
[ -f "$SRC" ] || SRC=$(ls -t "$HOME"/storage/downloads/oc*.py 2>/dev/null | head -1)
[ -f "$SRC" ] || SRC="/storage/emulated/0/Download/oc.py"
[ -f "$SRC" ] || { echo "没找到 oc.py，请确认已保存到 Download"; exit 1; }
echo "使用：$SRC"
if [ -f "$HOME/oc.py" ]; then
  cp -f "$HOME/oc.py" "$HOME/oc.py.bak-$(date +%Y%m%d-%H%M%S)"
fi
cp -f "$SRC" "$HOME/oc.py"
chmod +x "$HOME/oc.py"
case "$(uname -m)" in
  aarch64|arm64) LOADER="$PREFIX/glibc/lib/ld-linux-aarch64.so.1" ;;
  x86_64|amd64)  LOADER="$PREFIX/glibc/lib/ld-linux-x86-64.so.2" ;;
  *) echo "不支持的架构：$(uname -m)"; exit 1 ;;
esac
[ -x "$LOADER" ] || { echo "缺少 glibc loader，先执行：pkg install -y glibc-repo && pkg install -y glibc"; exit 1; }
cd "$HOME"
python3 oc.py update
echo "版本:"
cat "$HOME/.local/share/opencode/version.txt"
rtk --version
ls -l "$HOME/.config/opencode/plugins/rtk.ts"
```

- 在家目录执行 `./oc.py` 启动 **OpenCode** 服务端（`python3 oc.py` 等价）。终端上会显示登录密码等信息，你可以长按复制。
- 打开 **OpenCode** 安卓 App，选择 **输入地址**，填入上面显示的信息，然后点击连接。
- 如果你想关闭 **OpenCode** 服务端，只需单击 Ctrl 按钮然后单击键盘的 C 键。
- 如果你不希望 **OpenCode** 服务端随设备休眠，你可以下滑屏幕打开通知，找到 **Termux**，点击通知，点击 **Acquire wakelock**。

## 如何使用

打开 **Termux** 终端:

- 启动: 在家目录执行 `./oc.py`。
- 停止: Ctrl + C。
- 后台保活: 通知点击 **Acquire wakelock**。

打开 **OpenCode** 安卓 App:

如果你用过 OpenCode，你可以自己完成这部分设置。或者看 [个性化](./customize.md)。

## 许可证

MIT
