#!/usr/bin/env node
/**
 * dsh-blender MCP server —— 让任何支持 MCP 的智能体都能操作 Blender。
 *
 * 与 DSH 插件共用同一份工具定义（lib/index.js 的 buildTools），
 * schema 只维护一处。零依赖，手写 JSON-RPC。
 *
 * 用法：
 *   node mcp/server.mjs              # stdio（豆包工作/WorkBuddy/Claude Desktop/Cursor/VS Code 等本地客户端）
 *   node mcp/server.mjs --http 9881  # 本地 Streamable HTTP（默认只绑 127.0.0.1）
 *
 * 环境变量（沿用插件配置体系）：
 *   DSH_BLENDER_HOST / DSH_BLENDER_PORT / DSH_BLENDER_TOKEN  Blender 桥地址
 *   DSH_BLENDER_OUTPUT_DIR                                   渲染/导出目录
 *   DSH_BLENDER_MCP_TOKEN   HTTP 模式的 Bearer 令牌；绑非回环地址时必填
 *   DSH_BLENDER_MCP_HOST    HTTP 绑定地址（默认 127.0.0.1）
 *
 * 安全：blender_run_python 等于在 Blender 里执行任意代码。stdio 模式由
 * 本地客户端拉起，风险与本地程序一致；HTTP 模式切勿无令牌暴露公网。
 */
import { createServer } from 'node:http'
import { buildTools } from '../lib/index.js'

const SERVER_INFO = { name: 'dsh-blender', version: '0.3.0' }
const DEFAULT_PROTOCOL = '2025-03-26'

const { tools } = buildTools({})
const toolMap = new Map(tools.map((tool) => [tool.name, tool]))

/** 处理一条 JSON-RPC 消息；通知（无 id）返回 null。 */
export async function handleMessage(message) {
  const { id, method, params } = message ?? {}
  const isNotification = id === undefined || id === null
  const reply = (result) => (isNotification ? null : { jsonrpc: '2.0', id, result })
  const fail = (code, text) => (isNotification ? null : { jsonrpc: '2.0', id, error: { code, message: text } })

  switch (method) {
    case 'initialize':
      return reply({
        protocolVersion: params?.protocolVersion || DEFAULT_PROTOCOL,
        capabilities: { tools: { listChanged: false } },
        serverInfo: SERVER_INFO,
        instructions:
          'Blender 建模工具集。先 blender_status / blender_configure action=status 确认桥在线；' +
          '游戏场景：blender_terrain → blender_prop（house/tree/rock/lamp/fence/road）→ blender_scatter → ' +
          'blender_atmosphere → blender_render_view 四视图自检 → blender_export preset=godot/unity/unreal。',
      })
    case 'notifications/initialized':
    case 'notifications/cancelled':
      return null
    case 'ping':
      return reply({})
    case 'tools/list':
      return reply({
        tools: tools.map((tool) => ({
          name: tool.name,
          description: tool.description,
          inputSchema: tool.parameters,
        })),
      })
    case 'tools/call': {
      const tool = toolMap.get(params?.name)
      if (!tool) return fail(-32602, `未知工具：${params?.name}`)
      try {
        const result = await tool.execute(params?.arguments ?? {}, {})
        const text = typeof result === 'string' ? result : JSON.stringify(result ?? null, null, 2)
        return reply({ content: [{ type: 'text', text }], isError: false })
      } catch (error) {
        // 工具失败（含 Blender 没开）以 isError 内容返回，不让协议层崩溃，
        // 智能体能读到中文修复提示并自行处理。
        return reply({
          content: [{ type: 'text', text: `工具 ${tool.name} 失败：${error?.message ?? error}` }],
          isError: true,
        })
      }
    }
    default:
      return fail(-32601, `不支持的方法：${method}`)
  }
}

/** stdio 传输：一行一条 JSON-RPC（MCP stdio 规范）。日志只能写 stderr。 */
function serveStdio() {
  let buffer = ''
  process.stdin.setEncoding('utf8')
  process.stdin.on('data', async (chunk) => {
    buffer += chunk
    let index
    while ((index = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, index).trim()
      buffer = buffer.slice(index + 1)
      if (!line) continue
      let message
      try {
        message = JSON.parse(line)
      } catch {
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }) + '\n')
        continue
      }
      const response = await handleMessage(message)
      if (response) process.stdout.write(JSON.stringify(response) + '\n')
    }
  })
  process.stderr.write(`[dsh-blender-mcp] stdio 就绪，${tools.length} 个工具\n`)
}

/** Streamable HTTP（无状态简化版）：POST /mcp 收 JSON-RPC，JSON 响应。 */
function serveHttp(port) {
  const host = process.env.DSH_BLENDER_MCP_HOST || '127.0.0.1'
  const token = process.env.DSH_BLENDER_MCP_TOKEN || ''
  const loopback = ['127.0.0.1', 'localhost', '::1'].includes(host)
  if (!loopback && !token) {
    process.stderr.write('[dsh-blender-mcp] 拒绝启动：绑定非回环地址必须设置 DSH_BLENDER_MCP_TOKEN。\n')
    process.exit(1)
  }
  const server = createServer((req, res) => {
    const send = (status, payload) => {
      res.writeHead(status, { 'content-type': 'application/json' })
      res.end(payload === undefined ? '' : JSON.stringify(payload))
    }
    if (req.method !== 'POST' || !req.url.startsWith('/mcp')) return send(405, { error: 'POST /mcp only' })
    if (token && req.headers.authorization !== `Bearer ${token}`) return send(401, { error: 'unauthorized' })
    let body = ''
    req.on('data', (chunk) => { body += chunk })
    req.on('end', async () => {
      let message
      try {
        message = JSON.parse(body)
      } catch {
        return send(400, { jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } })
      }
      const response = await handleMessage(message)
      if (!response) return send(202)
      return send(200, response)
    })
  })
  server.listen(port, host, () => {
    process.stderr.write(`[dsh-blender-mcp] HTTP http://${host}:${port}/mcp（${tools.length} 个工具${token ? '，Bearer 鉴权' : ''}）\n`)
  })
}

const httpIndex = process.argv.indexOf('--http')
if (httpIndex >= 0) {
  serveHttp(Number(process.argv[httpIndex + 1]) || 9881)
} else if (import.meta.url === `file://${process.argv[1]}` || process.argv[1]?.endsWith('server.mjs')) {
  serveStdio()
}
