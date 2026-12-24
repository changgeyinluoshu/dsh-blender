# 多智能体接入（MCP）

v0.3.0 起，本项目除了 DSH 插件，还提供一个**零依赖 MCP server**（`mcp/server.mjs`），
把全部 29 个 `blender_*` 工具暴露给任何支持 MCP 的智能体。工具定义与 DSH 插件
共用同一份（`lib/index.js` 的 `buildTools`），不会出现两边不一致。

前提不变：Blender 里要启用 **DSH Blender Bridge** add-on（监听 `127.0.0.1:9880`），
MCP server 只是把智能体的调用转发给它。

## 启动方式

```bash
# stdio（本地客户端拉起，最常用）
node /path/to/dsh-blender/mcp/server.mjs

# 本地 HTTP（Streamable HTTP 简化版，默认只绑 127.0.0.1:9881）
node /path/to/dsh-blender/mcp/server.mjs --http 9881
```

装成包后也可以用 bin：`dsh-blender-mcp`（stdio）/ `dsh-blender-mcp --http 9881`。

环境变量（沿用插件配置体系）：

| 变量 | 说明 |
| --- | --- |
| `DSH_BLENDER_HOST` / `DSH_BLENDER_PORT` | Blender 桥地址（默认 `127.0.0.1:9880`） |
| `DSH_BLENDER_TOKEN` | 桥的共享令牌（两端一致才放行） |
| `DSH_BLENDER_OUTPUT_DIR` | 渲染图/导出文件目录 |
| `DSH_BLENDER_MCP_TOKEN` | HTTP 模式 Bearer 令牌；绑非回环地址时**必填** |
| `DSH_BLENDER_MCP_HOST` | HTTP 绑定地址（默认 `127.0.0.1`） |

> ⚠️ 安全：`blender_run_python` 等于在 Blender 里执行任意 Python。stdio 模式由
> 本地客户端拉起，风险与本地程序一致；HTTP 模式**不要**无令牌暴露到局域网/公网。

## 各客户端可行性一览

| 客户端 | 方式 | 可行性 |
| --- | --- | --- |
| DSH（DeepSeek Harness） | 原生插件 | ✅ 原有方式，不用 MCP |
| 豆包工作（桌面客户端） | 自定义连接器 · STDIO | ✅ 支持（见下） |
| WorkBuddy | `~/.workbuddy/mcp.json` · stdio | ✅ 支持（见下） |
| Claude Desktop / Cursor / VS Code / Cherry Studio 等 | stdio 配置 JSON | ✅ 通用模板见下 |
| ChatGPT（网页版） | 远程 MCP（Streamable HTTP + 公网 HTTPS） | ⚠️ 不能直连本地 stdio，见下 |
| 豆包普通聊天（网页/手机） | — | ❌ 无自定义 MCP 入口（以产品最新文档为准） |

### 豆包工作

豆包工作桌面客户端有「自定义连接器」入口，支持 STDIO 类型（据社区实测，
以产品最新界面为准）：

1. 登录后进入「技能·连接器·伙伴」→ 右上角「+ 新建」→「新建自定义连接器」；
2. 传输类型选 **STDIO**；
3. 服务器名称填 `dsh-blender`，命令填 `node`，参数逐个添加
   `C:/path/to/dsh-blender/mcp/server.mjs`（换成你的实际路径）；
4. 保存后在「我的技能 → 连接器」里确认已启用，首次失败可点「重新启动」。

注意：自定义连接器依赖本机进程，只能在本地电脑用，不能跨云电脑。

### WorkBuddy

编辑 `~/.workbuddy/mcp.json`（Windows 为用户目录下 `.workbuddy\mcp.json`），
把下面这段**合并**进 `mcpServers`（不要整段覆盖已有配置）：

```json
{
  "mcpServers": {
    "dsh-blender": {
      "command": "node",
      "args": ["C:/path/to/dsh-blender/mcp/server.mjs"],
      "env": { "DSH_BLENDER_PORT": "9880" }
    }
  }
}
```

保存后回连接器管理页面点「信任」启用（新服务器不会自动激活），再新开会话验证。
路径在 Windows 下建议用正斜杠。若配置没生效，检查 `~/.workbuddy-ai/mcp.json`
（个别版本路径不同，以 WorkBuddy 最新文档为准）。

### Claude Desktop / Cursor / VS Code / 通用 MCP 客户端

通用 stdio 配置模板（各客户端字段名略有差异，`command`/`args`/`env` 是共识）：

```json
{
  "mcpServers": {
    "dsh-blender": {
      "command": "node",
      "args": ["/path/to/dsh-blender/mcp/server.mjs"],
      "env": {
        "DSH_BLENDER_HOST": "127.0.0.1",
        "DSH_BLENDER_PORT": "9880",
        "DSH_BLENDER_OUTPUT_DIR": "/path/to/blender-outputs"
      }
    }
  }
}
```

- Claude Desktop：写入 `claude_desktop_config.json` 后重启客户端；
- Cursor：Settings → MCP → Add new MCP server，选 command 类型；
- VS Code：`.vscode/mcp.json`（字段为 `servers`，以 VS Code 最新文档为准）。

### ChatGPT

ChatGPT 网页版只连**远程** MCP：它运行在 OpenAI 云端，无法拉起你电脑上的
本地进程，所以 stdio 配置填不进去。可行路径：

1. 本地起 HTTP 模式并设令牌：
   `DSH_BLENDER_MCP_TOKEN=你的强令牌 node mcp/server.mjs --http 9881`
2. 用隧道工具（如 Cloudflare Tunnel / ngrok 等）把 `http://127.0.0.1:9881/mcp`
   暴露成公网 HTTPS 地址；或使用 OpenAI 的 Secure MCP Tunnel（若你的账号可用）；
3. 在 ChatGPT 网页版的插件/连接器设置里添加自定义 MCP 服务器，填公网
   `https://…/mcp` 地址与鉴权方式（入口位置随版本变化，以 OpenAI 最新文档为准；
   完整工具调用可能需要开发者模式/相应套餐）。

**风险提示**：隧道暴露的等于「远程执行 Blender Python」的能力。务必设强令牌、
用完关隧道、不要把地址发给别人。本项目的 HTTP 模式是无状态简化实现
（POST /mcp、JSON 响应、Bearer 鉴权），未实现 OAuth 2.1；若 ChatGPT 要求
OAuth 流程，可能需要再套一层支持 OAuth 的网关——这一点未实测，如实标注。

## 验证接通

在任意客户端里说一句：「用 blender_configure 查一下 Blender 连接状态」。
返回 `bridge_online: true` 即全链路通；`false` 说明 Blender 没开或 add-on
没启用，工具会返回中文修复提示。
