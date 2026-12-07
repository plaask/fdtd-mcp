# FDTD MCP

[Lumerical FDTD](https://www.ansys.com/products/optics/fdtd) 自动化 MCP Server。通过 Model Context Protocol 让 AI 助手读取、编辑、运行和分析 FDTD 仿真工程。

> [English](README.md)

## 工作原理

```
AI 助手 --MCP stdio--> server.py
                            │ 子进程 stdin/stdout
                         bridge.py（Lumerical 内置 Python 3.6.8）
                            │ lumapi
                         Lumerical FDTD 引擎
```

两个进程，因为 `lumapi` 只能在 Lumerical 自带的 Python 上运行。server 侧跑在 `uv` 提供的解释器上，bridge 跑在 Lumerical 的 3.6.8 上。两者都不需要你手工管理。

## 安装

**前提：** [uv](https://docs.astral.sh/uv/)、[Lumerical FDTD](https://www.ansys.com/products/optics/fdtd)、Windows。

### 1. 安装 uv

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

确认它在 PATH 上：

```powershell
where.exe uv
# 例如 C:\Users\<你>\.local\bin\uv.exe
```

### 2. 克隆并同步依赖

```bash
git clone https://github.com/plaask/fdtd-mcp.git
cd fdtd-mcp
uv sync
```

这一步在仓库内生成 `.venv`，并装入 `uv.lock` 冻结的那套依赖。改 `.py` 文件在下次启动时生效 —— 只有改 `pyproject.toml` 的依赖才需要重新 `uv sync`。

`uv sync` 会让 `.venv` 与 `uv.lock` 严格一致：手工装进 `.venv` 的包会被删掉，已存在的手工 `.venv` 会被接管。需要额外依赖时，在 `uv sync` 之后用 `uv pip install`。

### 3. 启动 server

所有客户端启动的都是这条命令：

```
<repo>/.venv/Scripts/python.exe    -m fdtd_mcp.server
```

它不需要 `PYTHONPATH`，也不需要 `cwd` —— editable 安装让 `fdtd_mcp` 从任意工作目录都能解析到源码树。

### 4. 指定 Lumerical 路径

显式指定路径。

**方式 A —— 作为参数：**

```
<repo>/.venv/Scripts/python.exe    -m fdtd_mcp.server --lumerical-home "C:/Program Files/Lumerical/v241"
```

**方式 B —— 设一次环境变量：**

```powershell
setx LUMERICAL_HOME "C:/Program Files/Lumerical/v241"
# 重启终端和客户端，之后可以省掉参数。
```

两者都不给时，服务器自己搜索安装位置（`--lumerical-home` > `LUMERICAL_HOME` > 自动发现，取最新）。搜索只覆盖这些布局：

- `<C|D|E 盘>:\<Lumerical|Software|Program Files>\Lumerical\vNNN`，且版本目录下存在 `api/python/lumapi.py`。
- 版本号按字符串比较，所以 `v241` 胜过 `v202` —— 但 `v9` 会胜过 `v10`，`v241` 会胜过 `v2024`。

它**不覆盖**这些情况：Ansys 品牌目录（如 `...\Ansys Inc\v241\Lumerical`）、C/D/E 以外的盘、网络路径、不以 `v` 开头的版本目录。

服务器不校验 `LUMERICAL_HOME`，所以写死一个失效的路径会静默短路自动发现，而不是回退到自动发现。

### 客户端配置

#### Claude Code

```bash
claude mcp add fdtd -- "<repo>/.venv/Scripts/python.exe" -m fdtd_mcp.server
```

或写进 `~/.claude.json`（或项目内的 `.mcp.json`）：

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

JSON 里的 Windows 路径要用双反斜杠。

#### 其他 MCP 客户端

任何客户端最终都收同样三个键，外面套各自的外壳 —— 多数是 `mcpServers`：

```json
{
  "command": "<repo>/.venv/Scripts/python.exe",
  "args": ["-m", "fdtd_mcp.server"],
  "env": { "LUMERICAL_HOME": "C:/Program Files/Lumerical/v241" }
}
```

已经在 `args` 里给了 `--lumerical-home` 就省掉 `env`；自动发现能工作就两个都省。

#### DeepSeek Harness（DSH）

DSH 通过官方插件 `@deepseek-ai/dsh-mcp-client` 接入 MCP 服务器。把条目追加到 profile 补丁层 `$DSH_HOME/profiles/<name>/cordis.patch.yml` 的顶层数组（`$DSH_HOME` 默认是 `~/.dsh`）：

```yaml
- insert:
    - id: mcp-fdtd
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: fdtd
        transport: stdio
        command: '<repo>/.venv/Scripts/python.exe'
        args: ['-m', 'fdtd_mcp.server']
        failOnStartupError: false   # 启动失败只跳过注册，不阻塞客户端启动
```

如果 Lumerical 装在自动发现看不到的位置，加 `env: { LUMERICAL_HOME: '<路径>' }`，或往 `args` 追加 `'--lumerical-home', '<路径>'`。补丁层会被实时监视，一般无需重启；工具没出现就重启 `dsh web`，再用 `dsh web --dump-config` 核对。

这套配置与 Claude Code 的注册互相独立。

### 故障排查

| 症状 | 处理 |
|---|---|
| 客户端无法启动命令 | 用 `.venv` 的绝对路径；裸 `python` 可能解析到别的解释器或找不到 |
| 服务器立刻退出、工具不出现 | 手工跑一遍 `<repo>/.venv/Scripts/python.exe -m fdtd_mcp.server`，看 stderr |
| 报 `Lumerical FDTD installation not found` | 加 `--lumerical-home`，见第 4 步 |
| 移动仓库后工具消失 | 注册命令里是绝对路径，改路径；或改用下面的可搬迁写法 |
| `ModuleNotFoundError: mcp` | 用的是别的解释器，改用 `.venv` 的 python |
| `run` 或 `sweep_run` 报 `PermissionError: [Errno 13] Permission denied: '...\_mcp_auto_<pid>.fsp'` | 沙箱给工作区打了低完整性标签，`.venv` 继承了这个标签，服务器写不了 `%TEMP%`。用 `icacls "<repo>"` 确认，出现 `Mandatory Label\Low Mandatory Level` 行即受影响。处理：`UV_PROJECT_ENVIRONMENT=<工作区外路径> uv sync` 把环境建到工作区外，注册那个 python，源码不用动 |

可搬迁写法，仓库改名/移动后仍可用 —— 多一层 `uv` 父进程，但命令里没有绝对解释器路径：

```
uv run --frozen --directory <repo> python -m fdtd_mcp.server
```

## 工具（38 个，8 个模块）

| 模块 | 用途 | 工具 |
|------|------|------|
| **session** | 工程文件生命周期 | `session_open`, `session_new`, `session_close`, `session_save`, `session_save_as` |
| **model** | 对象树统一 CRUD | `model_info`, `stack_report`, `import_add`, `model_add`, `model_get`, `model_set`, `model_delete`, `model_script` |
| **material** | 材料数据库 | `material_add`, `material_get`, `material_set`, `material_delete`, `material_exists`, `material_index` |
| **attribute** | 网格属性（Attributes 组） | `attribute_add` |
| **sweep** | 参数扫描生命周期 | `sweep_add`, `sweep_get`, `sweep_set`, `sweep_delete`, `sweep_run`, `sweep_result` |
| **result** | 仿真数据 | `result_list`, `result_get`, `result_save`, `result_has` |
| **engine** | 直接操作引擎 | `run`, `execute`, `execute_file`, `reference_lookup`, `engine_status`, `engine_cleanup` |
| **library** | Lumerical 对象库 | `library_list`, `library_insert` |

### model_add 类型

| type | Lumerical 命令 | 分类 |
|------|----------------|------|
| `rectangle`, `circle`, `ring`, `polygon`, `sphere`, `pyramid`, `triangle`, `waveguide` | `addrect`, `addcircle`, ... | 几何 |
| `fdtd` | `addfdtd` | 求解区域 |
| `mesh` | `addmesh` | 网格 |
| `dipole`, `tfsf`, `plane`, `gaussian`, `mode_source` | `adddipole`, `addtfsf`, ... | 光源 |
| `power_monitor`, `dft_monitor`, `index_monitor`, `field_monitor`, `movie_monitor` | `addpower`, `addindex`, `addmovie` —— v202 上所有频域监视器都是 `addpower` 对象（`addfield`/`adddftmonitor` 不存在） | 监视器 |
| `structure_group`, `analysis_group` | `addstructuregroup`, `addanalysisgroup` | 组 |

`model_add` 另外能建 `port`、`mode_expansion`、`container_group`、`custom`、`planar_solid`、`stack` 和 `layer_builder`；`port` 需要先有 FDTD 区域。

### 可以依赖的行为

- **重名一律拒绝。** 两个对象可以同名，所以不带 `index` 或 `all` 的写操作会直接报错并列出候选，而不是同时改动两个。
- **短名可解析。** `model_get("FDTD")` 无需 `::model::` 前缀。
- **`result_get` 必须给 `fields`。** 先用 `result_list` 探查，再只取需要的字段。
- **`model_set` 会声明不存在的属性。** 尚不存在的属性会被创建而不是被拒绝。重复声明已有名字会生成带后缀的副本（`gap` → `gap2`），所以声明一次，之后更新。
- **失败从不静默。** 写操作返回 `status: ok | partial | error` 和逐项的原因表；未知参数在与引擎通信之前就被拒绝。
- **`run` 和 `sweep_run` 求解前先保存。** 未保存的工程会先写到临时路径，隐藏引擎因此不会卡在 Lumerical 不可见的 "Save As" 对话框上。该路径在 `saved_to` 里报告，绝不冒充工程路径 —— `session_save()` 无参数时仍会提示工程未保存。
- **`model_set` 处理 v202 的模型参数。** 旧的 `addvar`/`setvar`/`getvar` 命令在 v202 不存在，`model_set` 走的是受支持的路径，包括用 `property_types` 指定 GUI 单位类型。

### 对象库

`model_add` 只能建**空**组。现成的库元素共 129 个，位于 `<LUMERICAL_HOME>/Resources/fdtd-library`（96 个 `Structures` + 33 个 `Analysis`），用 `library_insert` 插入，它封装了 Lumerical 的 `addobject("<catalog id>")`。库元素的 `.fsp` 会被拷进来并重跑其 setup 脚本，所以库里的分析组插进来时监视器已经建好、analysis script 也完整。

```
library_list(type="Analysis")            → 33 个分析组（含分类）
library_list(category="Gratings")        → 按分类过滤
library_list(id="Qanalysis")             → 单个条目
library_insert(name="Qanalysis")         → Analysis Group "Qanalysis" + 监视器 t1..t4
library_insert(name="ring_resonator")    → Structure Group "ring resonator" + 8 个波导
```

id 就是 catalog 里的 id，插入后的对象沿用库元素自带名字（**含空格**，如 `"ring resonator"`）。部分库元素本身就是基本体（如 `sphere`）。未知 id 在引擎里是静默无效的，所以 `library_insert` 先按 catalog 校验 id，再核验插入后实际存在哪些对象；被引擎回滚时直接报错，而不是回 `ok`。

### 引擎进程

`lumapi.FDTD()` 把 `fdtd-solutions.exe` 起成桥的子进程，而 Windows 从不回收子进程。残留的引擎会占着一个 ANSYS license seat，且再也无法重新附着。区分三类：

| 类别 | 含义 | 处理 |
|------|------|------|
| `owned` / `bridge` | 本会话的引擎 | 关闭/重启会话时释放 |
| `orphan` | 父进程已消失，再也无法访问 | **可安全杀掉**，自动清扫 |
| `foreign` | 其他活着的客户端（如你开的 Lumerical GUI） | **绝不触碰** |

```
engine_status()                          → engine_processes、install_version、最近调用
engine_cleanup(dry_run=true)             → 先看会杀谁
engine_cleanup(restart_bridge=true)      → 引擎卡死时换新桥 + 新引擎
```

设 `FDTD_MCP_ORPHAN_SWEEP=0` 可关闭启动时的自动清扫。

## 使用示例

### 打开并审阅

```
session_open("D:/project/my_sim.fsp")
model_info()                           → 对象、材料、变量、FDTD 摘要（单次自省）
model_get("FDTD")                      → FDTD 区域完整属性
model_script("::model", action="get")  → setup + analysis 脚本
```

### 从零搭建

```
session_new(dimension="3D", x_span=2e-6, y_span=2e-6, mesh_accuracy=4)

# 添加对象
model_add(type="fdtd")
model_add(type="rectangle", name="substrate",
          properties={"x span": 2e-6, "y span": 2e-6, "z span": 200e-9})
model_add(type="dipole", name="source_1")

# 设置属性
model_set("substrate", {"material": "Si (Silicon) - Palik"})
model_set("source_1", {"x": 0, "y": 0, "z": 100e-9, "wavelength start": 500e-9})
session_save("new_sim.fsp")
```

### 自定义材料

```
material_add(type="Sampled 3D data")                      → {name: "<自动生成的名字>"}
material_set(name="<该名字>", property="name", value="PA_RCP")
# 2 列 = [f(Hz), eps]（各向同性）；4 列 = [f, eps_xx, eps_yy, eps_zz]
# eps = n^2，复介电常数可以写成 [re, im]
material_set(name="PA_RCP", property="sampled 3d data",
             value=[[3e14, [4.0, 0.0]], [4e14, [4.1, 0.05]]])
material_set(name="PA_RCP", property="mesh order", value=2)

# 赋给对象
model_set(name="substrate", properties={"material": "PA_RCP"})

# importnk() 作用于 import 对象，不是材料；材料数据用上面的 set 写入
```

`material_index` 按 xx/yy/zz 分量采样。`sampled 3d data` 的 4 列是 `[f, eps_xx, eps_yy, eps_zz]` —— 频率（Hz）加复介电常数，不是 n/k。

### 结构组与分析组

```
# 带脚本的结构组
model_add(type="structure_group", name="dbr_stack")
model_set("dbr_stack", {"x": 0, "y": 0})
model_script("dbr_stack", action="set", script_type="script",
  content="addrect(); set('name', 'layer'); set('x span', 2e-6);")

# 分析组
model_add(type="analysis_group", name="transmission_calc")
model_script("transmission_calc", action="set", script_type="setup",
  content="addpower(); set('name', 'monitor');")
model_script("transmission_calc", action="set", script_type="analysis",
  content="T = transmission('monitor');")
```

脚本属性名按对象类型区分：`::model` 和 Analysis Group 有 `setup script` / `analysis script`；Structure Group 只有一个 `script`。

### 运行取结果

```
run()
result_has("monitor")                  → 取数据前先做存在性检查
result_list("monitor")                 → 发现可用数据集
result_get("monitor", data="E",
  fields=["Ex", "Ey", "f"])           → 取指定字段（fields 必填）
result_save("monitor", data="E",
  output="C:/data/fields.mat")        → 导出 .mat 文件
```

`run` 同时返回引擎日志诊断：是否发散、是否提前终止、autoshutoff 步数与次数，以及最后 20 行日志。

### 参数扫描

```
sweep_add(type=0, name="thickness_sweep",
  parameters=[{"name": "t", "parameter": "::model::substrate::z span",
               "start": 50e-9, "stop": 300e-9, "points": 6}],
  results=[{"name": "T", "result": "::model::monitor::T"}])
sweep_run(name="thickness_sweep")
sweep_result(name="thickness_sweep", result="T")
```

参数路径不会在传入时校验，要等扫描运行时才报错，先 `model_get` 确认目标。`sweep_set` 检查引擎返回值，所以未知属性（如 `solver`）返回 `status: error`，而不是静默成功。

### 层叠结构

`stack_report` 按 z 排序对象并报告厚度、材料与 mesh order，标出重叠层、间隙、亚纳米层、超出 FDTD z 范围的层，以及填满横向 PML 的结构。

### 核对 Lumerical API 名称

模型对 Lumerical FDTD 的训练语料稀少，所以服务器内置一份已验证的 API 签名参考：

```
reference_lookup(list_only=true)       → 写脚本前确认函数名是否存在
reference_lookup(name="addrect")       → 查看签名与陷阱
execute("?getnamed('FDTD', 'dimension')")  → ?expr 捕获返回值
```

`execute()` 和 `model_script(action="set")` 会对无法识别的函数名返回非阻塞警告，所以臆造出来的调用在到达引擎之前就会暴露。

### 诊断

```
engine_status()
  → {project_path, autosave_path, session_generation, engine_processes,
     engine: {install_version, verified_against}, recent_calls: [...], ...}
```

`engine_status` 在没打开工程时也能调用。它报告当前管理的引擎进程、驱动的 Lumerical 版本，以及最近 50 次调用（方法、耗时、错误）—— 足以在不翻日志的情况下区分"引擎卡死"和"参数写错"。

## 依赖

- [`uv`](https://docs.astral.sh/uv/) —— 由它按 `.python-version`（3.12）提供解释器，无需系统 Python
- Lumerical FDTD（v202 或更高）
- `mcp>=1.28,<2` —— 上界是刻意的：MCP Python SDK 2.x 换掉了 `@app.list_tools()` / `@app.call_tool()` 装饰器，`server.py` 在其上导入即失败。可用组合由 `uv.lock` 冻结

## 超时

`run`、`sweep_run`、`execute`、`execute_file` 会阻塞到引擎完成。默认**没有超时**，所以合理的长仿真不会被中途掐断。需要给某次调用加上限（例如防止卡死的引擎冻结会话）时，设环境变量 `FDTD_MCP_CALL_TIMEOUT`（秒），或给单次调用传 `timeout=<秒>`。超时后桥会被杀掉，下次调用时自动重启；这会丢弃引擎内存里未保存的状态，所以跑长仿真前先保存工程。下一次调用会收到提示。

引擎启动（`session_open`、`session_new`、`session_close`）另有一个上限 —— `FDTD_MCP_LAUNCH_TIMEOUT`，默认 300 秒 —— 让卡死的启动报出可诊断的错误，而不是把会话挂住几分钟。
