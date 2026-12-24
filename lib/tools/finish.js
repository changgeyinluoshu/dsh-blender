/**
 * 成品工序：网格体检、减面、UV 展开、装配对齐——粗模到可导出成品的后半程。
 */
import { defineTool, renderJSON } from '../toolkit.js'
import { call } from './shared.js'

const OUTPUT = { schema: { type: 'object', additionalProperties: true }, render: renderJSON }

/** 创建成品工序类工具。 */
export function createFinishTools(runtime) {
  return [
    defineTool({
      name: 'blender_mesh_qa',
      description:
        'Mesh health check before delivery: triangle count, non-manifold/boundary/wire edges, loose vertices, ' +
        'zero-area faces, inconsistent normals, n-gons, bounding-box dimensions, materials and UV layers, ' +
        'with a Chinese issue list and fix suggestions per object. Defaults to selected meshes, else all meshes. ' +
        'Pass triangle_budget to check the total against a poly budget (e.g. 2500 for a mobile prop). ' +
        'Run this after assembly and again after decimation, before UV/export.',
      parameters: {
        names: { type: 'array', items: { type: 'string' }, description: 'Objects to check (default: selection, else all meshes).' },
        name: { type: 'string', description: 'Single object (alias for names with one entry).' },
        triangle_budget: { type: 'integer', description: 'Total triangle budget to check against.' },
        evaluated: { type: 'boolean', description: 'Count with modifiers applied (default true).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'mesh.qa', args, exec, { timeoutMs: Math.max(runtime.get('timeoutMs'), 120000) })
      },
    }),

    defineTool({
      name: 'blender_decimate',
      description:
        'Reduce polygon count to a target triangle budget (target_triangles, binary-searched on an evaluated copy) ' +
        'or by ratio (0.25 = keep 25%). Collapse decimation, triangulated by default, boundaries preserved unless ' +
        'dissolve_boundaries=true. Reports before/after triangles and reduction percent. ' +
        'Example: a 9664-triangle drone decimated to target_triangles=2500 keeps ~76% fewer triangles. ' +
        'Decimate AFTER assembly/QA and BEFORE final UV unwrap; re-run blender_mesh_qa afterwards.',
      parameters: {
        name: { type: 'string', required: true, description: 'Mesh object to decimate.' },
        target_triangles: { type: 'integer', description: 'Target triangle count (preferred over ratio).' },
        ratio: { type: 'number', description: 'Keep-ratio 0..1 when no target is given.' },
        mode: { type: 'string', enum: ['collapse', 'planar'], description: 'collapse (default, organic/general, target-driven) or planar (hard-surface/CAD/boolean results, angle-driven dissolve).' },
        angle_limit: { type: 'number', description: 'Planar mode dissolve angle in degrees (default 5).' },
        triangulate: { type: 'boolean', description: 'Triangulate while collapsing (default true).' },
        dissolve_boundaries: { type: 'boolean', description: 'Allow dissolving UV/material boundaries (default false: protect them).' },
        symmetry: { type: 'boolean', description: 'Keep symmetry while decimating.' },
        symmetry_axis: { type: 'string', enum: ['X', 'Y', 'Z'], description: 'Symmetry axis (default X).' },
        apply: { type: 'boolean', description: 'Bake into the mesh (default true); false leaves the modifier.' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'mesh.decimate', args, exec, { timeoutMs: Math.max(runtime.get('timeoutMs'), 180000) })
      },
    }),

    defineTool({
      name: 'blender_uv_unwrap',
      description:
        'Unwrap UVs: method=smart (Smart UV Project, angle_limit degrees + island_margin, good default for props), ' +
        'cube, cylinder or sphere projection. Creates the UV layer if missing and reports UV coverage (0..1) and island count. ' +
        'Coverage 0.5-0.85 is healthy. Unwrap AFTER decimation so islands match the final topology.',
      parameters: {
        name: { type: 'string', required: true, description: 'Mesh object to unwrap.' },
        method: { type: 'string', enum: ['smart', 'cube', 'cylinder', 'sphere'], description: 'Projection method (default smart).' },
        angle_limit: { type: 'number', description: 'Smart project angle limit in degrees (default 66).' },
        island_margin: { type: 'number', description: 'Gap between UV islands (default 0.003).' },
        cube_size: { type: 'number', description: 'Cube projection size (default 1).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'mesh.uv_unwrap', args, exec, { timeoutMs: Math.max(runtime.get('timeoutMs'), 120000) })
      },
    }),

    defineTool({
      name: 'blender_assemble',
      description:
        'Assembly helpers for fitting parts together: action=align aligns an object to a target by world bounding box ' +
        '(mode=center/min/max, or on_top to sit it on the target top face, axes limits which axes align, ' +
        'offset nudges on all three axes regardless of axes). For rotating parts (propeller blades, wheels) pass ' +
        'align_by="origin" so the object origin (rotation axis) aligns instead of the bbox center, which is ' +
        'off-axis for e.g. a 3-blade prop (~0.035m) and would wobble; ' +
        'action=snap_to_ground drops it onto z=floor_z (default 0) or onto a target; ' +
        'action=pivot moves the origin without moving geometry (mode=bottom_center for game props, center, top_center). ' +
        'Use during assembly (ducts onto a drone body, wheels under a chassis) and before export to fix pivots.',
      parameters: {
        action: { type: 'string', required: true, enum: ['align', 'snap_to_ground', 'pivot'], description: 'Assembly operation.' },
        name: { type: 'string', required: true, description: 'Object to move / re-pivot.' },
        target: { type: 'string', description: 'Target object for align / snap onto.' },
        mode: {
          type: 'string',
          enum: ['center', 'min', 'max', 'on_top', 'bottom_center', 'top_center', 'bottom_min'],
          description: 'Align mode (center/min/max/on_top) or pivot mode (bottom_center/center/top_center/bottom_min).',
        },
        axes: { type: 'string', description: 'Axes to align, e.g. "xz" (default "xyz"). Only limits alignment; offset still applies on every axis.' },
        align_by: {
          type: 'string',
          enum: ['bbox', 'origin'],
          description: 'Reference point on the moved object: bbox center/edges (default) or object origin. Use origin for rotating parts (blades, wheels) to avoid eccentricity.',
        },
        offset: { type: 'array', items: { type: 'number' }, description: 'Extra offset after aligning [x, y, z]; applied on all axes even those not in axes.' },
        floor_z: { type: 'number', description: 'Ground height for snap_to_ground (default 0).' },
      },
      output: OUTPUT,
      async execute(args, exec) {
        return call(runtime, 'object.assemble', args, exec)
      },
    }),
  ]
}
