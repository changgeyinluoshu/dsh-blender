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
        'Generate low-poly game terrain: multi-octave seeded noise, flattened village center, flat-shaded, ' +
        'vertex-color smooth transitions by height+slope (sand/grass/rock/snow, no hard bands). shape=island for a round island. ' +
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
        shape: { type: 'string', enum: ['square', 'island'], description: 'square (edge faded) or island (round, edges sink).' },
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
        'Parametric low-poly game asset generator, one joined object per call, auto-filed into collections. ' +
        'Seed drives palette + shape jitter, so vary seed per house/tree for a hand-placed feel. ' +
        'kind=tree (style pine|round, variant green|autumn|spring|snow, layers, trunk_height, crown_radius), ' +
        'rock (radius, bury), house (width/depth/wall_height/roof_height; foundation, eaves, ridge, chimney, ' +
        'framed windows with sills/shutters, door steps, awning; colors random from palette unless given; front=-Y), ' +
        'lamp (height, arm, shade+glowing bulb+point light), fence (length, posts, capped), ' +
        'road (points polyline, width; shoulders, wheel tracks, edge stones), ' +
        'grass (tuft, blades) and flower (stem+petals, glow=true for emissive cyberpunk petals) — scatter hundreds as a detail layer. ' +
        'Cyberpunk metro set (long axis = X, station front faces -Y, train nose +X): ' +
        'track (length, gauge=1.435, ballast/sleepers/steel rails, rail top z=0.42), ' +
        'train (cars, car_length=18, width 2.8 height 3.8, glowing window band, doors, bogies, pantograph, ' +
        'accent_color stripe, sign_text destination; origin at rail top, place z=0.42 on default track), ' +
        'station_platform (length=60, depth=6, height=1.47, screen doors, columns, canopy light strips, ' +
        'ad lightboxes, hanging sign_text e.g. "花海站 BLOOMLINE", benches; place y=1.6+depth/2 beside track), ' +
        'neon_sign (text, color, size, backing board + point light), ' +
        'tunnel_arch (length, radius=7, emissive rings; center y≈2 to cover track+platform). ' +
        'Common: location, rotation_z degrees, scale, seed, name. Example: kind=house location=[6,4,0] rotation_z=20 seed=11.',
      parameters: {
        kind: { type: 'string', required: true, enum: ['tree', 'rock', 'house', 'lamp', 'fence', 'road', 'grass', 'flower', 'station_platform', 'train', 'track', 'neon_sign', 'tunnel_arch'], description: 'Asset kind.' },
        location: { type: 'array', items: { type: 'number' }, description: '[x,y,z] in meters (default origin).' },
        rotation_z: { type: 'number', description: 'Yaw in degrees.' },
        scale: { type: 'number', description: 'Uniform scale (default 1).' },
        seed: { type: 'integer', description: 'Random seed for rock deformation (default 1).' },
        name: { type: 'string', description: 'Object name.' },
        style: { type: 'string', enum: ['pine', 'round'], description: 'Tree style (default pine).' },
        trunk_height: { type: 'number', description: 'Tree trunk height m (default 1.2).' },
        crown_radius: { type: 'number', description: 'Tree crown radius m (default 1.1).' },
        radius: { type: 'number', description: 'Rock radius (default 0.8) / tunnel arch radius m (default 7).' },
        width: { type: 'number', description: 'House width / road width m.' },
        depth: { type: 'number', description: 'House depth (default 4) / station platform depth m (default 6).' },
        wall_height: { type: 'number', description: 'House wall height m (default 2.8).' },
        roof_height: { type: 'number', description: 'House roof height m (default 1.8).' },
        height: { type: 'number', description: 'Lamp height (default 3.2) / platform surface height m (default 1.47).' },
        length: { type: 'number', description: 'Fence (default 6) / track (80) / platform (60) / tunnel length m (70).' },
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
        variant: { type: 'string', enum: ['green', 'autumn', 'spring', 'snow'], description: 'Tree foliage variant (default green).' },
        layers: { type: 'integer', description: 'Pine crown layers 3-7 (default random 4-5).' },
        crown_height: { type: 'number', description: 'Pine crown total height m (default 3.2).' },
        details: { type: 'boolean', description: 'House detail parts: chimney/frames/steps (default true).' },
        awning: { type: 'boolean', description: 'House door awning (default random by seed).' },
        trim_color: { type: 'string', description: 'House trim/frame hex color (default white).' },
        bury: { type: 'number', description: 'Rock buried fraction 0-0.8 (default 0.35).' },
        blades: { type: 'integer', description: 'Grass tuft blade count (default 7).' },
        arm: { type: 'number', description: 'Lamp arm length m (default 0.7; 0 = straight).' },
        edge_stones: { type: 'boolean', description: 'Road edge stones (default true).' },
        glow: { type: 'boolean', description: 'Flower: emissive petals for a glowing flower sea (default false).' },
        glow_strength: { type: 'number', description: 'Flower/neon emission strength (flower default 1.4, neon 3.5).' },
        text: { type: 'string', description: 'Neon sign text (default BLOOMLINE).' },
        sign_text: { type: 'string', description: 'Station hanging sign / train destination text.' },
        sign_color: { type: 'string', description: 'Station sign glow hex color (default accent_color).' },
        accent_color: { type: 'string', description: 'Metro accent hex: train stripe / station neon / tunnel rings (default #ff4fa3).' },
        cars: { type: 'integer', description: 'Train car count 1-8 (default 3).' },
        car_length: { type: 'number', description: 'Train single car length m (default 18).' },
        gauge: { type: 'number', description: 'Track gauge m (default 1.435).' },
        screen_doors: { type: 'boolean', description: 'Station platform screen doors (default true).' },
        canopy: { type: 'boolean', description: 'Station canopy + light strips (default true).' },
        columns: { type: 'boolean', description: 'Station columns (default true).' },
        ad_boxes: { type: 'integer', description: 'Station ad lightbox count (default 6).' },
        ballast: { type: 'boolean', description: 'Track ballast bed + stones (default true).' },
        sleepers: { type: 'boolean', description: 'Track sleepers/ties (default true).' },
        third_rail: { type: 'boolean', description: 'Track third rail (default false).' },
        pantograph: { type: 'boolean', description: 'Train pantograph (default true).' },
        backing: { type: 'boolean', description: 'Neon sign backing board + frame (default true).' },
        size: { type: 'number', description: 'Neon sign text size m (default 1.1).' },
        rings: { type: 'boolean', description: 'Tunnel emissive rings (default true).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.prop', args, exec, LONG(runtime))
      },
    }),

    defineTool({
      name: 'blender_scatter',
      description:
        'Scatter N copies over a disc (area_radius) or rectangle (area_size=[w,d]), reproducible seed, random yaw, ' +
        'scale_range, tilt and per-copy palette recolor (vary_color) so copies do not look cloned; avoid_radius keeps center clear, ' +
        'align_ground raycasts onto terrain (build terrain first). linked=true (default) shares the mesh — ' +
        'memory-cheap and engine-instancing friendly; linked=false makes unique copies. ' +
        'Typical forest: source=Tree count=120 area_radius=28 avoid_radius=13 seed=3. ' +
        'Flower sea: source=GlowFlower count=1200 area_size=[70,6] align_ground=false (800-1500 dense enough; >2000 slows viewport).',
      parameters: {
        source: { type: 'string', required: true, description: 'Source object name to copy.' },
        count: { type: 'integer', description: 'How many copies, 1-5000 (default 50).' },
        center: { type: 'array', items: { type: 'number' }, description: 'Area center [x,y,z] (default origin).' },
        area_radius: { type: 'number', description: 'Disc radius m (default 25).' },
        area_size: { type: 'array', items: { type: 'number' }, description: 'Rectangle [width,depth] instead of disc.' },
        avoid_radius: { type: 'number', description: 'Keep this radius around center clear (default 0).' },
        seed: { type: 'integer', description: 'Random seed (default 1).' },
        scale_range: { type: 'array', items: { type: 'number' }, description: '[min,max] random scale (default [0.7,1.45]).' },
        linked: { type: 'boolean', description: 'Share mesh data (default true).' },
        align_ground: { type: 'boolean', description: 'Raycast onto terrain (default true).' },
        collection: { type: 'string', description: 'Target collection (default Vegetation).' },
        tilt: { type: 'number', description: 'Max random tilt radians (default 0.05).' },
        vary_color: { type: 'boolean', description: 'Recolor each copy from palette (default true).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.scatter', args, exec, LONG(runtime))
      },
    }),

    defineTool({
      name: 'blender_atmosphere',
      description:
        'One-call atmosphere: sun (low sunset = long shadows, soft shadow angle) + sky + fog + Standard color ' +
        'management (keeps low-poly palette saturated) + Eevee shadows/AO. ' +
        'preset=day|sunset|night|overcast|cyberpunk|bloom_dusk; cyberpunk = deep indigo + pink/cyan/violet neon ' +
        'point lights + purple fog (metro night), bloom_dusk = pink-orange dusk + rose fog. ' +
        'Optional sun_azimuth/sun_elevation degrees, sun_energy, exposure, fog=true preset fog / fog=false disable. ' +
        'Affects Blender preview/render; re-create sky/fog/neon inside the game engine after export.',
      parameters: {
        preset: { type: 'string', enum: ['day', 'sunset', 'night', 'overcast', 'cyberpunk', 'neon', 'bloom_dusk'], description: 'Atmosphere preset (default day; neon = cyberpunk alias).' },
        sun_azimuth: { type: 'number', description: 'Sun azimuth degrees (default 35).' },
        sun_elevation: { type: 'number', description: 'Sun elevation degrees (preset default).' },
        sun_energy: { type: 'number', description: 'Sun energy override.' },
        fog: { type: 'boolean', description: 'true = preset fog (default), false = no fog. Custom fog via bridge: fog={density:0.003,color:"#2a1445"} (object accepted by bridge; schema stays boolean for strict clients).' },
        exposure: { type: 'number', description: 'Exposure override (cyberpunk preset defaults +0.22).' },
        standard_color: { type: 'boolean', description: 'Set Standard view transform (default true).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.atmosphere', args, exec, LONG(runtime))
      },
    }),
  ]
}
