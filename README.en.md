# dsh-blender-studio

> Let DeepSeek Harness (DSH) agents **model in Blender**: primitives, mesh edits, modifiers, booleans, materials, game scenes, classical architecture, renders and exports — straight from the chat. Also exposed over MCP for other agents (WorkBuddy, Claude Desktop, Cursor, VS Code…).

[中文说明](README.md) · [Changelog](CHANGELOG.md)

![A table built and rendered by the agent](docs/e2e-table.png)

## What you get

Ask DSH: *"build a table in Blender, four legs, wood colour, render it for me"* and the agent will use `blender_*` tools to create geometry, cut a hole with a boolean, bevel edges, assign a material, render a preview (which it can inspect with `read_image`) and export GLB/FBX/OBJ/STL/USD.

Beyond single objects, one sentence builds whole low-poly scenes: terrain, houses, roads, scattered trees (pine/round/big weeping willow (~8m tall, ~10m crown, fountain/dome crown over a short thick low-forked trunk); v0.10 tree reshape (pine non-linear crown profile with missing-whorl gaps, round low-forked multi-lobe crown) with leaf cards on by default for pine/round/shrub — full branch skeleton with alpha leaf-cluster cards (procedural broadleaf/needle textures packed into the .blend and embedded on GLB export, leaf_density, leaf_cards=false for the old foliage blobs); the willow keeps its old strand-ribbon curtain by default (neater; explicit leaf_cards=true hangs willow leaf cards instead), drooping in layered silver-green clusters (outer curtain nearly to the ground, gaps between bundles), wind-blown drift and optional sway animation, three-tone foliage, per-seed silhouettes), a flower-sea metro station, or a St. Peter's-style cathedral assembled from classical parts (columns, curved colonnades, arches, dome with lantern, pediment, stairs, balustrade, arched facade, obelisk), or a Chinese courtyard (double-eave pavilion, moon gate, rockery, lotus pond, stone lanterns, reeds, shrubs, bamboo fence, morning-garden atmosphere with optional volumetric god rays). `blender_marker` drops a glowing coordinate ruler into the scene and reports nearby objects, so "fix that corner" becomes a precise instruction. Recipes live in [docs/recipes.md](docs/recipes.md); the bundled 3D-art Skill (`skill/SKILL.md`) teaches agents the modelling workflow: task routing with a Production Brief template (break the job down before touching tools), rough→refine staging, a reference-image analysis template and visual acceptance checklist (align the camera first, at most three compare rounds), lowpoly/stylized style parameter tables, size tables and poly budgets, the finishing pipeline (QA → decimate → UV → roundtrip-verified export), observe/act closed-loop verification (report done only after re-observing real state), per-engine export/LOD/collision/UV specs for Godot/Unity/Unreal with manual steps explicitly marked, and a long-run iteration protocol with staged acceptance gates (single frame → multi-view/short clip → low-res preview → final render, test-frame render-time estimation, stage freezing, circuit breaker, human checkpoints).

No cloud service, no npm dependencies, no Python packages: the DSH side is plain ESM JavaScript, the Blender side is a standard-library-only add-on.

## Install

```bash
git clone https://github.com/changgeyinluoshu/dsh-blender.git
cd dsh-blender-studio
./install.ps1          # Windows
./install.sh           # macOS / Linux
```

The installer is idempotent and reversible: it links the repository into `<Profile>/node_modules/dsh-blender-studio`, writes a managed block into `<Profile>/cordis.patch.yml` (with a backup), and copies the Blender add-on into Blender's user add-on folder (`-SkipAddon` / `SKIP_ADDON=1` to skip).

Alternative: `dsh plugin add github:changgeyinluoshu/dsh-blender` — the package ships its own bundle patch.

### Blender side

Enable **DSH Blender Bridge** in `Edit > Preferences > Add-ons` (Blender 4.2+: `Extensions`). It starts listening on `127.0.0.1:9880` and shows its status in the 3D viewport sidebar (N panel → DSH tab).

For a headless/CI Blender:

```bash
blender --background --python addon/dsh_blender_bridge/dsh_headless.py -- --port 9880
```

Or let the agent do it: `blender_configure action=install_addon`, then `blender_configure action=launch`.

## Verify

Ask DSH for `blender_status`, or `blender_configure action=doctor` when something is off.

## Tools

`blender_status`, `blender_list_objects`, `blender_create_primitive`, `blender_select_objects`, `blender_transform_object`, `blender_duplicate_objects`, `blender_object_ops`, `blender_delete_objects`, `blender_mesh_edit`, `blender_modifier`, `blender_boolean`, `blender_create_curve`, `blender_lathe`, `blender_create_text`, `blender_array`, `blender_batch`, `blender_material`, `blender_render_view`, `blender_screenshot`, `blender_export`, `blender_import`, `blender_scene`, `blender_file`, `blender_run_python`, `blender_terrain`, `blender_prop`, `blender_scatter`, `blender_atmosphere`, `blender_mesh_qa`, `blender_decimate`, `blender_uv_unwrap`, `blender_assemble`, `blender_marker`, `blender_configure` — 34 tools in total; see the [Chinese README](README.md#工具清单) for the full table. `blender_batch` is transactional by default (`atomic=true`, v0.10): the whole batch is one undo step, any failing step rolls everything back, and the reply carries a `scene_diff`; save/export steps are refused inside atomic batches (call them separately), `atomic=false` restores the old behavior.

## MCP (other agents)

Since v0.3.0 a zero-dependency MCP server exposes all 34 tools to MCP-capable agents:

```bash
node mcp/server.mjs            # stdio: WorkBuddy / Claude Desktop / Cursor / VS Code
node mcp/server.mjs --http 9881  # local HTTP (binds 127.0.0.1 by default)
```

ChatGPT on the web can only reach remote MCP servers (tunnel + token); it cannot connect to local stdio directly. Per-client setup and security notes: [docs/multi-agent.md](docs/multi-agent.md).

## Configuration

Works with zero configuration (host `127.0.0.1`, port `9880`). Override via `blender_configure action=set key=value`, `<DSH_HOME>/.dsh-blender-studio.json`, environment variables (`DSH_BLENDER_HOST`, `DSH_BLENDER_PORT`, `DSH_BLENDER_TOKEN`, `DSH_BLENDER_OUTPUT_DIR`, `DSH_BLENDER_EXECUTABLE`) or the plugin config in `cordis.patch.yml`.

## Architecture

```text
DSH plugin (34 blender_* tools)  ──TCP + NDJSON──▶  Blender add-on
lib/bridge.js                                        dsh_server.py
                                                     └─ bpy work stays on Blender's main thread
```

One request per connection, UTF-8 NDJSON, loopback only, optional shared token.

## Tests

```bash
npm run check          # syntax (JS + add-on Python compile)
npm test               # 19 offline unit tests
npm run verify:load    # load the plugin in a real cordis context, validate schemas
npm run test:addon     # pack -> unpack -> enable/disable in real Blender (19 checks)
npm run test:blender   # full modelling run on real Blender (20 checks)
```

Verified on Blender 5.2.2 LTS. Set `DSH_BLENDER_EXECUTABLE` if Blender is not in the usual places.

## Uninstall

```bash
./uninstall.ps1        # Windows (add -RemoveAddon to drop the Blender add-on too)
./uninstall.sh         # macOS / Linux (REMOVE_ADDON=1 for the same)
```

## Security

Loopback only by default; optional token; `blender_run_python` executes arbitrary bpy code by design — keep the bridge local.

## License

MIT — see [LICENSE](LICENSE).
