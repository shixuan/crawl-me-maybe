# refactor/dashboard 分支评审

2026-12-30 对照 `origin/master`（`84cd33cd`）检查了 `refactor/dashboard` 截至 `8d939f9c` 的 10 个提交，涉及 98 个文件。沿用初评编号，按优先级排列。

合并前建议优先修复 DB-01。DB-01、DB-05 和 DB-07 都涉及配置校验的边界。Settings 负责字段取值，Preset 负责文件内容，Dashboard 负责展示和编辑。三处可以共享字段约束，各自只校验当前操作需要的数据。

## 评审意见

### DB-01 · P1 · 待修复 · 2026-12-30 · 高级设置允许写入会导致任务失败的数值

[高级设置](../src/crawlme/ui/dashboard/prefs.py) 改用 [Settings.parse_value](../src/crawlme/config/settings.py) 后，原表单对正数和有限数值的检查没有完整迁移。前端从同一份字段定义读取范围，因此两端都会放行部分无效输入。

通过 Dashboard 的保存函数，已在临时目录中成功写入以下配置。

```ini
CANDIDATE_BUFFER_SIZE=0
FETCH_TIMEOUT_READ=-1
LLM_MAX_OUTPUT_TOKENS=-3
```

容量为 0 时，[RoundRobinBuffer.add](../src/crawlme/pioneer/buffer.py#L115) 收到第一个候选项就会尝试从空队列中淘汰元素。已复现 `IndexError: list index out of range`。

建议在 Settings 中补齐约束。前端的 [rules](../src/crawlme/ui/dashboard/prefs.py) 目前只读取 minimum 和 maximum，使用严格大于 0 的约束时，还需考虑 JSON Schema 的 exclusiveMinimum。

| 字段 | 建议范围 |
|---|---|
| candidate_buffer_size、browser_max_payload_bytes | 整数，至少 1 |
| llm_max_output_tokens、llm_max_batch_chars、llm_dedup_max_chars | 整数，至少 1 |
| fetch_timeout_connect、fetch_timeout_read、extract_timeout | 有限数值，大于 0 |
| fetch_max_retries、feed_scrolls | 整数，允许 0，拒绝负数 |

验收时同步调整 [test_prefs_no_minimum](../tests/test_dashboard_settings.py)。覆盖零值、负数、非有限数值和合法的小数超时。一次提交中只要有一个字段无效，原有 `.env` 就应保持不变。

### DB-03 · P2 · 待补充 · 2026-12-30 · 已有安装的 CLI 入口失效

[pyproject.toml](../pyproject.toml#L29) 将入口从 `crawlme.cli:main` 改为 `crawlme.ui.cli:main`。已有 editable install 的启动脚本仍引用旧模块。在评审环境中运行 `.venv/bin/crawl --help` 已复现 ImportError。

[安装检查](../src/crawlme/ui/install.py) 已比较入口定义。建议在 [CLI 指南](cli.md) 和发布说明中补充升级步骤。用户激活原有虚拟环境后，运行以下命令重新生成入口并确认可用。

```bash
python -m pip install -e .
crawl --help
```

### DB-04 · P2 · 待修复 · 2026-12-30 · 取消 draining 后仍可能不限页数

加载 `max_pages=0` 的预设后，[新建任务表单](../src/crawlme/ui/dashboard/static/js/crawl.js#L109) 勾选 draining，并禁用值为 0 的页数输入框。取消勾选只会恢复输入框的可编辑状态。直接提交时，[参数转换](../src/crawlme/ui/dashboard/crawls.py#L284) 仍会传入 `--page-budget=0`，任务继续按不限页数执行。

建议取消勾选时恢复最近一次有效的正数预算。如果当前任务没有这样的值，使用服务端返回的默认页数。直接输入 0 时也应让开关与实际执行行为一致。

验收时覆盖两个场景。加载不限页数的预设后取消勾选，提交应使用默认页数。手动输入 20 后开启再关闭 draining，提交应保留 20。

### DB-05 · P2 · 待修复 · 2026-12-30 · 运行环境错误被归因于预设

[preset.load](../src/crawlme/config/preset.py) 通过 `Settings(**data)` 校验文件，同时读取环境变量和 `.env`。当 `FETCH_CONCURRENCY=0` 时，合法预设也可能被报告为包含错误的 fetch_concurrency，而这个字段根本不属于预设。该问题延续自上次配置评审，本次新增的 [Dashboard 预设管理](../src/crawlme/ui/dashboard/crawls.py) 也使用了这条路径。

建议独立校验文件中的原生 JSON 值，构建运行配置时再合并环境。Dashboard 加载表单时也要区分文件错误和环境错误。现有 parse_value 面向字符串输入，复用时需保留数组、布尔值和数字的原生类型。

验收时用同一份合法预设分别测试查看和启动。环境无效时仍能查看文件内容，启动时应指出有问题的环境字段。预设本身无效时应指出预设名和具体字段。

### DB-07 · P2 · 待补测试 · 2026-12-30 · 高级设置的前后端字段可能失配

[Settings](../src/crawlme/config/settings.py) 定义类型和约束，[prefs.FIELDS](../src/crawlme/ui/dashboard/prefs.py) 声明可编辑范围，[advanced.js](../src/crawlme/ui/dashboard/static/js/settings/advanced.js) 定义分组和标签。前端直接访问 data[name]，后端删除或重命名字段可能导致整页初始化失败。

建议保留现有分工，增加一致性测试。逐项核对前端展示的字段在接口中都有定义，并检查可编辑字段是否遗漏或重复。失败时列出具体字段名。

### DB-10 · P3 · 待决策 · 2026-12-30 · Token 用量记录覆盖哪些执行结果

[爬取流程](../src/crawlme/scheduler/pipelines/crawl.py#L233) 先保存用量，再由 _finish_run 判定最终状态。已记录内部失败但走完收尾流程的任务可能留下记录，提前抛出异常或被用户中断的任务则可能没有记录。[Dashboard](../src/crawlme/ui/dashboard/reader.py#L189) 按目标读取历史，恢复任务的用量已包含检查点中的累计值。

建议明确是否需要展示失败和中断时已知的用量。若需要，记录执行状态并区分累计值和本次增量，避免把中断记录和恢复后的累计值重复相加。现有记录不足以核对完整账单。

验收应覆盖完成、失败、中断后恢复、Replay 和 Dedup。旧数据库只有总量时继续展示总量，切换目标时只显示对应目标的记录。

### DB-06 · 保留现状 · 2026-12-30 · UI 目录与安装职责

保留 [UI 目录](../src/crawlme/ui) 下的 CLI、Dashboard 和 Wizard。bin 负责启动，Wizard 与 Dashboard 共用安装逻辑，配置模块负责读写环境文件。核心模块无需了解页面结构。

### DB-09 · 保留现状 · 2026-12-30 · Dashboard 通过 CLI 子进程启动任务

[表单参数转换](../src/crawlme/ui/dashboard/crawls.py) 和 [任务管理](../src/crawlme/ui/dashboard/jobs.py) 分别负责生成参数和管理子进程。两端复用同一条任务执行路径，Web 服务可以独立处理任务停止和异常退出。后续新增选项时，建议测试表单提交后 CLI 最终解析出的值。

## 验证范围

2026-12-30 在 `8d939f9c` 上运行了 Dashboard、Config、Preset、CLI 和 Full Run Smoke 的 256 个 Python 定向测试，以及 23 个 JavaScript 测试，全部通过。需要监听本地端口的 Python 测试在沙箱外重跑。未运行全量测试或 lint。

DB-01 和 DB-03 在本轮独立复现。DB-04 依据表单和参数转换代码判断。DB-05 沿用上次复现结果并核对了当前调用路径。DB-07 和 DB-10 分别是测试建议和统计口径决策。
