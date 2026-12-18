# feat/run-config 分支评审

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

## 待处理项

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

## 验证范围

2026-12-18 运行了 CLI、Preset、Session、Resume、Factory 和 Frontier 的 220 个定向测试，全部通过。其中两项 Resume 测试需要监听本地端口，在沙箱外重跑通过。

另用临时目录复现了 RC-02、RC-03、RC-04、RC-06 和 RC-10 的配置解析结果。阻塞风险、域名过滤和 Session 修复提示依据代码路径判断。未运行全量测试或真实网站抓取。
