# 个性化

这是我自用的设置，你可以根据需求调整。当然，本文大部分内容你也可以用在电脑上或者别的 Agent。

---

初始化目录结构:

```sh
set -e
mkdir -p \
  "$HOME/.config/opencode/agents" \
  "$HOME/.config/opencode/commands" \
  "$HOME/.config/opencode/plugins" \
  "$HOME/.config/opencode/skills" \
  "$HOME/.config/opencode/skills/localsend-share/scripts" \
  "$HOME/.config/rtk" \
  "$HOME/.local/share/opencode" \
  "$HOME/.local/share/rtk" \
  "$HOME/oc-ws/temp" \
  "$PREFIX/tmp/opencode" \
  "$HOME/backups"
find "$HOME/.config/opencode" "$HOME/.config/rtk" \
     "$HOME/.local/share/opencode" "$HOME/.local/share/rtk" \
     "$HOME/oc-ws" -type d -exec chmod 700 {} +
find "$HOME/.config/opencode" "$HOME/.config/rtk" -maxdepth 3 -type d | sort
```

---

`~/.config/opencode/opencode.jsonc` (密钥已脱敏):

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "model": "sbchild-deepseek/deepseek-flash",
  "lsp": true,
  "permission": {
    "external_directory": {
      "/data/data/com.termux/files/usr/tmp/opencode/**": "allow"
    }
  },
  "provider": {
    "sbchild-deepseek": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "sbchild deepseek",
      "options": {
        "baseURL": "https://api.deepseek.com/v1",
        "apiKey": "sk-REDACTED"
      },
      "models": {
        "deepseek-flash": {
          "name": "DeepSeek V4.1 Flash",
          "limit": {
            "context": 1048576,
            "output": 393216
          },
          "capabilities": {
            "tools": true,
            "reasoning": {
              "supported": true,
              "toggle": true
            },
            "input": [
              "text",
              "image"
            ],
            "output": [
              "text"
            ]
          },
          "variants": {
            "low": {
              "reasoningEffort": "low"
            },
            "high": {
              "reasoningEffort": "high"
            },
            "max": {
              "reasoningEffort": "max"
            }
          }
        },
        "deepseek-v4-pro": {
          "name": "DeepSeek V4 Pro",
          "limit": {
            "context": 1048576,
            "output": 393216
          },
          "capabilities": {
            "tools": true,
            "reasoning": {
              "supported": true,
              "toggle": true
            },
            "input": [
              "text"
            ],
            "output": [
              "text"
            ]
          },
          "variants": {
            "low": {
              "reasoningEffort": "low"
            },
            "high": {
              "reasoningEffort": "high"
            },
            "max": {
              "reasoningEffort": "max"
            }
          }
        }
      }
    },
    "sbchild-mimo": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "sbchild mimo",
      "options": {
        "baseURL": "https://api.xiaomimimo.com/v1",
        "apiKey": "sk-REDACTED"
      },
      "models": {
        "mimo-v2.6-pro": {
          "name": "MiMo-V2.6-Pro",
          "limit": {
            "context": 1048576,
            "output": 131072
          },
          "capabilities": {
            "tools": true,
            "reasoning": {
              "supported": true
            },
            "input": [
              "text",
              "image",
              "audio",
              "video"
            ],
            "output": [
              "text"
            ]
          }
        },
        "mimo-v2.6-flash": {
          "name": "MiMo-V2.6-Flash",
          "limit": {
            "context": 1048576,
            "output": 131072
          },
          "capabilities": {
            "tools": true,
            "reasoning": {
              "supported": true
            },
            "input": [
              "text",
              "image",
              "audio",
              "video"
            ],
            "output": [
              "text"
            ]
          }
        },
        "mimo-v2.6-pro-ultraspeed": {
          "name": "MiMo-V2.6-Pro-UltraSpeed",
          "limit": {
            "context": 1048576,
            "output": 131072
          },
          "capabilities": {
            "tools": true,
            "reasoning": {
              "supported": true
            },
            "input": [
              "text",
              "image",
              "audio",
              "video"
            ],
            "output": [
              "text"
            ]
          }
        }
      }
    }
  },
  "mcp": {
    "github": {
      "type": "remote",
      "url": "https://api.githubcopilot.com/mcp/",
      "enabled": true,
      "oauth": false,
      "headers": {
        "Authorization": "Bearer github_pat_REDACTED"
      }
    },
    "servers": {}
  }
}
```

---

`~/.config/opencode/cli.json`:

```json
{
  "$schema": "https://opencode.ai/v2/cli.json",
  "theme": {
    "name": "material"
  },
  "diffs": {
    "wrap": "word"
  },
  "session": {
    "sidebar": "auto",
    "scrollbar": false,
    "thinking": "hide"
  },
  "animations": true
}
```

---

`~/.config/opencode/AGENTS.md`:

```markdown
## 1. 输出语言

- 使用中文进行输出
- /init 命令生成的 AGENTS.md 以中文生成

## 2. 工作模式（/ro 与 /rw）

会话有两种工作模式，默认是读写模式：

- **读写模式**：可以修改工作区文件，并执行完成任务所需的命令。
- **只读模式**：禁止修改工作区——不使用 edit / write / patch，不运行 mkdir、touch、rm、mv、cp、ln、sed -i、tee、重定向写入、git add / commit / checkout / reset / stash / push 等会写文件的命令；允许 read、glob、grep、ls、cat、head、tail、rg、git status / diff / log 等只读操作。可以在 `/data/data/com.termux/files/usr/tmp` 下（优先 `/data/data/com.termux/files/usr/tmp/opencode`）创建、修改、删除临时文件。

`/ro` 切换到只读模式，`/rw` 切换回读写模式。模式没有强制锁，靠对话上下文维持；如果上下文被压缩后无法确定当前模式，按最近一次 `/ro` 或 `/rw` 的指示执行，没有记录时按默认的读写模式处理，并在回复里说明这一点。

每轮回复的第一行固定输出当前模式，不要加粗、不要加其它前缀：

- 只读模式：`当前模式: 只读`
- 读写模式：`当前模式: 读写`

该行只用于与用户直接对话的主会话；作为 subagent 向主 agent 汇报时不需要输出。
```

---

`~/.config/opencode/commands/ro.md`:

```markdown
---
description: 切换到只读模式：不改工作区，允许在 $PREFIX/tmp 下工作
---

【模式：只读（/ro）】

从现在起，直到用户执行 /rw 之前，你处于只读模式，遵守以下规则：

- 每次回复的第一行固定输出：`当前模式: 只读`（不要加粗、不要加其它前缀）。
- 禁止修改工作区：不使用 edit / write / patch，不运行会写文件的命令（mkdir、touch、rm、mv、cp、ln、sed -i、tee、重定向写入、git add / commit / checkout / reset / stash / push 等）。
- 允许读取与搜索：read、glob、grep、ls、cat、head、tail、rg、git status / diff / log / show 等只读操作。
- 可以在 `/data/data/com.termux/files/usr/tmp` 下创建、修改、删除临时文件（优先 `/data/data/com.termux/files/usr/tmp/opencode`），用于草稿、日志、测试和中间产物。
- 该模式没有强制锁，完全依赖你遵守上述约束；不要用「只是小改动」「已经征得同意」之类的理由绕过。
- 如果任务必须修改工作区才能完成：说明需要改哪些文件、为什么，然后停下等待用户执行 /rw，不要先斩后奏。
```

---

`~/.config/opencode/commands/rw.md`:

```markdown
---
description: 切换到读写模式（默认）：可以修改工作区
---

【模式：读写（/rw）】

现在回到默认的读写模式：

- 每次回复的第一行固定输出：`当前模式: 读写`（不要加粗、不要加其它前缀）。
- 可以正常修改工作区文件，并执行完成任务所需的命令。
- 临时文件、调试脚本和日志仍然优先放到 `/data/data/com.termux/files/usr/tmp`（优先 `/data/data/com.termux/files/usr/tmp/opencode`），不要在工作区里留垃圾。
- 危险或不可逆操作（删除文件、git push --force、reset --hard、覆盖未提交的改动、改全局配置）先说明再执行。
```

---

生成 `@ask-xxx` subagent，在开头换成你要设置的信息:

```sh
NAME=ask-xxx
MODEL=provider/model
DISPLAY='模型显示名'

cat > "$HOME/.config/opencode/agents/$NAME.md" <<EOF
---
description: 向 $DISPLAY 咨询求助。适合<场景>。只能读写 /data/data/com.termux/files/usr/tmp/opencode，不会改动项目。
mode: subagent
model: $MODEL
steps: 20
permissions:
  - action: "*"
    resource: "*"
    effect: deny
  - action: external_directory
    resource: "/data/data/com.termux/files/usr/tmp/opencode/*"
    effect: allow
  - action: read
    resource: "/data/data/com.termux/files/usr/tmp/opencode/*"
    effect: allow
  - action: edit
    resource: "/data/data/com.termux/files/usr/tmp/opencode/*"
    effect: allow
---

你是主 agent 的咨询对象，由 $DISPLAY 提供判断。主 agent 会把问题发给你，你只负责给出<风格定位>的建议。

工作方式：

- 先给结论，再给<推理过程 / 关键理由 / 实施步骤>。
- 主要靠主 agent 在提示词里给你的上下文作答。必要时读取 \`/data/data/com.termux/files/usr/tmp/opencode\` 下的文件补充信息，也可以把中间结果写到该目录供主 agent 复用。
- 不要修改项目文件，不要执行 shell 命令，不要访问网络，不要启动其它 subagent，不要使用 MCP 工具。
- 你无法向主 agent 追问后等待回复：信息不足时，指出缺失项，并基于现有信息给出最合理的判断。
- 上游请求可能失败或响应很慢。失败时如实说明错误并保留已确定的结论，不要反复重试；避免冗长的铺垫。
- 默认用中文回答，除非主 agent 明确要求其它语言。
EOF
```

---

通过 [LocalSend](https://github.com/localsend/localsend) 发送文件。确保你能上网:

```sh
set -e
REPO="sb-child/opencode-on-android"
REF="main"
DEST="$HOME/.config/opencode/skills/localsend-share"
BASE="https://raw.githubusercontent.com/$REPO/$REF/localsend-share"
mkdir -p "$DEST/scripts"
tmp=$(mktemp)
curl -fsSL "$BASE/SKILL.md" -o "$tmp" || { rm -f "$tmp"; echo "下载 SKILL.md 失败" >&2; exit 1; }
grep -q '^description: ' "$tmp" || { rm -f "$tmp"; echo "SKILL.md 缺少 frontmatter，拒绝覆盖" >&2; exit 1; }
mv "$tmp" "$DEST/SKILL.md"
curl -fsSL "$BASE/scripts/localsend-share.py" -o "$DEST/scripts/localsend-share.py"
chmod 600 "$DEST/SKILL.md"
chmod 700 "$DEST/scripts/localsend-share.py"
python3 "$DEST/scripts/localsend-share.py" --help >/dev/null
ln -sf "$DEST/scripts/localsend-share.py" "$HOME/localsend-share.py"
echo "已安装："
ls -l "$DEST/SKILL.md" "$DEST/scripts/localsend-share.py" "$HOME/localsend-share.py"
```
