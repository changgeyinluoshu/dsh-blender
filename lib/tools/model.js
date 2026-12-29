/**
 * 精细建模工具：曲线管线、车削旋转体、文字、阵列（径向/镜像/路径）、批量执行。
 * 这是「一句话建精细模型」的主力：基本体拼不出花瓶、把手、花瓣和栏杆。
 */
import { defineTool, renderJSON } from '../toolkit.js'
import { call } from './shared.js'

const OUTPUT = { schema: { type: 'object', additionalProperties: true }, render: renderJSON }
const VEC3 = { type: 'array', items: { type: 'number' }, description: 'XYZ 三元组' }
const POINTS = {
  type: 'array',
  items: { type: 'array', items: { type: 'number' } },
  description: 'Control points as [[x, y, z], ...] in metres (world space).',
}

/** 创建精细建模类工具。 */
export function createModelTools(runtime) {
  return [
    defineTool({
      name: 'blender_create_curve',
      description:
        'Create a Bezier curve through control points, optionally with a round bevel section so it becomes a tube. ' +
        'This is how you model handles, pipes, cables, stems, rails and trim that primitives cannot: ' +
        'give points like [[0,0,0],[0.3,0,0.25],[0.6,0,0]] and radius=0.02 for a mug handle. ' +
        'closed=true joins the ends (wreath, frame). handle_type=VECTOR makes straight segments (polylines). ' +
        'convert_to_mesh=true bakes it into a mesh for booleans/exports.',
      parameters: {
        points: { ...POINTS, required: true },
        radius: { type: 'number', description: 'Tube radius in metres (bevel depth). 0/omitted = hairline curve.' },
        closed: { type: 'boolean', description: 'Join last point back to first.' },
        handle_type: { type: 'string', enum: ['AUTO', 'VECTOR', 'ALIGNED', 'FREE'], description: 'AUTO (default) smooths; VECTOR = straight segments.' },
        resolution: { type: 'integer', description: 'Curve smoothness per segment (default 12).' },
        bevel_resolution: { type: 'integer', description: 'Roundness of the tube section (default 4).' },
        extrude: { type: 'number', description: 'Extrude depth for flat ribbon-like curves.' },
        fill_caps: { type: 'boolean', description: 'Cap tube ends (default true when radius > 0).' },
        bevel_object: { type: 'string', description: 'Name of a curve object used as the cross-section shape instead of a circle.' },
        taper_object: { type: 'string', description: 'Name of a curve object controlling taper along the length.' },
        name: { type: 'string', description: 'Object name.' },
        location: { ...VEC3, description: 'Object origin offset (points are local when given).' },
        collection: { type: 'string', description: 'Target collection (created when missing).' },
        convert_to_mesh: { type: 'boolean', description: 'Convert the result to a mesh object.' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'model.curve', args, exec)
      },
    }),

    defineTool({
      name: 'blender_lathe',
      description:
        'Lathe (revolve) a profile around the Z axis to make rotationally symmetric solids: vases, cups, bowls, ' +
        'lampshades, table legs, chess pieces. profile is [[radius, height], ...] from bottom to top, e.g. a vase: ' +
        '[[0,0],[0.14,0],[0.19,0.18],[0.11,0.42],[0.13,0.52]]. For a hollow vessel, run the profile up the outside, ' +
        'fold over the rim and back down the inside. angle<360 makes a sector; rise>0 lifts each revolution (helix/spring).',
      parameters: {
        profile: {
          type: 'array',
          items: { type: 'array', items: { type: 'number' } },
          required: true,
          description: 'Profile points [[radius, height], ...] in metres, bottom to top.',
        },
        segments: { type: 'integer', description: 'Radial segments (default 48; 64+ for hero pieces).' },
        angle: { type: 'number', description: 'Revolve angle in degrees (default 360).' },
        rise: { type: 'number', description: 'Height gained per full revolution (helix).' },
        smooth: { type: 'boolean', description: 'Smooth shading (default true).' },
        name: { type: 'string', description: 'Object name.' },
        location: { ...VEC3, description: 'World location of the lathe axis base.' },
        collection: { type: 'string', description: 'Target collection (created when missing).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'model.lathe', args, exec)
      },
    }),

    defineTool({
      name: 'blender_create_text',
      description:
        'Create a 3D text object (signage, lettering, titles). extrude gives it thickness, bevel_depth rounds the edges. ' +
        'Text lies in the XY plane facing +Z; rotate [90,0,0] to stand it upright facing -Y like a shop sign.',
      parameters: {
        body: { type: 'string', required: true, description: 'The text to display.' },
        size: { type: 'number', description: 'Font size in metres (default 1).' },
        extrude: { type: 'number', description: 'Thickness (default 0 = flat).' },
        bevel_depth: { type: 'number', description: 'Edge bevel depth.' },
        align_x: { type: 'string', enum: ['LEFT', 'CENTER', 'RIGHT'], description: 'Horizontal alignment (default CENTER).' },
        location: { ...VEC3, description: 'World location.' },
        rotation: { ...VEC3, description: 'Rotation in DEGREES [x, y, z].' },
        name: { type: 'string', description: 'Object name.' },
        collection: { type: 'string', description: 'Target collection (created when missing).' },
        convert_to_mesh: { type: 'boolean', description: 'Convert to mesh (needed for some booleans/exports).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'model.text', args, exec)
      },
    }),

    defineTool({
      name: 'blender_array',
      description:
        'Repeat an object in a pattern in one call. mode=radial: count copies around a centre axis (petals, spokes, ' +
        'chair legs, bulbs in a ring). mode=mirror: one mirrored copy across a plane (left/right symmetric parts). ' +
        'mode=path: count copies evenly along a polyline (fence posts, street lamps, stair treads); align=true faces ' +
        'copies along the path. The original stays in place; copies are named with prefix.',
      parameters: {
        mode: { type: 'string', required: true, enum: ['radial', 'mirror', 'path'], description: 'Array pattern.' },
        name: { type: 'string', required: true, description: 'Source object to repeat.' },
        count: { type: 'integer', description: 'Total copies including the original (radial/path).' },
        center: { ...VEC3, description: 'Radial centre (default: source location). Offset the source from the centre first for a ring.' },
        axis: { type: 'string', enum: ['X', 'Y', 'Z'], description: 'Radial/mirror axis (default Z for radial, X for mirror).' },
        angle: { type: 'number', description: 'Radial spread in degrees (default 360 = full ring).' },
        rotate_copies: { type: 'boolean', description: 'Radial: rotate each copy to face outward (default true).' },
        position: { type: 'number', description: 'Mirror plane coordinate along the axis (default 0).' },
        new_name: { type: 'string', description: 'Mirror copy name.' },
        points: { ...POINTS, description: 'Path polyline [[x,y,z],...] for mode=path.' },
        align: { type: 'boolean', description: 'Path: orient copies along the path tangent.' },
        linked: { type: 'boolean', description: 'Share mesh data between copies.' },
        prefix: { type: 'string', description: 'Name prefix for copies.' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        const { mode, ...params } = args
        const cmd = { radial: 'model.array_radial', mirror: 'model.mirror_copy', path: 'model.array_path' }[mode]
        return call(runtime, cmd, params, exec)
      },
    }),

    defineTool({
      name: 'blender_batch',
      description:
        'Execute many bridge commands in ONE call, in order — the way to build a detailed model without dozens of ' +
        'round-trips. steps is [{cmd, params}, ...] using bridge command names: object.create, model.lathe, ' +
        'model.curve, model.array_radial, mesh.edit, modifier.manage, boolean.op, material.create, material.assign, ' +
        'object.transform, object.duplicate, object.ops, render.image, export.file, python.exec, etc. ' +
        'Plan the whole part list first (see docs/recipes.md in the repo), then send it as one batch. ' +
        'Atomic by default (atomic=true): the whole batch is ONE undo step — if any step fails, everything rolls back ' +
        'to before the batch, no half-built scene; the reply carries scene_diff (added/removed/modified object names). ' +
        'Atomic batches refuse save/export steps (rollback cannot unwrite files) — call those separately after the batch, ' +
        'or pass atomic=false for the old keep-earlier-steps behavior. Stops at the first error by default.',
      parameters: {
        steps: {
          type: 'array',
          required: true,
          items: {
            type: 'object',
            properties: {
              cmd: { type: 'string', description: 'Bridge command name, e.g. "object.create".' },
              params: { type: 'object', description: 'Command parameters (same fields as the matching blender_* tool).' },
            },
            required: ['cmd'],
          },
          description: 'Ordered steps, max 200.',
        },
        stop_on_error: { type: 'boolean', description: 'Stop at first failing step (default true).' },
        atomic: { type: 'boolean', description: 'Transactional batch (default true): one undo step, auto-rollback on any failure, scene_diff in reply; save/export steps are refused. false = old behavior, earlier steps stay.' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'batch.execute', args, exec, {
          timeoutMs: Math.max(runtime.get('timeoutMs'), 600000),
        })
      },
    }),
  ]
}
