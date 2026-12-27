/**
 * MCP server 离线测试：子进程喂 JSON-RPC，验证 initialize/tools/list/tools/call。
 * 不需要 Blender：configure status 不连桥也能返回；连不上桥的工具应回 isError。
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')

/** 启动 MCP server 并提供逐条请求-响应通道。 */
function startMcp(env = {}) {
  const child = spawn(process.execPath, [join(ROOT, 'mcp', 'server.mjs')], {
    env: { ...process.env, DSH_BLENDER_PORT: '1', ...env },
    stdio: ['pipe', 'pipe', 'pipe'],
  })
  let buffer = ''
  const waiters = new Map()
  child.stdout.setEncoding('utf8')
  child.stdout.on('data', (chunk) => {
    buffer += chunk
    let index
    while ((index = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, index).trim()
      buffer = buffer.slice(index + 1)
      if (!line) continue
      const message = JSON.parse(line)
      waiters.get(message.id)?.(message)
      waiters.delete(message.id)
    }
  })
  let nextId = 1
  return {
    child,
    request(method, params) {
      const id = nextId++
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error(`MCP ${method} 超时`)), 10000)
        waiters.set(id, (message) => { clearTimeout(timer); resolve(message) })
        child.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n')
      })
    },
    notify(method, params) {
      child.stdin.write(JSON.stringify({ jsonrpc: '2.0', method, params }) + '\n')
    },
    close() { child.kill() },
  }
}

test('MCP initialize / tools/list 暴露全部 blender_* 工具', async () => {
  const mcp = startMcp()
  try {
    const init = await mcp.request('initialize', { protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: 'test', version: '0' } })
    assert.equal(init.result.protocolVersion, '2025-03-26')
    assert.equal(init.result.serverInfo.name, 'dsh-blender')
    mcp.notify('notifications/initialized')
    const list = await mcp.request('tools/list')
    const names = list.result.tools.map((tool) => tool.name)
    assert.equal(names.length, 34)
    for (const name of ['blender_terrain', 'blender_prop', 'blender_scatter', 'blender_atmosphere', 'blender_export', 'blender_marker']) {
      assert.ok(names.includes(name), name)
    }
    const terrain = list.result.tools.find((tool) => tool.name === 'blender_terrain')
    assert.equal(terrain.inputSchema.type, 'object')
    assert.ok(terrain.inputSchema.properties.seed)
    const pong = await mcp.request('ping')
    assert.deepEqual(pong.result, {})
  } finally {
    mcp.close()
  }
})

test('MCP tools/call：无 Blender 时 configure 返回结构、建模工具回 isError 不崩溃', async () => {
  const mcp = startMcp()
  try {
    await mcp.request('initialize', { protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: 'test', version: '0' } })
    const status = await mcp.request('tools/call', { name: 'blender_configure', arguments: { action: 'status' } })
    assert.equal(status.result.isError, false)
    assert.match(status.result.content[0].text, /bridge_online/)
    const terrain = await mcp.request('tools/call', { name: 'blender_terrain', arguments: { size: 60 } })
    assert.equal(terrain.result.isError, true)
    assert.match(terrain.result.content[0].text, /blender_terrain 失败/)
    const unknown = await mcp.request('tools/call', { name: 'nope', arguments: {} })
    assert.equal(unknown.error.code, -32602)
    const badMethod = await mcp.request('resources/list')
    assert.equal(badMethod.error.code, -32601)
  } finally {
    mcp.close()
  }
})
