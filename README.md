# FDTD MCP

MCP server for [Lumerical FDTD](https://www.ansys.com/products/optics/fdtd) automation. Let AI assistants read, edit, run, and analyze FDTD simulations through the Model Context Protocol.

> [中文说明](README_zh.md)

## How it works

```
AI Assistant --MCP stdio--> server.py
                                │ subprocess stdin/stdout
                             bridge.py (Lumerical's bundled Python 3.6.8)
                                │ lumapi
                             Lumerical FDTD engine
```

Two processes, because `lumapi` only runs on the Python that ships with Lumerical.
The server side runs on the interpreter `uv` provides; the bridge runs on
Lumerical's own 3.6.8. You do not manage either one by hand.

## Installation

**Prerequisites:** [uv](https://docs.astral.sh/uv/), [Lumerical FDTD](https://www.ansys.com/products/optics/fdtd), Windows.

### 1. Install uv

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Confirm it is on your PATH:

```powershell
where.exe uv
# e.g. C:\Users\<you>\.local\bin\uv.exe
```

### 2. Clone and sync

```bash
git clone https://github.com/plaask/fdtd-mcp.git
cd fdtd-mcp
uv sync
```

This creates `.venv` in the repository and installs the dependency set frozen in
`uv.lock`. Change a `.py` file and it takes effect on the next start — only a
change to `pyproject.toml` dependencies needs another `uv sync`.

`uv sync` makes `.venv` match `uv.lock` exactly: a package installed into it by
hand is removed, and an existing hand-made `.venv` is taken over. Install extra
packages with `uv pip install` after `uv sync`.

### 3. Start the server

This is the command every client launches:

```
<repo>/.venv/Scripts/python.exe    -m fdtd_mcp.server
```

It needs no `PYTHONPATH` and no `cwd` — the editable install resolves `fdtd_mcp`
to the source tree from any working directory.

### 4. Point it at Lumerical

Set the path explicitly.

**Option A — as an argument:**

```
<repo>/.venv/Scripts/python.exe    -m fdtd_mcp.server --lumerical-home "C:/Program Files/Lumerical/v241"
```

**Option B — once, as an environment variable:**

```powershell
setx LUMERICAL_HOME "C:/Program Files/Lumerical/v241"
# Restart the terminal and the client, then drop the argument.
```

With neither, the server searches for the installation itself
(`--lumerical-home` > `LUMERICAL_HOME` > auto-detect, newest first). The search
covers these layouts only:

- `<C|D|E>:\<Lumerical|Software|Program Files>\Lumerical\vNNN`, where the version
  directory contains `api/python/lumapi.py`.
- Version selection is lexicographic, so `v241` beats `v202` — but `v9` beats
  `v10` and `v241` beats `v2024`.

It does **not** cover an Ansys-branded root such as
`...\Ansys Inc\v241\Lumerical`, a drive other than C, D or E, a network share, or
a version directory not starting with `v`.

The server does not validate `LUMERICAL_HOME`, so a stale value silently
short-circuits the auto-detection instead of falling back to it.

### Client configuration

#### Claude Code

```bash
claude mcp add fdtd -- "<repo>/.venv/Scripts/python.exe" -m fdtd_mcp.server
```

Or the JSON form in `~/.claude.json` (or a project `.mcp.json`):

```json
{
  "mcpServers": {
    "fdtd": {
      "command": "<repo>/.venv/Scripts/python.exe",
      "args": ["-m", "fdtd_mcp.server"]
    }
  }
}
```

Use double backslashes for Windows paths inside JSON.

#### Other MCP clients

Every client takes the same three keys; wrap them in the client's own container —
`mcpServers` for most:

```json
{
  "command": "<repo>/.venv/Scripts/python.exe",
  "args": ["-m", "fdtd_mcp.server"],
  "env": { "LUMERICAL_HOME": "C:/Program Files/Lumerical/v241" }
}
```

Leave out `env` when you pass `--lumerical-home` in `args`; leave out both if
auto-detection works on your machine.

#### DeepSeek Harness (DSH)

DSH reaches MCP servers through its plugin `@deepseek-ai/dsh-mcp-client`. Append
the entry to the top-level array of the profile's patch layer,
`$DSH_HOME/profiles/<name>/cordis.patch.yml` (`$DSH_HOME` defaults to `~/.dsh`):

```yaml
- insert:
    - id: mcp-fdtd
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: fdtd
        transport: stdio
        command: '<repo>/.venv/Scripts/python.exe'
        args: ['-m', 'fdtd_mcp.server']
        failOnStartupError: false   # skip registration, never block the client boot
```

Add `env: { LUMERICAL_HOME: '<path>' }` or append `'--lumerical-home', '<path>'`
to `args` if Lumerical is installed where auto-detection cannot see it. The patch
layer is watched live, so a restart is usually unnecessary; if the tools do not
appear, restart `dsh web` and verify with `dsh web --dump-config`.

This integration and the Claude Code registration are independent.

### Troubleshooting

| Symptom | Fix |
|---|---|
| Client cannot spawn the command | Use the absolute `.venv` path; bare `python` may resolve to a different interpreter or none |
| Server exits immediately, no tools appear | Run `<repo>/.venv/Scripts/python.exe -m fdtd_mcp.server` by hand and read stderr |
| `Lumerical FDTD installation not found` | Pass `--lumerical-home` — see step 4 |
| Tools disappear after moving the repository | The registered command holds an absolute path; update it, or use the portable form below |
| `ModuleNotFoundError: mcp` | Another interpreter is running; use `.venv`'s python |
| `run` or `sweep_run` fails with `PermissionError: [Errno 13] Permission denied: '...\_mcp_auto_<pid>.fsp'` | A sandbox labelled the workspace low-integrity, and `.venv` inherited it, so the server cannot write `%TEMP%`. Check with `icacls "<repo>"` — a `Mandatory Label\Low Mandatory Level` line means affected. Fix: build the venv outside the workspace with `UV_PROJECT_ENVIRONMENT=<path outside> uv sync` and register that python; the source stays put |

Portable form that survives moving the repository — one extra `uv` parent process,
but no absolute interpreter path:

```
uv run --frozen --directory <repo> python -m fdtd_mcp.server
```

## Tools (38 tools, 8 modules)

| Module | Purpose | Tools |
|--------|---------|-------|
| **session** | Project file lifecycle | `session_open`, `session_new`, `session_close`, `session_save`, `session_save_as` |
| **model** | Object tree unified CRUD | `model_info`, `stack_report`, `import_add`, `model_add`, `model_get`, `model_set`, `model_delete`, `model_script` |
| **material** | Material database | `material_add`, `material_get`, `material_set`, `material_delete`, `material_exists`, `material_index` |
| **attribute** | Grid attributes (Attributes group) | `attribute_add` |
| **sweep** | Parameter sweep lifecycle | `sweep_add`, `sweep_get`, `sweep_set`, `sweep_delete`, `sweep_run`, `sweep_result` |
| **result** | Simulation data | `result_list`, `result_get`, `result_save`, `result_has` |
| **engine** | Direct engine interaction | `run`, `execute`, `execute_file`, `reference_lookup`, `engine_status`, `engine_cleanup` |
| **library** | Lumerical object library | `library_list`, `library_insert` |

### model_add types

| type | Lumerical command | Category |
|------|-------------------|----------|
| `rectangle`, `circle`, `ring`, `polygon`, `sphere`, `pyramid`, `triangle`, `waveguide` | `addrect`, `addcircle`, ... | Geometry |
| `fdtd` | `addfdtd` | Solver |
| `mesh` | `addmesh` | Mesh |
| `dipole`, `tfsf`, `plane`, `gaussian`, `mode_source` | `adddipole`, `addtfsf`, ... | Source |
| `power_monitor`, `dft_monitor`, `index_monitor`, `field_monitor`, `movie_monitor` | `addpower`, `addindex`, `addmovie` — every frequency-domain monitor is an `addpower` object on v202 (`addfield`/`adddftmonitor` do not exist) | Monitor |
| `structure_group`, `analysis_group` | `addstructuregroup`, `addanalysisgroup` | Group |

`model_add` also creates `port`, `mode_expansion`, `container_group`, `custom`,
`planar_solid`, `stack` and `layer_builder`; a port needs an FDTD region first.

### Behaviour you can rely on

- **Ambiguous names are refused.** Two objects can share a name, so a write
  without `index` or `all` fails with the candidate list instead of touching both.
- **Short names resolve.** `model_get("FDTD")` works without the `::model::`
  prefix.
- **`result_get` requires `fields`.** Call `result_list` first, then request only
  what you need.
- **`model_set` declares missing properties.** A property that does not exist yet
  is created rather than rejected. Re-declaring an existing name creates a
  suffixed duplicate (`gap` → `gap2`), so declare once and update afterwards.
- **Failures are never silent.** A write returns `status: ok | partial | error`
  plus a per-item reason map; an unknown parameter is refused before any engine
  round-trip.
- **`run` and `sweep_run` save before solving.** An unsaved project is written to
  a temp path first, so a hidden engine never blocks on Lumerical's invisible
  "Save As" dialog. That path is reported in `saved_to` and never masquerades as
  the project path — `session_save()` with no path still reports the project as
  unsaved.
- **`model_set` handles v202 model parameters.** The older `addvar`/`setvar`/`getvar`
  commands do not exist on v202; `model_set` uses the supported route, including
  the GUI unit type via `property_types`.

### Object library

`model_add` only creates *empty* groups. Ready-made library items — 129 of them,
in `<LUMERICAL_HOME>/Resources/fdtd-library` (96 `Structures` + 33 `Analysis`) —
are inserted with `library_insert`, which wraps Lumerical's
`addobject("<catalog id>")`. The item's `.fsp` is copied in and its setup script
re-runs, so a library analysis group arrives with its monitors built and its
analysis script intact.

```
library_list(type="Analysis")            → 33 analysis groups, with categories
library_list(category="Gratings")        → one catalog category
library_list(id="Qanalysis")             → one entry
library_insert(name="Qanalysis")         → Analysis Group "Qanalysis" + monitors t1..t4
library_insert(name="ring_resonator")    → Structure Group "ring resonator" + 8 waveguides
```

Ids are catalog ids, and the created object keeps the item's own name (spaces
included: `"ring resonator"`). Some items are primitives rather than groups
(`sphere`). An unknown id is a silent no-op inside the engine, so `library_insert`
validates the id against the catalog first and then reports which objects exist
afterwards; a rolled-back insert raises instead of claiming success.

### Engine processes

`lumapi.FDTD()` starts `fdtd-solutions.exe` as a child of the bridge, and Windows
never reaps children. An engine left behind holds an ANSYS license seat and cannot
be re-attached. Three kinds are distinguished:

| Kind | Meaning | Action |
|------|---------|--------|
| `owned` / `bridge` | this session's engine | freed by closing/restarting the session |
| `orphan` | parent process is gone — unreachable | **safe to kill**, reaped automatically |
| `foreign` | another live client (e.g. your Lumerical GUI) | **never touched** |

```
engine_status()                          → engine_processes, install_version, recent calls
engine_cleanup(dry_run=true)             → list what would be killed
engine_cleanup(restart_bridge=true)      → fresh bridge + fresh engine when wedged
```

Set `FDTD_MCP_ORPHAN_SWEEP=0` to disable the automatic sweep at startup.

## Usage examples

### Open and inspect

```
session_open("D:/project/my_sim.fsp")
model_info()                           → objects, materials, variables, FDTD summary (one call)
model_get("FDTD")                      → full properties of the FDTD region
model_script("::model", action="get")  → setup + analysis scripts
```

### Build from scratch

```
session_new(dimension="3D", x_span=2e-6, y_span=2e-6, mesh_accuracy=4)

# Add objects
model_add(type="fdtd")
model_add(type="rectangle", name="substrate",
          properties={"x span": 2e-6, "y span": 2e-6, "z span": 200e-9})
model_add(type="dipole", name="source_1")

# Set properties
model_set("substrate", {"material": "Si (Silicon) - Palik"})
model_set("source_1", {"x": 0, "y": 0, "z": 100e-9, "wavelength start": 500e-9})
session_save("new_sim.fsp")
```

### Custom materials

```
material_add(type="Sampled 3D data")                      → {name: "<auto-generated>"}
material_set(name="<that name>", property="name", value="PA_RCP")
# 2 columns = [f(Hz), eps] (isotropic); 4 = [f, eps_xx, eps_yy, eps_zz]
# eps = n^2; complex values may be written as [re, im]
material_set(name="PA_RCP", property="sampled 3d data",
             value=[[3e14, [4.0, 0.0]], [4e14, [4.1, 0.05]]])
material_set(name="PA_RCP", property="mesh order", value=2)

# Assign to an object
model_set(name="substrate", properties={"material": "PA_RCP"})

# importnk() targets an import OBJECT, not a material; use the set above.
```

`material_index` samples the xx/yy/zz components. For `sampled 3d data`, four
columns are `[f, eps_xx, eps_yy, eps_zz]` — frequency in Hz plus complex
permittivity, not n/k.

### Structure groups and analysis groups

```
# Structure group with a script
model_add(type="structure_group", name="dbr_stack")
model_set("dbr_stack", {"x": 0, "y": 0})
model_script("dbr_stack", action="set", script_type="script",
  content="addrect(); set('name', 'layer'); set('x span', 2e-6);")

# Analysis group
model_add(type="analysis_group", name="transmission_calc")
model_script("transmission_calc", action="set", script_type="setup",
  content="addpower(); set('name', 'monitor');")
model_script("transmission_calc", action="set", script_type="analysis",
  content="T = transmission('monitor');")
```

Script property names differ by object type: `::model` and Analysis Groups have
`setup script` / `analysis script`; Structure Groups have a single `script`.

### Run and get data

```
run()
result_has("monitor")                  → check before fetching
result_list("monitor")                 → discover available datasets
result_get("monitor", data="E",
  fields=["Ex", "Ey", "f"])           → get specific fields (fields is REQUIRED)
result_save("monitor", data="E",
  output="C:/data/fields.mat")        → export to .mat file
```

`run` also reports engine-log diagnostics: divergence, early termination,
autoshutoff step and count, plus the last 20 log lines.

### Parameter sweeps

```
# Create and run
sweep_add(type=0, name="thickness_sweep",
  parameters=[{"name": "t", "parameter": "::model::substrate::z span",
               "start": 50e-9, "stop": 300e-9, "points": 6}],
  results=[{"name": "T", "result": "::model::monitor::T"}])
sweep_run(name="thickness_sweep")
sweep_result(name="thickness_sweep", result="T")   → get sweep data
```

A parameter path is not validated until the sweep runs, so `model_get` the target
first. `sweep_set` checks the engine's return value, so an unknown property such
as `solver` reports `status: error` instead of a silent success.

### Layer stacks

`stack_report` sorts objects by z and reports thickness, material and mesh order,
flagging overlapping layers, gaps, sub-nanometre layers, layers outside the FDTD
z range, and structures that fill the transverse PML.

### Verifying Lumerical API names

Model knowledge of Lumerical FDTD is thin, so the server ships a reference of
verified API signatures:

```
reference_lookup(list_only=true)       → confirm a function name exists
reference_lookup(name="addrect")       → signature + pitfalls
execute("?getnamed('FDTD', 'dimension')")  → ?expr captures the return value
```

`execute()` and `model_script(action="set")` return a non-blocking warning for
unrecognised function names, so a hallucinated call surfaces before it reaches
the engine.

### Diagnostics

```
engine_status()
  → {project_path, autosave_path, session_generation, engine_processes,
     engine: {install_version, verified_against}, recent_calls: [...], ...}
```

`engine_status` works with no project open. It reports the engine processes it
manages, the Lumerical version it is driving, and the last 50 calls with timings
and errors — enough to tell a hung engine from a wrong argument without reading
any logs.

## Requirements

- [`uv`](https://docs.astral.sh/uv/) — provisions the interpreter pinned in
  `.python-version` (3.12), so no system Python is needed
- Lumerical FDTD (v202 or later)
- `mcp>=1.28,<2` — the upper bound is deliberate: MCP Python SDK 2.x replaced the
  `@app.list_tools()` / `@app.call_tool()` decorators, and `server.py` fails at
  import time on it. `uv.lock` pins the working set.

## Timeouts

`run`, `sweep_run`, `execute` and `execute_file` block until the engine finishes.
By default there is **no timeout**, so legitimate long simulations are never cut
short. To bound a call — to stop a hung engine freezing the session — set
`FDTD_MCP_CALL_TIMEOUT` in seconds, or pass `timeout=<seconds>` to a single call.
On expiry the bridge is killed and auto-restarted on the next call; that discards
unsaved in-memory engine state, so save your project before running long
simulations. The caller is warned on the next call.

Engine launches (`session_open`, `session_new`, `session_close`) also get a bound
— `FDTD_MCP_LAUNCH_TIMEOUT`, default 300 s — so a wedged launch reports a
diagnosable error instead of hanging the session for minutes.
