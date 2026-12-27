/**
 * 离线单元测试：协议客户端、错误分类、工具层参数传递。
 * 全部使用内存里的假 Blender 服务，不需要真的启动 Blender。
 *
 * 运行：node --test test/
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import net from 'node:net'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { BRIDGE_ERROR, probe, sendCommand } from '../lib/bridge.js'
import { buildTools } from '../lib/index.js'

/** 起一个假 Blender：把收到的请求交给 handler。 */
function fakeBlender(handler) {
  return new Promise((resolve) => {
    const requests = []
    const server = net.createServer((socket) => {
      let buffer = ''
      socket.on('data', (chunk) => {
        buffer += chunk.toString('utf8')
        let index = buffer.indexOf('\n')
        while (index >= 0) {
          const line = buffer.slice(0, index)
          buffer = buffer.slice(index + 1)
          index = buffer.indexOf('\n')
          if (!line.trim()) continue
          const request = JSON.parse(line)
          requests.push(request)
          handler(request, socket, requests.length)
        }
      })
      socket.on('error', () => undefined)
    })
    server.listen(0, '127.0.0.1', () => {
      resolve({ server, port: server.address().port, requests, close: () => new Promise((done) => server.close(done)) })
    })
  })
}

const reply = (socket, payload) => socket.write(JSON.stringify(payload) + '\n')

test('成功响应按 result 解包', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, { id: request.id, ok: true, result: { blender: '5.2.2' } }))
  try {
    const result = await sendCommand({ host: '127.0.0.1', port: fake.port, cmd: 'ping', params: {}, timeoutMs: 5000 })
    assert.equal(result.blender, '5.2.2')
    assert.equal(fake.requests[0].cmd, 'ping')
  } finally {
    await fake.close()
  }
})

test('Blender 侧报错映射成 BRIDGE_REMOTE 并保留原因', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id,
    ok: false,
    error: { message: '找不到对象：Cube', code: 'OBJECT_NOT_FOUND' },
  }))
  try {
    await assert.rejects(
      () => sendCommand({ host: '127.0.0.1', port: fake.port, cmd: 'object.delete', params: {}, timeoutMs: 5000 }),
      (error) => error.code === BRIDGE_ERROR.REMOTE && error.message.includes('找不到对象：Cube'),
    )
  } finally {
    await fake.close()
  }
})

test('响应被拆成多个分片时仍能解析', async () => {
  const fake = await fakeBlender((request, socket) => {
    const payload = JSON.stringify({ id: request.id, ok: true, result: { ok: 1 } }) + '\n'
    socket.write(payload.slice(0, 5))
    setTimeout(() => socket.write(payload.slice(5)), 10)
  })
  try {
    const result = await sendCommand({ host: '127.0.0.1', port: fake.port, cmd: 'ping', params: {}, timeoutMs: 5000 })
    assert.deepEqual(result, { ok: 1 })
  } finally {
    await fake.close()
  }
})

test('超时被标记为 BRIDGE_TIMEOUT', async () => {
  const fake = await fakeBlender(() => undefined)
  try {
    await assert.rejects(
      () => sendCommand({ host: '127.0.0.1', port: fake.port, cmd: 'render.image', params: {}, timeoutMs: 1000 }),
      (error) => error.code === BRIDGE_ERROR.TIMEOUT,
    )
  } finally {
    await fake.close()
  }
})

test('端口没人监听时给出离线提示', async () => {
  const fake = await fakeBlender(() => undefined)
  const deadPort = fake.port
  await fake.close()
  await assert.rejects(
    () => sendCommand({ host: '127.0.0.1', port: deadPort, cmd: 'ping', params: {}, timeoutMs: 2000 }),
    (error) => error.code === BRIDGE_ERROR.OFFLINE && error.message.includes('DSH Blender Bridge'),
  )
})

test('中止信号能取消等待中的命令', async () => {
  const fake = await fakeBlender(() => undefined)
  const controller = new AbortController()
  setTimeout(() => controller.abort(), 30)
  try {
    await assert.rejects(
      () => sendCommand({ host: '127.0.0.1', port: fake.port, cmd: 'ping', params: {}, timeoutMs: 5000, signal: controller.signal }),
      (error) => error.code === BRIDGE_ERROR.ABORTED,
    )
  } finally {
    await fake.close()
  }
})

test('非法 JSON 响应被归为协议错误', async () => {
  const fake = await fakeBlender((_request, socket) => socket.write('not json\n'))
  try {
    await assert.rejects(
      () => sendCommand({ host: '127.0.0.1', port: fake.port, cmd: 'ping', params: {}, timeoutMs: 5000 }),
      (error) => error.code === BRIDGE_ERROR.PROTOCOL,
    )
  } finally {
    await fake.close()
  }
})

test('probe 在离线时返回 online:false 而不是抛错', async () => {
  const fake = await fakeBlender(() => undefined)
  const deadPort = fake.port
  await fake.close()
  const status = await probe({ host: '127.0.0.1', port: deadPort, timeoutMs: 1500 })
  assert.equal(status.online, false)
  assert.ok(status.error.length > 0)
})

test('工具层把参数原样送到 Blender，并把结果整理成可读结构', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id,
    ok: true,
    result: {
      created: { name: request.params.name, type: 'MESH', vertices: 8, polygons: 6, dimensions: [2, 2, 2], location: [0, 0, 0], materials: [], modifiers: [] },
      scene_counts: { objects: 1 },
    },
  }))
  const { tools } = buildTools({ port: fake.port, outputDir: mkdtempSync(join(tmpdir(), 'dsh-blender-')), timeoutMs: 5000 })
  const create = tools.find((tool) => tool.name === 'blender_create_primitive')
  try {
    const result = await create.execute({ kind: 'cube', name: 'Crate', location: [1, 2, 3] }, {})
    assert.equal(result.created.name, 'Crate')
    assert.equal(fake.requests[0].cmd, 'object.create')
    assert.deepEqual(fake.requests[0].params.location, [1, 2, 3])
    assert.equal(fake.requests[0].params.kind, 'cube')
  } finally {
    await fake.close()
  }
})

test('渲染工具自动分配不覆盖的产物路径', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id,
    ok: true,
    result: { path: request.params.filepath, bytes: 1234, seconds: 0.2 },
  }))
  const outputDir = mkdtempSync(join(tmpdir(), 'dsh-blender-'))
  const { tools } = buildTools({ port: fake.port, outputDir, timeoutMs: 5000 })
  const render = tools.find((tool) => tool.name === 'blender_render_view')
  try {
    const first = await render.execute({}, {})
    writeFileSync(first.path, 'fake png') // 真实渲染会落盘，这里手动落盘以驱动「不覆盖」逻辑
    const second = await render.execute({}, {})
    assert.ok(first.path.endsWith('render.png'), first.path)
    assert.ok(second.path.endsWith('render.01.png'), second.path)
    assert.ok(first.path.startsWith(outputDir))
  } finally {
    await fake.close()
  }
})

test('列表类工具把对象整理成单行摘要', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id,
    ok: true,
    result: {
      total: 1,
      objects: [{
        name: 'TableTop', type: 'MESH', location: [0, 0, 1], dimensions: [2, 2, 0.12], vertices: 8, polygons: 6,
        materials: ['Oak'], modifiers: [{ name: 'Bevel', type: 'BEVEL' }], selected: true,
      }],
    },
  }))
  const { tools } = buildTools({ port: fake.port, timeoutMs: 5000 })
  const list = tools.find((tool) => tool.name === 'blender_list_objects')
  try {
    const result = await list.execute({}, {})
    assert.equal(result.count, 1)
    assert.match(result.objects[0], /TableTop \[MESH\]/)
    assert.match(result.objects[0], /已选中/)
  } finally {
    await fake.close()
  }
})

test('精细建模工具把参数送到对应桥命令', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id, ok: true, result: { created: { name: request.params.name ?? 'X' }, echo: request.params },
  }))
  const { tools } = buildTools({ port: fake.port, timeoutMs: 5000 })
  try {
    const lathe = tools.find((tool) => tool.name === 'blender_lathe')
    await lathe.execute({ name: 'Vase', profile: [[0, 0], [0.14, 0], [0.19, 0.18]] }, {})
    assert.equal(fake.requests.at(-1).cmd, 'model.lathe')
    assert.deepEqual(fake.requests.at(-1).params.profile[1], [0.14, 0])

    const curve = tools.find((tool) => tool.name === 'blender_create_curve')
    await curve.execute({ points: [[0, 0, 0], [0.3, 0, 0.25]], radius: 0.02 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'model.curve')
    assert.equal(fake.requests.at(-1).params.radius, 0.02)

    const array = tools.find((tool) => tool.name === 'blender_array')
    await array.execute({ mode: 'radial', name: 'Petal', count: 8, center: [0, 0, 0] }, {})
    assert.equal(fake.requests.at(-1).cmd, 'model.array_radial')
    assert.equal(fake.requests.at(-1).params.mode, undefined)
    await array.execute({ mode: 'mirror', name: 'Arm', axis: 'X' }, {})
    assert.equal(fake.requests.at(-1).cmd, 'model.mirror_copy')
    await array.execute({ mode: 'path', name: 'Post', count: 5, points: [[0, 0, 0], [4, 0, 0]] }, {})
    assert.equal(fake.requests.at(-1).cmd, 'model.array_path')

    const text = tools.find((tool) => tool.name === 'blender_create_text')
    await text.execute({ body: '茶馆', extrude: 0.05 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'model.text')
  } finally {
    await fake.close()
  }
})

test('blender_batch 原样转发 steps 并保留 stop_on_error', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id, ok: true, result: { total: request.params.steps.length, failed: 0, results: [] },
  }))
  const { tools } = buildTools({ port: fake.port, timeoutMs: 5000 })
  const batch = tools.find((tool) => tool.name === 'blender_batch')
  try {
    const steps = [
      { cmd: 'object.create', params: { kind: 'cube', name: 'Seat' } },
      { cmd: 'material.assign', params: { name: 'Oak', preset: 'wood', targets: ['Seat'] } },
    ]
    const result = await batch.execute({ steps, stop_on_error: false }, {})
    assert.equal(result.total, 2)
    assert.equal(fake.requests[0].cmd, 'batch.execute')
    assert.deepEqual(fake.requests[0].params.steps, steps)
    assert.equal(fake.requests[0].params.stop_on_error, false)
  } finally {
    await fake.close()
  }
})

test('材质预设与多视角参数透传到桥', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id,
    ok: true,
    result: request.cmd === 'render.image'
      ? { paths: ['a.front.png', 'a.iso.png'], views: [], resolution: [960, 720], restored_resolution: [1920, 1080] }
      : { material: { name: 'Oak', procedural: true } },
  }))
  const { tools } = buildTools({ port: fake.port, outputDir: mkdtempSync(join(tmpdir(), 'dsh-blender-')), timeoutMs: 5000 })
  try {
    const material = tools.find((tool) => tool.name === 'blender_material')
    await material.execute({ action: 'create', name: 'Oak', preset: 'wood', hex: '#8a5a33', texture_scale: 6 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'material.create')
    assert.equal(fake.requests.at(-1).params.preset, 'wood')
    assert.equal(fake.requests.at(-1).params.texture_scale, 6)

    const render = tools.find((tool) => tool.name === 'blender_render_view')
    const result = await render.execute({ views: ['front', 'side', 'top', 'iso'] }, {})
    assert.deepEqual(fake.requests.at(-1).params.views, ['front', 'side', 'top', 'iso'])
    assert.match(result.hint, /read_image/)
    // resolution = 本次实际渲染像素，restored_resolution = 恢复后的场景设置，两者透传不混淆
    assert.deepEqual(result.resolution, [960, 720])
    assert.deepEqual(result.restored_resolution, [1920, 1080])
    assert.match(render.description, /actual rendered pixel size/)
  } finally {
    await fake.close()
  }
})

test('工具总数与新工具 schema 完整', () => {
  const { tools } = buildTools({ timeoutMs: 5000 })
  const names = tools.map((tool) => tool.name)
  assert.equal(names.length, 34)
  for (const name of ['blender_create_curve', 'blender_lathe', 'blender_create_text', 'blender_array', 'blender_batch', 'blender_terrain', 'blender_prop', 'blender_scatter', 'blender_atmosphere', 'blender_mesh_qa', 'blender_decimate', 'blender_uv_unwrap', 'blender_assemble', 'blender_marker']) {
    assert.ok(names.includes(name), name)
  }
  const batch = tools.find((tool) => tool.name === 'blender_batch')
  assert.deepEqual(batch.parameters.required, ['steps'])
  assert.equal(batch.parameters.properties.steps.items.properties.cmd.type, 'string')
})

test('游戏场景工具与导出预设转发到桥', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id, ok: true, result: { cmd: request.cmd },
  }))
  const { tools } = buildTools({ port: fake.port, outputDir: mkdtempSync(join(tmpdir(), 'dsh-blender-')), timeoutMs: 5000 })
  try {
    await tools.find((t) => t.name === 'blender_terrain').execute({ size: 60, seed: 7 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'game.terrain')
    await tools.find((t) => t.name === 'blender_prop').execute({ kind: 'house', location: [6, 4, 0] }, {})
    assert.equal(fake.requests.at(-1).cmd, 'game.prop')
    await tools.find((t) => t.name === 'blender_scatter').execute({ source: 'Tree', count: 120, avoid_radius: 13 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'game.scatter')
    await tools.find((t) => t.name === 'blender_atmosphere').execute({ preset: 'sunset' }, {})
    assert.equal(fake.requests.at(-1).cmd, 'game.atmosphere')
    await tools.find((t) => t.name === 'blender_export').execute({ preset: 'godot' }, {})
    assert.equal(fake.requests.at(-1).cmd, 'export.file')
    assert.equal(fake.requests.at(-1).params.format, 'glb')
    assert.equal(fake.requests.at(-1).params.preset, 'godot')
    await tools.find((t) => t.name === 'blender_export').execute({ preset: 'unreal' }, {})
    assert.equal(fake.requests.at(-1).params.format, 'fbx')
    assert.equal(fake.requests.at(-1).params.triangulate, true)
    // v0.4 精致化参数透传：草花资产、岛屿地形、散布换色、树变体
    await tools.find((t) => t.name === 'blender_prop').execute({ kind: 'grass', blades: 9, seed: 2 }, {})
    assert.equal(fake.requests.at(-1).params.kind, 'grass')
    assert.equal(fake.requests.at(-1).params.blades, 9)
    await tools.find((t) => t.name === 'blender_prop').execute({ kind: 'tree', variant: 'autumn', layers: 5 }, {})
    assert.equal(fake.requests.at(-1).params.variant, 'autumn')
    // v0.7.1：树去假新参数透传
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'tree', style: 'round', jitter: 0.8, branches: 6, seed: 7 }, {})
    assert.equal(fake.requests.at(-1).params.jitter, 0.8)
    assert.equal(fake.requests.at(-1).params.branches, 6)
    await tools.find((t) => t.name === 'blender_terrain').execute({ shape: 'island', seed: 7 }, {})
    assert.equal(fake.requests.at(-1).params.shape, 'island')
    await tools.find((t) => t.name === 'blender_scatter').execute({ source: 'Grass', count: 500, vary_color: true, tilt: 0.08 }, {})
    assert.equal(fake.requests.at(-1).params.vary_color, true)
    assert.equal(fake.requests.at(-1).params.tilt, 0.08)
    const prop = tools.find((t) => t.name === 'blender_prop')
    assert.ok(prop.parameters.properties.kind.enum.includes('flower'))
    // v0.5 花海地铁：新 kind 枚举 + 参数透传 + cyberpunk 氛围
    for (const kind of ['station_platform', 'train', 'track', 'neon_sign', 'tunnel_arch']) {
      assert.ok(prop.parameters.properties.kind.enum.includes(kind), kind)
    }
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'train', cars: 3, car_length: 18, accent_color: '#ff4fa3', sign_text: 'BLOOMLINE' }, {})
    assert.equal(fake.requests.at(-1).params.kind, 'train')
    assert.equal(fake.requests.at(-1).params.cars, 3)
    assert.equal(fake.requests.at(-1).params.accent_color, '#ff4fa3')
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'station_platform', length: 60, sign_text: '花海站 BLOOMLINE', screen_doors: true }, {})
    assert.equal(fake.requests.at(-1).params.sign_text, '花海站 BLOOMLINE')
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'neon_sign', text: '花海地铁', color: '#22d3ee' }, {})
    assert.equal(fake.requests.at(-1).params.text, '花海地铁')
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'flower', glow: true, glow_strength: 1.6 }, {})
    assert.equal(fake.requests.at(-1).params.glow, true)
    await tools.find((t) => t.name === 'blender_scatter').execute(
      { source: 'GlowFlower', count: 1200, area_size: [70, 6], align_ground: false }, {})
    assert.deepEqual(fake.requests.at(-1).params.area_size, [70, 6])
    await tools.find((t) => t.name === 'blender_atmosphere').execute({ preset: 'cyberpunk' }, {})
    assert.equal(fake.requests.at(-1).cmd, 'game.atmosphere')
    assert.equal(fake.requests.at(-1).params.preset, 'cyberpunk')
    // v0.5.1 实测修复：fog=true/false 与 exposure 透传（桥端归一化，bool 不再当 dict）
    await tools.find((t) => t.name === 'blender_atmosphere').execute({ preset: 'cyberpunk', fog: true }, {})
    assert.equal(fake.requests.at(-1).params.fog, true)
    await tools.find((t) => t.name === 'blender_atmosphere').execute({ preset: 'cyberpunk', fog: false, exposure: 0.22 }, {})
    assert.equal(fake.requests.at(-1).params.fog, false)
    assert.equal(fake.requests.at(-1).params.exposure, 0.22)
    const atmo = tools.find((t) => t.name === 'blender_atmosphere')
    assert.ok(atmo.parameters.properties.preset.enum.includes('bloom_dusk'))
    // v0.7 古典建筑：新 kind 枚举 + 参数透传 + 坐标标尺工具
    for (const kind of ['column', 'colonnade', 'arch', 'dome', 'pediment', 'stairs', 'balustrade', 'facade', 'obelisk']) {
      assert.ok(prop.parameters.properties.kind.enum.includes(kind), kind)
    }
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'colonnade', count: 9, arc_radius: 18, arc_angle: 80, style: 'corinthian' }, {})
    assert.equal(fake.requests.at(-1).params.kind, 'colonnade')
    assert.equal(fake.requests.at(-1).params.arc_radius, 18)
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'dome', radius: 6, ribs: 16, dome_color: '#64857a' }, {})
    assert.equal(fake.requests.at(-1).params.dome_color, '#64857a')
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'facade', width: 24, floors: 2, bays: 5, window_style: 'arch', glow: true }, {})
    assert.equal(fake.requests.at(-1).params.bays, 5)
    await tools.find((t) => t.name === 'blender_marker').execute(
      { action: 'place', location: [1, 2, 3], radius: 6 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'game.marker')
    assert.deepEqual(fake.requests.at(-1).params.location, [1, 2, 3])
    // v0.7.1：obelisk 方尖碑参数透传（不再用 column plain 冒充）
    await tools.find((t) => t.name === 'blender_prop').execute(
      { kind: 'obelisk', height: 13, base_width: 1.7, location: [0, -42, 0] }, {})
    assert.equal(fake.requests.at(-1).params.kind, 'obelisk')
    assert.equal(fake.requests.at(-1).params.base_width, 1.7)
    assert.deepEqual(fake.requests.at(-1).params.location, [0, -42, 0])
    await tools.find((t) => t.name === 'blender_marker').execute({ action: 'clear' }, {})
    assert.equal(fake.requests.at(-1).params.action, 'clear')
    // v0.7.1：marker 说明须告知 center_distance 与大半径（joined 包围盒坑）
    const marker = tools.find((t) => t.name === 'blender_marker')
    assert.ok(marker.description.includes('center_distance'))
    assert.ok(marker.description.includes('radius=22'))
  } finally {
    await fake.close()
  }
})

test('成品工序工具与回导验证参数透传到桥', async () => {
  const fake = await fakeBlender((request, socket) => reply(socket, {
    id: request.id, ok: true, result: { cmd: request.cmd },
  }))
  const { tools } = buildTools({ port: fake.port, outputDir: mkdtempSync(join(tmpdir(), 'dsh-blender-')), timeoutMs: 5000 })
  try {
    await tools.find((t) => t.name === 'blender_mesh_qa').execute({ names: ['Drone'], triangle_budget: 2500 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'mesh.qa')
    assert.equal(fake.requests.at(-1).params.triangle_budget, 2500)
    await tools.find((t) => t.name === 'blender_decimate').execute({ name: 'Drone', target_triangles: 2500 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'mesh.decimate')
    assert.equal(fake.requests.at(-1).params.target_triangles, 2500)
    await tools.find((t) => t.name === 'blender_decimate').execute({ name: 'Panel', mode: 'planar', angle_limit: 5 }, {})
    assert.equal(fake.requests.at(-1).params.mode, 'planar')
    assert.equal(fake.requests.at(-1).params.angle_limit, 5)
    await tools.find((t) => t.name === 'blender_uv_unwrap').execute({ name: 'Drone', method: 'smart', angle_limit: 66, island_margin: 0.003 }, {})
    assert.equal(fake.requests.at(-1).cmd, 'mesh.uv_unwrap')
    assert.equal(fake.requests.at(-1).params.method, 'smart')
    await tools.find((t) => t.name === 'blender_assemble').execute({ action: 'align', name: 'Duct_L', target: 'Body', mode: 'on_top', axes: 'xz' }, {})
    assert.equal(fake.requests.at(-1).cmd, 'object.assemble')
    assert.equal(fake.requests.at(-1).params.mode, 'on_top')
    await tools.find((t) => t.name === 'blender_assemble').execute(
      { action: 'align', name: 'Rotor_L', target: 'Duct_L', mode: 'center', axes: 'yz', align_by: 'origin', offset: [0.55, 0, 0.05] }, {})
    assert.equal(fake.requests.at(-1).cmd, 'object.assemble')
    assert.equal(fake.requests.at(-1).params.align_by, 'origin')
    assert.equal(fake.requests.at(-1).params.axes, 'yz')
    assert.deepEqual(fake.requests.at(-1).params.offset, [0.55, 0, 0.05])
    const assemble = tools.find((t) => t.name === 'blender_assemble')
    assert.ok(assemble.parameters.properties.align_by.enum.includes('origin'))
    assert.match(assemble.parameters.properties.offset.description, /all axes/)
    await tools.find((t) => t.name === 'blender_assemble').execute({ action: 'pivot', name: 'Drone', mode: 'bottom_center' }, {})
    assert.equal(fake.requests.at(-1).params.action, 'pivot')
    await tools.find((t) => t.name === 'blender_export').execute({ preset: 'godot', verify_roundtrip: true }, {})
    assert.equal(fake.requests.at(-1).cmd, 'export.file')
    assert.equal(fake.requests.at(-1).params.verify_roundtrip, true)
    const decimate = tools.find((t) => t.name === 'blender_decimate')
    assert.deepEqual(decimate.parameters.required, ['name'])
    assert.ok(decimate.parameters.properties.mode.enum.includes('planar'))
  } finally {
    await fake.close()
  }
})
