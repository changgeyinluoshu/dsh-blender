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
        'kind=tree (style pine|round|willow, variant green|autumn|spring|snow, layers, trunk_height, crown_radius, ' +
        'jitter 0-1 foliage irregularity, branches, branch_levels; v0.9 leaf cards ON by default for pine/round/shrub: full branch skeleton (main->secondary->twigs) with alpha leaf-cluster cards at twig tips (broadleaf/needle procedural textures, packed into the .blend, embedded on GLB export), dark inner / light outer tiers, snow caps as white cards; leaf_density 0.4-1.8, leaf_cards=false falls back to v0.8 foliage blobs/pine skirts; ~1050 faces pine/round; willow is the exception: strand-ribbon curtain by default (~4600 faces, neater), explicit leaf_cards=true hangs willow leaf cards instead (~2050 faces); ' +
        'willow = big weeping willow for pond banks (~7-8m tall, ~9-10m crown, fountain/dome crown: branches arch up then spill over): short thick leaning trunk with low fork (lean toward -Y), drooping strand-ribbon curtain in layered clusters by default (outer curtain nearly to the ground, inner shorter falls, gaps between bundles) in silver-green tiers; leaf_cards=true switches the curtain to willow leaf cards, strand_count/strand_length, wind/wind_angle static wind-blown drift, sway=true adds Sway shape-key animation), ' +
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
        'Classical architecture set (origin bottom-center, front=-Y, stone palette, color overrides; ' +
        'goes into Architecture collection; cathedral recipe in docs/recipes.md): ' +
        'column (height=6, radius=0.45, style doric|ionic|corinthian|plain, fluted shaft), ' +
        'colonnade (count=8, spacing=3, height, entablature; arc_radius+arc_angle for a curved ' +
        'St Peter square style colonnade, arc center at +Y arc_radius), ' +
        'arch (triumphal arch width=7 height=8 depth=1.4, opening_width, spring_height, voussoirs+keystone), ' +
        'dome (radius=6, drum_height, dome_height, ribs=16, lantern+spire+cross, dome_color verdigris, ' +
        'glow drum windows; origin at drum base, sit it on a roof), ' +
        'pediment (triangular gable width=12, height, medallion), ' +
        'stairs (steps=6, width=10, step_height/step_depth or total height/depth; low end faces -Y), ' +
        'balustrade (length=10, height=1, balusters+finial posts), ' +
        'facade (width=24, height=14, floors=2, bays=5, pilasters, arched/rect windows, glow windows, ' +
        'central door; front=-Y), ' +
        'obelisk (square tapered shaft + pyramidion + stepped pedestal, height=12, base_width; ' +
        'use for piazza centerpieces, NOT column style=plain). ' +
        'Chinese garden set (v0.8, origin bottom-center, front=-Y; courtyard recipe in docs/recipes.md): ' +
        'pavilion (size=4.2, height=5.4, layers 1|2 double-eave, red columns, bench rails, upturned-eave tile roof, roof_color/column_color), ' +
        'chinese_roof (width=8 depth=5 height=2.2, style xieshan|wudian; sit on facade walls, overhang 0.8-1.2m), ' +
        'moon_gate (width=6 height=3.6 gate_radius=1.25, white wall + round opening + tile cap, wall_color), ' +
        'rockery (size=3 height=2.6 count=7, stacked noise rocks + moss tiers), ' +
        'lotus_pond (radius=4.5 lotus_count=6 leaf_count=26, reflective water disc + stone rim + notched leaves + layered lotus), ' +
        'stone_lantern (height=1.6, glowing core + point light), ' +
        'reed (count=14 height=1.5, pond-edge reeds with brown heads), ' +
        'shrub (radius=0.8, twigs + broadleaf cards + blossom dots; leaf_cards=false for blobs), ' +
        'bamboo_fence (length=8 height=1.7, dense bamboo poles + tie rails). ' +
        'Common: location, rotation_z degrees, scale, seed, name. Example: kind=house location=[6,4,0] rotation_z=20 seed=11.',
      parameters: {
        kind: { type: 'string', required: true, enum: ['tree', 'rock', 'house', 'lamp', 'fence', 'road', 'grass', 'flower', 'station_platform', 'train', 'track', 'neon_sign', 'tunnel_arch', 'column', 'colonnade', 'arch', 'dome', 'pediment', 'stairs', 'balustrade', 'facade', 'obelisk', 'pavilion', 'chinese_roof', 'moon_gate', 'rockery', 'lotus_pond', 'stone_lantern', 'reed', 'shrub', 'bamboo_fence'], description: 'Asset kind.' },
        location: { type: 'array', items: { type: 'number' }, description: '[x,y,z] in meters (default origin).' },
        rotation_z: { type: 'number', description: 'Yaw in degrees.' },
        scale: { type: 'number', description: 'Uniform scale (default 1).' },
        seed: { type: 'integer', description: 'Random seed for rock deformation (default 1).' },
        name: { type: 'string', description: 'Object name.' },
        style: { type: 'string', enum: ['pine', 'round', 'willow', 'doric', 'ionic', 'corinthian', 'plain', 'xieshan', 'wudian'], description: 'Tree style pine|round|willow (weeping willow); column order doric|ionic|corinthian|plain; chinese_roof xieshan|wudian.' },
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
        layers: { type: 'integer', description: 'Pine crown layers 3-7 (default random 4-5) / pavilion roof layers 1-2 (default 1).' },
        crown_height: { type: 'number', description: 'Pine crown total height m (default 3.2).' },
        jitter: { type: 'number', description: 'Tree foliage irregularity 0-1 (default 0.65; 0 = tidy geometric).' },
        branches: { type: 'integer', description: 'Tree visible branch count 0-8 (default 4; willow main branches 3-10, default 6).' },
        branch_levels: { type: 'integer', description: 'Tree branching levels 1-3 (default 1 = classic shape; 2 adds secondary twigs; willow always 3-level).' },
        strand_count: { type: 'integer', description: 'Willow drooping strand count 0-1200 (default 900; leaf cards hang along these strand curves).' },
        strand_length: { type: 'number', description: 'Willow strand length m (default crown_radius x1.45).' },
        lean: { type: 'number', description: 'Willow trunk lean -1..1 (default 0.5 toward -Y, overhanging the pond; negative leans back).' },
        wind: { type: 'number', description: 'Willow wind strength 0-1 (default 0.45; strands bend downwind in the static shape).' },
        wind_angle: { type: 'number', description: 'Willow wind direction degrees (default 25; 0 = blowing toward +X).' },
        sway: { type: 'boolean', description: 'Willow: add Sway shape key + 120-frame strand sway animation (default false).' },
        leaf_cards: { type: 'boolean', description: 'Tree/shrub leaf cards (default true since v0.9 for pine/round/shrub: branch skeleton + alpha leaf cards, distinct branches/leaves; willow defaults to false = old strand-ribbon curtain, set true for willow leaf cards); false = v0.8 foliage blobs/pine skirts/willow strand ribbons.' },
        leaf_density: { type: 'number', description: 'Leaf card density 0.4-1.8 (default 1; higher = fuller crown, more faces).' },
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
        size: { type: 'number', description: 'Neon sign text size m (default 1.1) / pavilion platform size m (default 4.2) / rockery footprint m (default 3).' },
        rings: { type: 'boolean', description: 'Tunnel emissive rings (default true).' },
        count: { type: 'integer', description: 'Colonnade column count 2-64 (default 8) / rockery rock count 3-20 (default 7).' },
        spacing: { type: 'number', description: 'Colonnade column spacing m (default 3).' },
        arc_radius: { type: 'number', description: 'Colonnade curved mode: arc radius m (0/omitted = straight). Arc center at +Y arc_radius.' },
        arc_angle: { type: 'number', description: 'Curved colonnade sweep degrees (default 90).' },
        opening_width: { type: 'number', description: 'Arch opening width m (default 46% of width).' },
        spring_height: { type: 'number', description: 'Arch spring line height m where the semicircle starts (default 52% of height).' },
        drum_height: { type: 'number', description: 'Dome drum (cylinder base) height m (default 52% of radius).' },
        dome_height: { type: 'number', description: 'Dome shell height above drum m (default 1.18x radius).' },
        dome_color: { type: 'string', description: 'Dome shell hex color (default verdigris #64857a).' },
        ribs: { type: 'integer', description: 'Dome rib count 0-32 (default 16; 0 = smooth shell).' },
        lantern: { type: 'boolean', description: 'Dome lantern + spire on top (default true).' },
        cross: { type: 'boolean', description: 'Dome lantern cross finial (default true).' },
        medallion: { type: 'boolean', description: 'Pediment center medallion disc (default true).' },
        steps: { type: 'integer', description: 'Stairs step count 1-60 (default 6).' },
        step_height: { type: 'number', description: 'Stairs rise per step m (default 0.18; total height param overrides).' },
        step_depth: { type: 'number', description: 'Stairs tread depth m (default 0.45; total depth param overrides).' },
        side_walls: { type: 'boolean', description: 'Stairs cheek walls on both sides (default false).' },
        floors: { type: 'integer', description: 'Facade floor count 1-8 (default 2).' },
        bays: { type: 'integer', description: 'Facade bay (window column) count 1-15 (default 5).' },
        window_style: { type: 'string', enum: ['arch', 'rect'], description: 'Facade window shape (default arch).' },
        door: { type: 'boolean', description: 'Facade central arched door (default true).' },
        base_width: { type: 'number', description: 'Obelisk shaft base width m (default ~13% of height).' },
        column_color: { type: 'string', description: 'Pavilion column hex color (default vermilion palette).' },
        wall_color: { type: 'string', description: 'Moon gate white-wall hex color.' },
        water_color: { type: 'string', description: 'Lotus pond water hex color (default deep teal).' },
        gate_radius: { type: 'number', description: 'Moon gate round opening radius m (default 1.25).' },
        lotus_count: { type: 'integer', description: 'Lotus pond flower count 0-40 (default 6).' },
        leaf_count: { type: 'integer', description: 'Lotus pond leaf count 0-120 (default 26).' },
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
      name: 'blender_marker',
      description:
        'Coordinate ruler / location marker for precise local fixes: action=place drops a glowing ' +
        'marker (ball + RGB XYZ axes with 1m ticks + coordinate label) at location and returns nearby ' +
        'objects within radius (name, distance to bounding box, center_distance to bbox center, location, dimensions) so the agent ' +
        'Props are joined single objects with huge bounding boxes: a small radius at a dome returns only the dome — use radius=22 to see surrounding parts. ' +
        'knows exactly what is at that point before editing. Use it when the user points at a spot ' +
        '("fix here") or a screenshot shows a defect you cannot name: place marker, read nearby, fix, ' +
        'then action=clear before rendering/exporting. action=list lists current markers.',
      parameters: {
        action: { type: 'string', enum: ['place', 'clear', 'list'], description: 'place (default) / clear all markers / list markers.' },
        location: { type: 'array', items: { type: 'number' }, description: '[x,y,z] marker position in meters.' },
        radius: { type: 'number', description: 'Nearby-object search radius m (default 5; use ~22 around big joined props like domes).' },
        label: { type: 'string', description: 'Marker label text (default the coordinates).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.marker', args, exec, LONG(runtime))
      },
    }),

    defineTool({
      name: 'blender_atmosphere',
      description:
        'One-call atmosphere: sun (low sunset = long shadows, soft shadow angle) + sky + fog + Standard color ' +
        'management (keeps low-poly palette saturated) + Eevee shadows/AO. ' +
        'preset=day|sunset|night|overcast|cyberpunk|bloom_dusk|morning_garden; morning_garden = warm low sun + teal-green shade + thin mist (Chinese courtyard dawn), god_rays=true enables true volumetric light shafts (very slow on Cycles CPU; prefer Eevee/GPU locally); cyberpunk = deep indigo + pink/cyan/violet neon ' +
        'point lights + purple fog (metro night), bloom_dusk = pink-orange dusk + rose fog. ' +
        'Optional sun_azimuth/sun_elevation degrees, sun_energy, exposure, fog=true preset fog / fog=false disable. ' +
        'Affects Blender preview/render; re-create sky/fog/neon inside the game engine after export.',
      parameters: {
        preset: { type: 'string', enum: ['day', 'sunset', 'night', 'overcast', 'cyberpunk', 'neon', 'bloom_dusk', 'morning_garden'], description: 'Atmosphere preset (default day; neon = cyberpunk alias).' },
        sun_azimuth: { type: 'number', description: 'Sun azimuth degrees (default 35).' },
        sun_elevation: { type: 'number', description: 'Sun elevation degrees (preset default).' },
        sun_energy: { type: 'number', description: 'Sun energy override.' },
        fog: { type: 'boolean', description: 'true = preset fog (default), false = no fog. Custom fog via bridge: fog={density:0.003,color:"#2a1445"} (object accepted by bridge; schema stays boolean for strict clients).' },
        exposure: { type: 'number', description: 'Exposure override (cyberpunk preset defaults +0.22).' },
        standard_color: { type: 'boolean', description: 'Set Standard view transform (default true).' },
        god_rays: { type: 'boolean', description: 'True volumetric god rays: dense volume + forward scattering. Very slow on Cycles CPU; use Eevee/GPU on a real machine (default false).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'game.atmosphere', args, exec, LONG(runtime))
      },
    }),
  ]
}
