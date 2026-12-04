---
name: LocalSend Share
description: 在 Termux 里把文件、目录或文本分享给本机 LocalSend 发送到其他设备（依赖 rish/root，走 Android ACTION_SEND intent）
---

# LocalSend Share

把 Termux 里的东西交给本机 `org.localsend.localsend_app` 分享出去。核心脚本是
`scripts/localsend-share.py`（家目录通常也有一份 `~/localsend-share.py`，两者等价）。

## 前置条件

- Android 端已安装 LocalSend，且两台设备在同一局域网
- `rish` 可用（Shizuku / KernelSU），`rish -c 'id'` 应返回 `uid=0`
- 需要访问 `/sdcard` 时先执行过 `termux-setup-storage`

## 什么时候用

- 用户想“把 Termux 里的文件/目录/一段文字发到另一台设备”
- 用户提到 LocalSend 分享、跨设备传文件

## 用法

```bash
# 单文件
python3 scripts/localsend-share.py ~/notes.md

# 目录会自动打包
python3 scripts/localsend-share.py ~/project
python3 scripts/localsend-share.py ~/project --format tar.gz

# 一段文本
python3 scripts/localsend-share.py --text "hello 中文"

# 多个文件：先全部暂存，再作为一批塞进 LocalSend
python3 scripts/localsend-share.py a.txt b.md --fresh

# 想更快可以调小 intent 间隔（默认 0.1 秒；实测 0 也能追加）
python3 scripts/localsend-share.py a.txt b.md c.txt --delay 0

# 清理 staging
python3 scripts/localsend-share.py --clean --days 3
```

执行后 LocalSend 会打开并挂上文件，**仍需要在界面上点一下目标设备**；接收端还要点“接受”
（除非它开了 Quick Save）。这两步无法从脚本侧绕过。

## 必须知道的约束（都是实测踩出来的）

1. **LocalSend 没有存储访问权限**
   用 `file://` 指向 `/storage/emulated/0/...` 下的文件会失败，错误是
   `Failed to open ...: Permission denied (os error 13)`。
   所以脚本必须把文件放进 LocalSend 自己的
   `/data/data/org.localsend.localsend_app/cache/share/<时间戳>/`，
   并 `chown` 成该 App 的 uid。`--stage storage` 保留但基本不可用。
   对 `/storage` 里的文件 `chown` 也没用——FUSE 会静默忽略。

2. **share intent 是追加，不是替换**
   连续发 intent 会往同一个待发队列里堆条目，失败过的条目会残留。
   要干净的一批就用 `--fresh`：脚本会 `am force-stop`，再让第一条分享
   intent 带 `CLEAR_TASK|NEW_TASK`。只 force-stop 不够——实测 LocalSend
   会从任务保存状态里恢复上次的待发队列，旧条目会一起冒出来。
   多文件必须**先全部暂存，再把整批 intent 放进一次 rish 调用里发完**：
   边暂存边发会在 intent 之间留下空窗，用户或系统一旦把前一批发走，
   后面的文件就会单独成批；分开发也会让 App 提前打开、干等好几秒。

3. **目录必须自己打包**
   LocalSend 协议里没有文件夹概念；用 SAF“文件夹”磁贴选目录会被摊平成文件列表。
   脚本默认打 zip（接收端通用）。tar/tar.gz 只在目标明确是 unix 机器时用，
   并且要规范化 uid/gid 与 mode。

4. **文本会被当成文件**
   `EXTRA_TEXT` 进去，LocalSend 显示为一个 UUID 命名的 txt 条目；>64 KB 脚本会落盘再发。

5. **必须有 rish（root）**
   普通 Termux 从后台调 `am start` 会被 Android 的 BAL 限制静默吞掉
   （打印 `Starting:` 但什么都不发生）。脚本依赖 `rish`，它是 root：
   `rish -c 'id'` 应返回 `uid=0`。
   `rish -c` 的 PATH 只有 `$PREFIX/bin`，系统命令要写绝对路径或
   `export PATH=/system/bin:$PATH`。

6. **App 的 uid 要解析稳**
   暂存目录的所有者必须等于 LocalSend 的 uid。优先用
   `stat -c %u /data/data/org.localsend.localsend_app` 取，拿不到再退回
   `ls -nd`；两者都失败时必须中止，不能静默回退成 `1000`，否则文件会变成
   `system` 所有，发送时才报 `Permission denied`。

## 排错

| 现象 | 原因 / 处理 |
|---|---|
| 发送瞬间“错误”，详情 `Permission denied (os error 13)` | staging 位置不对，必须用 `--stage app` |
| 界面停在“等待响应中……” | 对端没点接受；不是脚本问题 |
| 队列里堆了旧条目 | 用 `--fresh`，或手动点右上角 × 清空 |
| 只看到一个文件 | 旧版是逐文件发、中间有空窗；当前脚本先暂存再整批发，仍出现就加 `--fresh` 重置队列 |
| `am start` 无反应 | 没走 rish；检查 `rish -c 'id'` |
| 连接 53317 超时 | App 被系统冻结，先 `am start` 拉前台并唤醒屏幕 |

## 想自己做 UI 自动化时

- 截图坐标要乘缩放比：`实际宽 / 截图宽`（本机是 1216/920 ≈ 1.32）
- 每次工具调用后宿主 App 会抢回前台，所以“拉起 App + 点击 + 截图”必须写在**同一条**
  `rish -c` 命令里
- `uiautomator dump` 对 Flutter 应用（LocalSend）只返回空节点，除非系统里已启用无障碍服务
