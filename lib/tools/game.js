/**
 * 游戏场景工具：地形、散布、低多边形资产、氛围。
 * 配合 blender_export preset=godot/unity/unreal 导出到引擎。
 */
import { defineTool, renderJSON } from '../toolkit.js'
import { call } from './shared.js'

const OUTPUT = { schema: { type: 'object', additionalProperties: true }, render: renderJSON }
const LONG = (runtime) => ({ timeoutMs: Math.max(runtime.get('timeoutMs'), 300000) })

/** 创建游戏场景类工具。 */
export function createGameTools(runtime) {
  return [
    defineTool({
      name: 'blender_terrain',
      description:
        'Generate low-poly game terrain: subdivided plane with seeded value-noise displacement, flattened center ' +
        'for a village, flat-shaded, optionally colored by height (sand/grass/rock/snow). ' +
        'Typical: size=60, resolution=48, height=4, flat_radius=13, seed=7. Goes into the Terrain collection. ' +
        'Build terrain FIRST, then scatter with align_ground so trees/rocks sit on it.',
      parameters: {
        size: { type: 'number', description: 'Terrain edge length in meters (default 60).' },
        resolution: { type: 'integer', description: 'Grid resolution per side, 4-256 (default 48). Higher = smoother, more polys.' },
        height: { type: 'number', description: 'Hill amplitude in meters (default 4; 0 = flat).' },
        flat_radius: { type: 'number', description: 'Flattened center radius for buildings (default 22% of size).' },
        seed: { type: 'integer', description: 'Random seed, reproducible (default 1).' },
        color_by_height: { type: 'boolean', description: 'Color faces by height bands (default true).' },
        color: { type: 'string', description: 'Single hex color when color_by_height=false.' },
        name: { type: 'string', description: 'Object name (default Terrain).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.terrain', args, exec, LONG(runtime))
      },
    }),

    defineTool({
      name: 'blender_prop',
      description:
        'Parametric low-poly game asset generator, one joined object per call, auto-filed into collections ' +
        '(Buildings/Props/Vegetation/Terrain). kind=tree (style pine|round, trunk_height, crown_radius, color), ' +
        'rock (radius, seed — randomly deformed ico sphere), house (width/depth/wall_height/roof_height, ' +
        'wall_color/roof_color/door_color/window_color; door+windows on the -Y front), ' +
        'lamp (height, glowing bulb + point light unless light=false), fence (length, posts), ' +
        'road (points [[x,y,z],...] polyline, width). Common: location [x,y,z], rotation_z degrees, scale, seed, name. ' +
        'Example village house: kind=house location=[6,4,0] rotation_z=20 wall_color=#f2e3c6 roof_color=#a34a38.',
      parameters: {
        kind: { type: 'string', required: true, enum: ['tree', 'rock', 'house', 'lamp', 'fence', 'road'], description: 'Asset kind.' },
        location: { type: 'array', items: { type: 'number' }, description: '[x,y,z] in meters (default origin).' },
        rotation_z: { type: 'number', description: 'Yaw in degrees.' },
        scale: { type: 'number', description: 'Uniform scale (default 1).' },
        seed: { type: 'integer', description: 'Random seed for rock deformation (default 1).' },
        name: { type: 'string', description: 'Object name.' },
        style: { type: 'string', enum: ['pine', 'round'], description: 'Tree style (default pine).' },
        trunk_height: { type: 'number', description: 'Tree trunk height m (default 1.2).' },
        crown_radius: { type: 'number', description: 'Tree crown radius m (default 1.1).' },
        radius: { type: 'number', description: 'Rock radius m (default 0.8).' },
        width: { type: 'number', description: 'House width / road width m.' },
        depth: { type: 'number', description: 'House depth m (default 4).' },
        wall_height: { type: 'number', description: 'House wall height m (default 2.8).' },
        roof_height: { type: 'number', description: 'House roof height m (default 1.8).' },
        height: { type: 'number', description: 'Lamp height m (default 3.2).' },
        length: { type: 'number', description: 'Fence length m (default 6).' },
        posts: { type: 'integer', description: 'Fence post count (default length/1.5+1).' },
        points: { type: 'array', items: { type: 'array', items: { type: 'number' } }, description: 'Road polyline points [[x,y,z],...].' },
        color: { type: 'string', description: 'Main hex color (tree leaves / rock / fence / road).' },
        trunk_color: { type: 'string', description: 'Tree trunk hex color.' },
        wall_color: { type: 'string', description: 'House wall hex color.' },
        roof_color: { type: 'string', description: 'House roof hex color.' },
        door_color: { type: 'string', description: 'House door hex color.' },
        window_color: { type: 'string', description: 'House window hex color.' },
        light: { type: 'boolean', description: 'Lamp: add a point light (default true).' },
        light_energy: { type: 'number', description: 'Lamp point-light energy (default 30).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.prop', args, exec, LONG(runtime))
      },
    }),

    defineTool({
      name: 'blender_scatter',
      description:
        'Scatter N copies of a source object over a disc (area_radius) or rectangle (area_size=[w,d]) with a ' +
        'reproducible seed, random yaw and scale_range, avoid_radius to keep the village center/road clear, ' +
        'align_ground raycasts onto terrain (build terrain first). linked=true (default) shares the mesh — ' +
        'memory-cheap and engine-instancing friendly; linked=false makes unique copies. ' +
        'Typical forest: source=Tree count=120 area_radius=28 avoid_radius=13 seed=3.',
      parameters: {
        source: { type: 'string', required: true, description: 'Source object name to copy.' },
        count: { type: 'integer', description: 'How many copies, 1-2000 (default 50).' },
        center: { type: 'array', items: { type: 'number' }, description: 'Area center [x,y,z] (default origin).' },
        area_radius: { type: 'number', description: 'Disc radius m (default 25).' },
        area_size: { type: 'array', items: { type: 'number' }, description: 'Rectangle [width,depth] instead of disc.' },
        avoid_radius: { type: 'number', description: 'Keep this radius around center clear (default 0).' },
        seed: { type: 'integer', description: 'Random seed (default 1).' },
        scale_range: { type: 'array', items: { type: 'number' }, description: '[min,max] random scale (default [0.8,1.3]).' },
        linked: { type: 'boolean', description: 'Share mesh data (default true).' },
        align_ground: { type: 'boolean', description: 'Raycast onto terrain (default true).' },
        collection: { type: 'string', description: 'Target collection (default Vegetation).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.scatter', args, exec, LONG(runtime))
      },
    }),

    defineTool({
      name: 'blender_atmosphere',
      description:
        'One-call scene atmosphere preset: sun light (angle/color/energy) + world background + volumetric fog. ' +
        'preset=day|sunset|night|overcast; optional sun_azimuth/sun_elevation degrees, sun_energy, fog=false to disable. ' +
        'Affects Blender preview/render; re-create sky/fog inside the game engine after export.',
      parameters: {
        preset: { type: 'string', enum: ['day', 'sunset', 'night', 'overcast'], description: 'Atmosphere preset (default day).' },
        sun_azimuth: { type: 'number', description: 'Sun azimuth degrees (default 35).' },
        sun_elevation: { type: 'number', description: 'Sun elevation degrees (preset default).' },
        sun_energy: { type: 'number', description: 'Sun energy override.' },
        fog: { type: 'boolean', description: 'false disables fog.' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.atmosphere', args, exec, LONG(runtime))
      },
    }),
  ]
}
