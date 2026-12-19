# feat/run-config 分支评审

## 评审答复

本次对照 `feat/run-config` 的 `270362c` 复核代码和文档。下方保留初评时的状态、行号和验证记录。本次未重跑测试。

合并前提出的三个 P1 问题均已处理。RC-03 采用了更简单的规则，取消登录状态对预算的影响。RC-05 只补充覆盖提示，RC-07 和 RC-11 保留现状。

### 预设应该记住什么

**保存任务选项的最终值，包括默认值。** 用户从现有任务提取预设时，应当能复用当时的任务设置。若只保存显式参数，同一份预设就可能随程序默认值变化。代价是旧预设会保留旧值。用户可以用命令行覆盖，或清除不再需要的选项。

- **RC-03 · 采纳问题，调整方案**（`4ac8aa7`）。Session 决定访问身份，域名预算决定抓取量。把两者绑定才需要追踪用户是否显式指定了预算。现在 `Settings` 统一提供默认值 0（不限），普通任务和登录任务都适用。初评表中三种情况依次得到 0、0、50。普通任务也取消了原先每域 50 页的默认限制，任务总预算仍然生效。
- **RC-04 · 已采纳**（`04bbc6b`）。省略参数时继承，传值时替换，空字符串清除。换种子时保留原域名限制，避免意外扩大范围。若确实要解除限制，传 `--allowed-domains ""`。清除 `--session ""` 后，必须登录的操作仍会查找默认文件。
- **RC-08 · 已采纳**（`ada6cfb`、`f65938c`）。`--save-preset` 与 `preset save --from-task` 使用同一组字段。日志级别随任务保存，模型、推理强度和并发数由新任务的运行环境提供。恢复任务需要保留这些运行参数，因此单独声明检查点字段。两者都不保存 API Key。检查点仍为第 3 版，解码时严格检查版本和字段集合，后续改变恢复字段时仍需评估版本。
- **RC-10 · 已采纳**（`3c72470`、`f65938c`）。保留一个 `Settings`，只让显式标注的字段从环境和 `.env` 读取。这样即使 shell 中存在 `SEEDS=https://example.org`，解析任务种子前也不会尝试把它当作 JSON。新增字段默认不从环境读取，也不进入预设或检查点。

### 任务边界与启动校验

- **RC-01 · 已采纳**（`94277a3`）。由 Frontier 统一执行任务的域名限制。种子和后续发现的链接共用入队检查，恢复时也从任务配置构建 Frontier。这样新增链接来源时无需调用方逐个传递限制。
- **RC-02 · 已采纳**（`b7af807`、`ada6cfb`）。抓取和模型并发数至少为 1，抓取器只接受 `http` 或 `browser`。初评示例中的 `fetch_concurrency` 现在属于运行配置，写入预设会被拒绝。单独传入 `fetcher: "wrong"` 也会在启动前失败。
- **RC-06 · 已采纳**（`7591b73`）。同一条命令显式指定 `--platform reddit` 和 `--no-expand-seeds` 时直接报错，参数顺序不影响结果。保留否定开关，因为用户需要在单次运行中关闭从预设或环境继承的扩展设置。

### Session 与维护成本

- **RC-05 · 部分采纳**（`5814ed1`）。提示说明 `--force` 会替换整个文件，由用户决定是否追加。缺少某个平台的有效登录信息，并不能说明文件里其他平台的数据也可以丢弃。默认命令遇到同名文件仍会拒绝覆盖，未实现按文件内容生成不同修复命令。
- **RC-07 · 保留现状**。两个入口共用 `resolve_sessions` 和 `session_path`，仍各自筛选存在的默认文件。新任务需要判断是否会搜索，恢复任务跳过搜索。例如 Reddit 搜索需要登录，恢复时直接抓取公开帖子则无需为搜索补登录。当前重复的是文件筛选，平台规则已有统一入口。若后续引入更多查找目录或回退顺序，再集中处理路径选择。搜索启用条件与实际执行是否一致仍需关注。
- **RC-09 · 已采纳**（`270362c`）。README 用同一任务说明复用预设会分配新 ID，恢复任务会保留原 ID 和剩余预算。补充任务列表、预设管理、默认登录文件和配置优先级，多文件用法放在进阶说明中。
- **RC-11 · 同意暂缓**。轻量命令仍按需加载依赖。本轮没有测量启动耗时和导入数量，缺少调整导入位置的性能依据。

## 初评背景

2026-12-18 检查了 `origin/master...39581258` 的 15 个提交，涉及 42 个文件。建议合并前先处理 RC-01 至 RC-03。RC-01 是已有问题，可以单独修复。

RC-03、RC-04 和 RC-08 都涉及配置来源。保存预设时，系统把用户指定的值、环境配置和程序推导出的默认值写在一起。重新加载时，程序无法判断哪些值应该重新计算。建议先确定预设保存哪些信息，再调整各个参数的行为。

## 配置如何进入任务

```mermaid
flowchart LR
    subgraph CLI
        run["run._settings"]
        resume["cmd_resume"]
    end
    subgraph config
        preset["preset.load"]
        settings["Settings"]
    end
    flags["CLI 参数"] --> run
    preset --> run --> settings
    env[".env 和环境变量"] --> settings
    settings --> save["preset.save"]
    settings --> goal["Goal.from_settings"]
    settings --> factory["create_crawl"]
    settings --> snapshot["Checkpoint"]
    snapshot --> decode["decode_checkpoint"]
    decode --> resume --> factory
    decode -->|"preset save --from-task"| save
```

## 原始评审意见

### RC-01 · P1 · 待修复 · 2026-12-18 · 域名限制只覆盖种子

[种子入队](../src/crawlme/scheduler/pipelines/crawl.py#L410)时传入了 `allowed_domains`。[处理页面链接](../src/crawlme/scheduler/pipelines/page.py#L300)时只传入了 robots 检查。即使指定 `--allowed-domains example.com`，页面上的外站链接仍可能入队。

建议让整个任务共用同一份域名限制。用包含站内和站外链接的固定页面验证，首次运行和恢复后都只允许站内链接入队。

### RC-02 · P1 · 待修复 · 2026-12-18 · 无效预设能通过校验

[preset.load](../src/crawlme/config/preset.py#L52) 接受了以下输入。

```json
{"prompt": "news", "fetch_concurrency": 0, "fetcher": "wrong"}
```

[PagePipeline](../src/crawlme/scheduler/pipelines/page.py#L90) 创建的信号量没有可用许可，页面处理会一直等待。[抓取器工厂](../src/crawlme/scheduler/pipelines/factory.py#L323)会把未知值当成默认分发模式。

建议在 [Settings](../src/crawlme/config/settings.py) 中要求 fetch 和 LLM 并发数至少为 1，并将 fetcher 限定为 http 或 browser。分别验证环境变量和预设中的错误能在启动前指出具体字段。

### RC-03 · P1 · 待决策 · 2026-12-18 · 预设改变 Session 的默认域名预算

[run](../src/crawlme/cli/run.py#L103) 通过 `model_fields_set` 判断用户是否指定了 `domain_budget`。[preset_dump](../src/crawlme/config/settings.py#L159) 会保存默认值 50。重新加载后，50 就被视为显式配置。

| 输入 | 当前每域预算 | 建议每域预算 |
|---|---|---|
| 直接指定 Session | 0（不限） | 0 |
| 未指定预算的普通任务保存为预设，再指定 Session | 50 | 0 |
| 显式指定预算 50 的任务保存为预设，再指定 Session | 50 | 50 |

建议预设保留用户显式指定的预算，按新任务的 Session 重新计算隐式预算。仅比较字段值与默认值会丢失第三种情况。若要求 `--from-task` 与 `--save-preset` 一致，Checkpoint 也要保留预算是否显式指定的信息。

### RC-04 · P2 · 待决策 · 2026-12-18 · 预设缺少清除配置的方式

[参数合并](../src/crawlme/cli/run.py#L63)时，用新 URL 替换种子会保留原来的域名限制。传入 `--allowed-domains ""` 也会跳过赋值。新种子可能全部被过滤。用户同样缺少明确方式取消预设中的 Session 文件或时间限制。

建议约定省略时继承，传值时替换，明确清除时移除。更换种子时保留已有域名限制，避免意外扩大抓取范围。清除 Session 时还要明确是否允许自动发现。

### RC-05 · P2 · 待修复 · 2026-12-18 · 过期 Session 的修复命令会失败

默认路径已存在且只有过期 Cookie 时，[报错提示](../src/crawlme/cli/report.py#L51)会建议创建同名文件。[session 命令](../src/crawlme/cli/session.py#L57)会拒绝覆盖。

建议区分文件缺失、格式错误和缺少有效平台数据。默认文件已存在时解释替换的影响。若文件还包含其他平台的数据，提示单独创建文件并保留原文件。验证提示中的命令能直接执行。

### RC-06 · P2 · 待修复 · 2026-12-18 · 平台参数覆盖显式关闭选项

`crawl run "news" --platform reddit --no-expand-seeds` 最终仍启用扩展。[run._settings](../src/crawlme/cli/run.py#L71) 在处理平台时强制开启了该选项。建议对同一次命令中显式冲突的参数直接报错，并测试两种参数顺序。

### RC-07 · P2 · 待整理 · 2026-12-18 · Session 查找与搜索条件分散

[run](../src/crawlme/cli/run.py#L98) 和 [resume](../src/crawlme/cli/resume.py#L56) 重复查找默认文件。建议由现有 BrowserSession 复用路径查找逻辑。run 需要考虑搜索，resume 跳过搜索，两者分别决定所需平台。保留显式路径和已保存路径的优先级。

run 还要判断凭证、扩展数量和种子是否允许平台搜索。修改搜索条件时，应同时验证实际搜索与 Session 检查选中的平台一致，尤其是 Reddit 直接抓取与搜索两种情况。

### RC-08 · P2 · 待整理 · 2026-12-18 · 预设与 Checkpoint 共用字段策略

[PRESET_FIELDS](../src/crawlme/config/settings.py#L66) 从 CHECKPOINT_FIELDS 排除两个字段。以后新增恢复专用字段会自动进入预设。建议明确声明共享字段和各自专用字段，测试新增恢复字段不会扩展预设内容。

[decode_checkpoint](../src/crawlme/checkpoint/checkpointer.py#L39) 要求字段集合完全一致。调整字段时需评估版本号，即使新字段有默认值，旧快照仍会被拒绝。本次不安排历史版本迁移。

### RC-09 · P2 · 待补充 · 2026-12-18 · README 缺少新命令和配置规则

[README](../README.md) 需要补充 `crawl list`、预设的保存与管理、默认 Session 路径和配置优先级。用同一个例子说明预设会创建新任务，resume 会继续原任务。Quick Start 只展示默认路径，手动指定多个文件放在进阶用法中。

### RC-10 · P3 · 暂缓 · 2026-12-18 · Settings 的环境变量读取范围

[Settings](../src/crawlme/config/settings.py#L69) 继承 BaseSettings。设置 `SEEDS=https://example.org` 后，即使构造时传入合法的 seeds 列表，环境变量仍会先触发 JSON 解析错误。预设加载也会构造 Settings，读取当前环境。

建议明确哪些字段允许从环境读取，分别测试读取、覆盖和序列化。先保留统一的 Settings，暂不新增配置类。

### RC-11 · P3 · 暂缓 · 2026-12-18 · 延迟导入的维护成本

保留轻量 CLI 命令的延迟加载。[factory](../src/crawlme/scheduler/pipelines/factory.py) 中已有多处局部导入。后续调整前先测量启动耗时和导入模块数量，避免继续分散依赖声明。

## 初评验证范围

2026-12-18 运行了 CLI、Preset、Session、Resume、Factory 和 Frontier 的 220 个定向测试，全部通过。其中两项 Resume 测试需要监听本地端口，在沙箱外重跑通过。

另用临时目录复现了 RC-02、RC-03、RC-04、RC-06 和 RC-10 的配置解析结果。阻塞风险、域名过滤和 Session 修复提示依据代码路径判断。未运行全量测试或真实网站抓取。
