# Codex / Grok / Antigravity / Claude Code CLI 技能

四个技能通过原生协议监督外部 CLI，显示实际工具进度，并处理各自支持的交互、审批、取消和会话续接：

| 仓库目录 | 技能名 | 默认协议 | 兼容入口 |
| --- | --- | --- | --- |
| `grok/` | `grok` | Grok ACP | Grok 直接 headless 调用 |
| `codex-cli/` | `codex-cli` | Codex app-server stdio | `codex exec --json` |
| `agy/` | `agy` | Antigravity `agy acp` stdio | 暂无 |
| `claude-code/` | `claude-code` | Claude Code print-mode JSONL | 暂无 |

在 Codex App 中，默认把外部 CLI 的问题作为当前对话里的一条普通消息发出：注明是哪个 CLI 在问，保留问题和选项，让用户直接回复，不依赖问答卡。Codex CLI、Grok 若已有仍有效的原生问答请求，就把回复传回原请求；AGY、Claude Code 则先让它把问题写进本轮最终回复，收到用户回答后再在原工作区续接同一会话。等待回答不算任务完成。工具审批另行处理，普通命令的 stdin 提示不在转发范围内。

使用时读取对应 `SKILL.md`。运行器的 `status` 显示工具、待回复请求和最后活动时间，`events` 支持游标增量读取。没有新事件只表示暂未观察到活动，不能据此认定卡死。

## 用 skills CLI 安装

这是四个独立的 Agent Skills，通过 GitHub 上的 [skills CLI](https://github.com/vercel-labs/skills) 安装，**不是** npm 包。不要对本仓库执行 `npm install` 或 `npx DJB-Developer/codex-grok-cli-skills`。当前 `skills` CLI 1.5.23 需要 Node.js 22.20+，使用其他版本时以该版本的 `engines` 要求为准。

安装全部四个技能：

```bash
npx skills add DJB-Developer/codex-grok-cli-skills
```

只装其中一个。选择依据是 `SKILL.md` 的 `name`，不是仓库目录名：

```bash
npx skills add DJB-Developer/codex-grok-cli-skills@grok
npx skills add DJB-Developer/codex-grok-cli-skills@codex-cli
npx skills add DJB-Developer/codex-grok-cli-skills@agy
npx skills add DJB-Developer/codex-grok-cli-skills@claude-code
```

等价写法：`--skill grok`、`--skill codex-cli`、`--skill agy`、`--skill claude-code`。`@grok-cli` 或 `--skill grok-cli` 不会匹配 Grok 技能。完整 GitHub URL 与 `owner/repo` 简写等价。

先查看、不安装：

```bash
npx skills add DJB-Developer/codex-grok-cli-skills --list
```

常用选项：

- `-g`：安装到用户目录，跨项目可用
- `-a <agent>`：指定目标 Agent（如 `claude-code`、`codex`、`grok`、`cursor`）
- `-y`：跳过确认。在 Agent 内运行时会自动非交互，并安装当前检测到的 Agent
- `--all`：全部技能装到全部 Agent

### 安装结果

CLI 按技能名创建目录，并把该技能目录完整复制进去（`SKILL.md`、`scripts/`、`references/`、`tests/`）。不需要仓库根目录的其他文件，也不需要其他技能。

| 仓库目录 | 技能名 | 安装目录名 |
| --- | --- | --- |
| `grok/` | `grok` | `grok/` |
| `codex-cli/` | `codex-cli` | `codex-cli/` |
| `agy/` | `agy` | `agy/` |
| `claude-code/` | `claude-code` | `claude-code/` |

默认项目范围：canonical 副本在当前仓库的 `.agents/skills/<技能名>/`，并按所选 Agent 链接或复制到对应目录。`-g` 写到用户目录，canonical 为 `~/.agents/skills/<技能名>/`。常见 Agent 目录：

- Claude Code：`~/.claude/skills/<技能名>/`（全局）或 `.claude/skills/`（项目）
- Codex：`~/.codex/skills/<技能名>/`（全局）或 `.agents/skills/`（项目）
- Grok Build：`~/.grok/skills/<技能名>/`（全局）或 `.grok/skills/`（项目）
- Cursor 等通用 Agent：项目 `.agents/skills/`，全局见 [Supported Agents](https://github.com/vercel-labs/skills#supported-agents)

已经手动复制到旧目录 `~/.agents/skills/grok-cli` 的副本不会被这条命令覆盖；`npx skills add` 会创建规范目录 `grok/`。迁移时可在确认旧副本不再使用后删除旧目录。

skills.sh 没有单独的发布步骤。公开仓库被 `npx skills add` 安装后，可通过安装遥测出现在 [skills.sh](https://skills.sh)；本仓库不需要 `package.json` 或根目录 `SKILL.md`。不要在仓库根目录添加 `SKILL.md`，否则 CLI 会只发现那一个技能。

## 维护与手动复制

每个 skill 目录都是独立发布单元。运行时只使用本目录的脚本、引用和测试；修改任一 bridge 时，直接修改对应 skill 的 `scripts/` 文件。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s grok/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s codex-cli/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s agy/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s claude-code/tests -v
```

不使用 skills CLI 时，复制 `grok/`、`codex-cli/`、`agy/` 或 `claude-code/` 的完整目录到技能目录。四个仓库目录都与 `SKILL.md` 的 `name` 一致。

协议能力以已安装 CLI 的 `--help` 和 ACP `initialize` / session 载荷为准，不要把 Grok 版本号写进 skill。交互响应格式见各技能的引用文档。假协议测试、真实 CLI 验证和任务本身的验收是不同证据。

Antigravity 技能需要已安装并已获授权登录的官方 CLI（`agy acp --help`）。默认使用 `agy acp --sandbox --dangerously-skip-permissions`，保留终端沙箱并跳过工具审批。仅在可信的独立工作区使用；需要逐次确认时传 `--manual-approval`。不会代为登录；详见 [agy 技能](agy/SKILL.md)。

Claude Code 技能用官方 `claude -p` JSONL 流，不转发原生问答或审批。使用现有登录、`dontAsk` 和按任务缩小的内置工具列表；详见 [Claude Code 技能](claude-code/SKILL.md)。
