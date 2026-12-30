# Changelog

> **Upgrading from 0.9.0?** Finish any crawls with `http` checkpoints before upgrading. The CLI entry point moved and the `http` fetcher was renamed to `auto`. See the [upgrade steps](cli.md#upgrading-from-090).

## [0.9.0](https://github.com/shixuan/crawl-me-maybe/compare/v0.8.5...v0.9.0) (2026-12-21)


### Features

* **cli:** clear inherited task options with explicit empty arguments ([04bbc6b](https://github.com/shixuan/crawl-me-maybe/commit/04bbc6b898306af42370fc3a09cf24b9a38677b6))
* **cli:** discover matching platform sessions when starting a crawl ([c81d498](https://github.com/shixuan/crawl-me-maybe/commit/c81d498a0151d1450ab571b66688b00c5355dcf2))
* **cli:** extract named presets from task checkpoints and manage local presets ([1da653a](https://github.com/shixuan/crawl-me-maybe/commit/1da653a5fa3432e8c87bd41ec4656d97f3128a46))
* **cli:** list runs with task IDs, local start times and prompt previews ([05a16c4](https://github.com/shixuan/crawl-me-maybe/commit/05a16c4655d3e8c178f9813d9763347c535e66ba))
* **cli:** save resolved crawl options as a new preset before startup ([ee63f08](https://github.com/shixuan/crawl-me-maybe/commit/ee63f085b9fe489f97cc48145e50fafe54b6b3cf))
* **cli:** start crawls from named presets with per-run overrides ([dbe2b34](https://github.com/shixuan/crawl-me-maybe/commit/dbe2b347ab8863d914cd2e8413c0f4ef5af13311))
* **dashboard:** add a navigation drawer and preserve views across routes ([1d4efcc](https://github.com/shixuan/crawl-me-maybe/commit/1d4efccd6b8961f3542eff69c201b51b8abbe8a6))
* **dashboard:** add first-run installation and guide users to new crawls ([1f88c44](https://github.com/shixuan/crawl-me-maybe/commit/1f88c448cbc1d312910d8c4d381afa3840c44a3a))
* **dashboard:** configure models, optional sources and advanced settings ([361e848](https://github.com/shixuan/crawl-me-maybe/commit/361e848534fa63eba3f59d1796891ddf9c0486d3))
* **dashboard:** deduplicate saved results for the selected goal ([32aba1d](https://github.com/shixuan/crawl-me-maybe/commit/32aba1d75af6c4302078ed5a52e472b34abef962))
* **dashboard:** launch crawls with Settings defaults and track jobs ([34a2cbd](https://github.com/shixuan/crawl-me-maybe/commit/34a2cbd02ba7dac99e0f4411a515bc4043614fae))
* **dashboard:** load, save and manage presets in New Crawl ([45bd6e0](https://github.com/shixuan/crawl-me-maybe/commit/45bd6e002db6b61eb8cc8fde9aa5bddb8ef21d55))
* **dashboard:** manage browser sessions and launch local Chrome or Edge ([922cbef](https://github.com/shixuan/crawl-me-maybe/commit/922cbef3e7875850e92ad1f5cb9bc8c722379ef1))
* **dashboard:** monitor crawl progress, stop jobs and resume from checkpoints ([102ee29](https://github.com/shixuan/crawl-me-maybe/commit/102ee29005fa4b9b568d02372ea7aeb5e3b8db93))
* **dashboard:** replay saved pages with the selected goal ([128fbf6](https://github.com/shixuan/crawl-me-maybe/commit/128fbf683053370ff6ecc24fbfc61ef10004d389))
* effortless web ui ([36cb028](https://github.com/shixuan/crawl-me-maybe/commit/36cb028ed57e87850c194bc2e83b77cb66447ed0))
* **resume:** reuse platform session lookup when checkpoints have no session ([4fa1acb](https://github.com/shixuan/crawl-me-maybe/commit/4fa1acbee56a397939b6893c675902335ae93cf3))
* **session:** default browser captures to platform files under .crawlme ([c443cb4](https://github.com/shixuan/crawl-me-maybe/commit/c443cb4382b7db3727b46b4299b7d1c5f0e9c9c3))


### Fixes

* **analysis:** distinguish requirements from optional fields ([d7f66a2](https://github.com/shixuan/crawl-me-maybe/commit/d7f66a2a75930a2b3fda71b6c0d917d529f0ee20))
* **analysis:** validate quotes against visible evidence ([c5b8ae6](https://github.com/shixuan/crawl-me-maybe/commit/c5b8ae6b57b72a8ad692b097aa5927f9c3db24cd))
* **cli:** explain how to replace an existing session with --force ([5814ed1](https://github.com/shixuan/crawl-me-maybe/commit/5814ed17f95ccf19c7afaf30801a7ff96eb11e59))
* **cli:** reject explicit platform search with expansion disabled ([7591b73](https://github.com/shixuan/crawl-me-maybe/commit/7591b73753a5bcf1e69424d17945d7eb9ef8622a))
* **config:** exclude task inputs from environment and dotenv sources ([3c72470](https://github.com/shixuan/crawl-me-maybe/commit/3c72470a9db960986707447647bad82082a3f5de))
* **config:** reject invalid fetchers and nonpositive concurrency before startup ([b7af807](https://github.com/shixuan/crawl-me-maybe/commit/b7af807f58238f1f476cbd782e8fed2680df8c95))
* **dashboard:** clarify resume session choices and keep result links readable ([5e29626](https://github.com/shixuan/crawl-me-maybe/commit/5e29626a279edfd60f7add5fc06f4d77b1f58b84))
* **dedup:** honor the requested grouping ([f0e5497](https://github.com/shixuan/crawl-me-maybe/commit/f0e5497bd406b0549a300279169e9bf1d92048ae))
* **frontier:** apply task domain scope to seeds and discovered links ([94277a3](https://github.com/shixuan/crawl-me-maybe/commit/94277a34775fa14280c704fed4b6c43447779b79))
* **frontier:** keep new items eligible after clock rollback ([3958125](https://github.com/shixuan/crawl-me-maybe/commit/39581258694b7b3ca241643a0768d9eb578e8656))
* improve relevance classification, goal-driven grouping and evidence validation ([aee7d2e](https://github.com/shixuan/crawl-me-maybe/commit/aee7d2e44b16ccbc21208a2b705036015811ca69))


### Changed

* align preset and session modules and move session capture out of the CLI ([ef47bd0](https://github.com/shixuan/crawl-me-maybe/commit/ef47bd0308635365c02b09e4fb89b38eee8eac68))
* **checkpoint:** share snapshot decoding and allowlist persisted settings ([e57e310](https://github.com/shixuan/crawl-me-maybe/commit/e57e310127d4b768a72a5ebaeef2ef6843c87948))
* **cli:** load command dependencies on demand ([4584b14](https://github.com/shixuan/crawl-me-maybe/commit/4584b140d9bce79650ecafaebeb5182cc5e66737))
* **config:** build crawl goals and execution options from Settings ([d4d955e](https://github.com/shixuan/crawl-me-maybe/commit/d4d955ecbaa15a059cef2766412afe93698a36c3))
* **config:** centralize crawl defaults and remove session-dependent domain limits ([4ac8aa7](https://github.com/shixuan/crawl-me-maybe/commit/4ac8aa7000612fd840d17a141e55aad816d1e227))
* **config:** derive environment, preset and checkpoint fields from annotations ([94babcd](https://github.com/shixuan/crawl-me-maybe/commit/94babcd9193e232c5c761a6a740d556e97129b8c))
* **config:** move Settings into the config package ([c1434f5](https://github.com/shixuan/crawl-me-maybe/commit/c1434f5616ff71381c0ac777779a26b974db91e7))
* **preset:** save resolved task options including log level and exclude runtime settings ([ada6cfb](https://github.com/shixuan/crawl-me-maybe/commit/ada6cfb9de7c4fc8107483cc95be48a5b7686b5b))
* **scheduler:** isolate pipeline construction dependencies ([259644a](https://github.com/shixuan/crawl-me-maybe/commit/259644a88d321289698aa0b81915097ff419fd54))
* **seeds:** resolve seed URLs and domain scope once before discovery ([2215f2b](https://github.com/shixuan/crawl-me-maybe/commit/2215f2be93effa5d9523341aa66dc430efaaa3c3))

## [0.8.5](https://github.com/shixuan/crawl-me-maybe/compare/v0.8.4...v0.8.5) (2026-12-17)


### Features

* dashboard adaptation for mobile devices ([c4cefe6](https://github.com/shixuan/crawl-me-maybe/commit/c4cefe6457a0beb12c8e7da9def5f83a895169e5))
* **dashboard:** adapt controls for mobile ([f1407c7](https://github.com/shixuan/crawl-me-maybe/commit/f1407c72002966a13a36eb47ef026c70de77f226))
* **wizard:** guide browser login and allow individual setup steps ([38292a7](https://github.com/shixuan/crawl-me-maybe/commit/38292a7065d3c4db32008051f5869d61eef94b9a))


### Fixes

* **cli:** check sessions before crawling ([4220f9f](https://github.com/shixuan/crawl-me-maybe/commit/4220f9f88a6f25c818b53997f5b2545150b49862))
* **cli:** match login failures to session files ([7c1db41](https://github.com/shixuan/crawl-me-maybe/commit/7c1db41ff909bca0115fdcdead3d4652009f245e))


### Changed

* **browser:** centralize Playwright lifecycle management ([41ea0bf](https://github.com/shixuan/crawl-me-maybe/commit/41ea0bf83d250b9d1fff654e5490d2111ee06f64))
* **dashboard:** separate data access, result processing and UI modules ([b552f6a](https://github.com/shixuan/crawl-me-maybe/commit/b552f6a03edeffab6eccadc0f799440ac40e570f))
* **platforms:** define session requirements by operation ([09b272b](https://github.com/shixuan/crawl-me-maybe/commit/09b272b6ee1122094458140a1ff3fa85914cccaf))
* session loading ([560663c](https://github.com/shixuan/crawl-me-maybe/commit/560663c3e8f3a273834f973ed2433a0d9010d7a2))
* **session:** identify platform sessions ([1b2625a](https://github.com/shixuan/crawl-me-maybe/commit/1b2625a33109831e4a745551a326e35430a45869))

## [0.8.4](https://github.com/shixuan/crawl-me-maybe/compare/v0.8.3...v0.8.4) (2026-12-09)


### Features

* **dashboard:** compare sources across runs ([36d1591](https://github.com/shixuan/crawl-me-maybe/commit/36d1591ff894f6804f398df59e21fdb0503a4d34))


### Fixes

* crawl reliability and limit replay reads ([eaaeef2](https://github.com/shixuan/crawl-me-maybe/commit/eaaeef26d2d64d2eb9f710fbfd0beb9f69c95c53))
* **frontier:** enforce per-domain limits ([e974e57](https://github.com/shixuan/crawl-me-maybe/commit/e974e5743ef140952c536cfca0429de559f97f63))
* **storage:** isolate simultaneous runs ([387313f](https://github.com/shixuan/crawl-me-maybe/commit/387313fe615445eb94289d6036c2fbbe97701a53))
* **storage:** report queued write errors ([df4203c](https://github.com/shixuan/crawl-me-maybe/commit/df4203cfe2fda3f89e5fe33a24d4ee177b5f3cdf))
* **test:** unreliable elapsed time check ([eac7530](https://github.com/shixuan/crawl-me-maybe/commit/eac7530fd296aff976dd6653fc7019f16427fe2d))


### Changed

* **dashboard:** split browser modules ([760e97b](https://github.com/shixuan/crawl-me-maybe/commit/760e97bdb95f371f72d2c383f3d59785fac72f57))


### Performance

* **replay:** read only requested pages ([e10477d](https://github.com/shixuan/crawl-me-maybe/commit/e10477dd2eff9be0012cc3636725bc1a594f41e4))

## [0.8.3](https://github.com/shixuan/crawl-me-maybe/compare/v0.8.2...v0.8.3) (2026-12-03)


### Features

* **wizard:** select models from the LiteLLM catalog ([4270ebb](https://github.com/shixuan/crawl-me-maybe/commit/4270ebb1cf2bde5f6ff48d305f4dd55d503c0e82))


### Fixes

* **ci:** lint ([39dcbfe](https://github.com/shixuan/crawl-me-maybe/commit/39dcbfeee90e6a6e6a7c8705df7342a07a591956))
* **wizard:** save settings before install ([6d777a6](https://github.com/shixuan/crawl-me-maybe/commit/6d777a6dca9902067d9488a1842f964a85572a71))


### Changed

* **platforms:** share session metadata ([3f4467a](https://github.com/shixuan/crawl-me-maybe/commit/3f4467aa096c6992315cc31ba7f5a5581ef2daab))


### Chores

* add setup wizard ([3abc939](https://github.com/shixuan/crawl-me-maybe/commit/3abc939d24d997d67b135cf6ed4b15fed881d7bc))

## [0.8.2](https://github.com/shixuan/crawl-me-maybe/compare/v0.8.1...v0.8.2) (2026-11-25)


### Fixes

* **analysis:** preserve explicit negative field values ([be13f60](https://github.com/shixuan/crawl-me-maybe/commit/be13f60f71670b8272ead81acb357eb1c34699da))
* **analysis:** validate ISO endpoints against numeric date evidence ([31c9d4e](https://github.com/shixuan/crawl-me-maybe/commit/31c9d4e2bf5d237e9cbfadec05f37b930b66f1aa))
* **dedup:** retry overlapping groups without discarding settled results ([9ae7386](https://github.com/shixuan/crawl-me-maybe/commit/9ae7386335bd36bc161c43ca9591a952be79d6cb))
* **fetch:** retry browser DNS failures ([1ba4bf3](https://github.com/shixuan/crawl-me-maybe/commit/1ba4bf309f5f7e5084ddb4ce9b05d3e67ee84f94))
* **runtime:** include startup in the crawl time budget ([f3c75bf](https://github.com/shixuan/crawl-me-maybe/commit/f3c75bfea4086bd18b6fc31795b922416899e0b4))
* **scheduler:** preserve monitor cancellation ([957593c](https://github.com/shixuan/crawl-me-maybe/commit/957593c39a43a0f7987854a89515d3756a5642f8))


### Changed

* **analysis:** isolate result validation ([64fa59e](https://github.com/shixuan/crawl-me-maybe/commit/64fa59eb18dab6f82e53f5846e5c0a7d592b9a9d))

## [0.8.1](https://github.com/shixuan/crawl-me-maybe/compare/v0.8.0...v0.8.1) (2026-11-19)


### Features

* refine reddit search ([44246fe](https://github.com/shixuan/crawl-me-maybe/commit/44246fef80fc7c05c63a5b3f172dd8e453912dd5))
* **session:** export from external browsers ([6bebc66](https://github.com/shixuan/crawl-me-maybe/commit/6bebc6616b04f66c5e6042e1a8ce230fdd922fdd))
* **session:** merge multiple session files ([2b701e1](https://github.com/shixuan/crawl-me-maybe/commit/2b701e16f1b9fd0556024dd6777c8ba7b4173682))


### Fixes

* **reddit:** parse search result cards ([316944f](https://github.com/shixuan/crawl-me-maybe/commit/316944f8fd5d230042d4f3c0fee602b5f463c871))


### Changed

* **frontier:** unify budget checks ([76fa7a7](https://github.com/shixuan/crawl-me-maybe/commit/76fa7a71b855ea9a12c2e1e501f0ac7f05233e05))
* **seeds:** separate seed discovery ([01ea747](https://github.com/shixuan/crawl-me-maybe/commit/01ea747c586d75f9db33e9afd9d3b95c6615ebf9))


### Chores

* release 0.8.1 ([1399f70](https://github.com/shixuan/crawl-me-maybe/commit/1399f70f090da6fb712d0f08e5c3fa4b32819901))

## [0.8.0](https://github.com/shixuan/crawl-me-maybe/compare/v0.7.3...v0.8.0) (2026-11-18)


### Features

* expand through platform search ([74cfe66](https://github.com/shixuan/crawl-me-maybe/commit/74cfe66ef7c1b853f3ad4399e1a36f13c6cbd700))
* **seeds:** configure search query count ([697f525](https://github.com/shixuan/crawl-me-maybe/commit/697f52561b6d7b195c829d84bdf459577085dc29))
* **seeds:** expand without initial seeds ([477af35](https://github.com/shixuan/crawl-me-maybe/commit/477af35620c2c2415f3df1e325577304ca65f422))


### Fixes

* **session:** scope warnings and allow reddit ([f46e9e9](https://github.com/shixuan/crawl-me-maybe/commit/f46e9e9e97970affeb36405fd4d55744107cd1cb))

## [0.7.3](https://github.com/shixuan/crawl-me-maybe/compare/v0.7.2...v0.7.3) (2026-11-09)


### Fixes

* **analysis:** require time outcomes ([2eddae9](https://github.com/shixuan/crawl-me-maybe/commit/2eddae94da87424df11176173d60d852266e0ad4))
* **dedup:** retain sources and validate refs ([596de5f](https://github.com/shixuan/crawl-me-maybe/commit/596de5f749efb57981324616248796efef17b9a1))
* **prompts:** preserve item boundaries ([345ea99](https://github.com/shixuan/crawl-me-maybe/commit/345ea99d66bc5f4d8ee35b12e1a8ec0698b005d8))


### Changed

* clarify runtime state and result grouping ([5a64849](https://github.com/shixuan/crawl-me-maybe/commit/5a6484959ff07143f6a9d7e5847691073c0a1e09))
* clarify storage and reports ([b338ea3](https://github.com/shixuan/crawl-me-maybe/commit/b338ea3fa70f91b620460bb56f3c3767007fe3ee))
* declare factory dependencies ([ae81c4f](https://github.com/shixuan/crawl-me-maybe/commit/ae81c4f1796dacee9e04f585b5a4b901e47408ce))
* type page state in runtime ([6a9e404](https://github.com/shixuan/crawl-me-maybe/commit/6a9e404fb8fb415ce0c36d629176e2bc82c7d951))

## [0.7.2](https://github.com/shixuan/crawl-me-maybe/compare/v0.7.1...v0.7.2) (2026-10-17)


### Fixes

* allow concurrent browser fetches ([1cc4caa](https://github.com/shixuan/crawl-me-maybe/commit/1cc4caad7ea292f155d92a71b34e2191a241943a))
* allow concurrent browser fetches ([cb51680](https://github.com/shixuan/crawl-me-maybe/commit/cb51680ccac7342d34ed66b501c5b0f688e19ade))
* capture Instagram GraphQL responses ([92208dc](https://github.com/shixuan/crawl-me-maybe/commit/92208dcf735cb52511811c70b54681e097c7196d))
* crawl resume ([01a609b](https://github.com/shixuan/crawl-me-maybe/commit/01a609b79667f3e2bee7af0c1baa4a926e1b5483))
* explain irrelevant page verdicts ([39e3ed1](https://github.com/shixuan/crawl-me-maybe/commit/39e3ed12853fefb85174b248339b9ef2fc5811aa))
* hide dashboard relevance scores ([6228ba7](https://github.com/shixuan/crawl-me-maybe/commit/6228ba7a997f456409ee537ebcf150861f39964c))
* instagram feed capture ([e15eb88](https://github.com/shixuan/crawl-me-maybe/commit/e15eb884b6a5bd90178b80a8d2fb7ca73338e891))
* rename checkpoint storage ([e9f1b25](https://github.com/shixuan/crawl-me-maybe/commit/e9f1b25a594b8327b6b901a3baaba246c10a84c3))
* restore reports after resume ([c725dc8](https://github.com/shixuan/crawl-me-maybe/commit/c725dc818a0af891fb38391d94d463398a1a2b6f))
* restore reports after resume ([affc4e7](https://github.com/shixuan/crawl-me-maybe/commit/affc4e7cc87d28a0a26452c31adb511070f5ca3f))
* **runtime:** resume from checkpoints ([7a0d847](https://github.com/shixuan/crawl-me-maybe/commit/7a0d847e810b1d549728744f3a1c5603f23458bb))
* skip analysis before publication cutoff ([b7765c9](https://github.com/shixuan/crawl-me-maybe/commit/b7765c9d18920800d631115f9de25e397686cf8c))
* stop crawls on fatal errors ([825e799](https://github.com/shixuan/crawl-me-maybe/commit/825e799d15a0c34730f6aa7dc0aaab57a3817ad6))
* stop crawls on persistent provider errors ([437dca3](https://github.com/shixuan/crawl-me-maybe/commit/437dca3b994af787ac55529fd416f710fb0bed6a))
* stop on persistent provider errors ([9a42574](https://github.com/shixuan/crawl-me-maybe/commit/9a425749fb83761a0e29645b5bd402980e2afc8b))


### Changed

* decouple engine from business pipelines ([e1d695b](https://github.com/shixuan/crawl-me-maybe/commit/e1d695b508ac5bb69fd58f81478ed3eda1548599))
* decouple engine from crawl pipelines ([0c73740](https://github.com/shixuan/crawl-me-maybe/commit/0c73740bf5b560692f5e3b21c7f7ac8dbdbfb89a))
* decouple stop notifications ([050b5e1](https://github.com/shixuan/crawl-me-maybe/commit/050b5e14afa2de277061826971c9d7fe4af13fa7))
* engine pipelines and module boundaries ([eb49506](https://github.com/shixuan/crawl-me-maybe/commit/eb495061ef43a05538bfc3adfc0c484f0379dc94))
* **engine:** run stages in pipelines ([b2bae8d](https://github.com/shixuan/crawl-me-maybe/commit/b2bae8d562b573a9c8418291f842f870ed158c71))
* generalize runtime model names ([e518b73](https://github.com/shixuan/crawl-me-maybe/commit/e518b732a013d9e04d543dccf89a7a74b4d5a433))
* let page pipeline own analysis lifecycle ([88d2256](https://github.com/shixuan/crawl-me-maybe/commit/88d225675e71f7aa449e0e0275d60a78fde68374))
* place models with their owners ([ae2d7b6](https://github.com/shixuan/crawl-me-maybe/commit/ae2d7b6607a3aee25fcbc0398cc420ca1f67834e))
* share pipeline execution ([590745b](https://github.com/shixuan/crawl-me-maybe/commit/590745bab5755124eb9c2b6044f93b7e5eab3fd6))
* share publication date checks ([5e0cea2](https://github.com/shixuan/crawl-me-maybe/commit/5e0cea27f6b7cbebf2183edac8ceac8b36935ca4))
* simplify module interfaces ([522c995](https://github.com/shixuan/crawl-me-maybe/commit/522c9955fe15c209eab6a934a7a246ca9611a46f))

## [0.7.1](https://github.com/shixuan/crawl-me-maybe/compare/v0.7.0...v0.7.1) (2026-10-09)


### Fixes

* **analysis:** extract independent items ([e913464](https://github.com/shixuan/crawl-me-maybe/commit/e9134641c124cd94090bbfe5b640d75ae244ef23))
* **config:** split goal and seed reasoning effort ([74ecd54](https://github.com/shixuan/crawl-me-maybe/commit/74ecd54b47aebdcfa95f7155d22b0be68914232a))
* **dashboard:** restore verdicts and set defaults ([8bfda5d](https://github.com/shixuan/crawl-me-maybe/commit/8bfda5d8be9d141eadfc2583cad1884487a98ee4))
* **engine:** stabilize pause and resume ([67e37d9](https://github.com/shixuan/crawl-me-maybe/commit/67e37d90e104c4a9da99380fa6309cc3c73a0930))
* **engine:** supervise failures and shutdown ([e5c67d9](https://github.com/shixuan/crawl-me-maybe/commit/e5c67d95cfb7cee86383694aa927b72af68cd36a))
* **frontier:** preserve state across restore ([a425f82](https://github.com/shixuan/crawl-me-maybe/commit/a425f829e4755cf7dd7f1ca8c30cdd9298c3f5d1))
* one post contains multiple target items ([70f1400](https://github.com/shixuan/crawl-me-maybe/commit/70f14003373ff0a223eaae3f7596b00753d577b5))
* **queue:** order candidates by aging ([c5e4f5c](https://github.com/shixuan/crawl-me-maybe/commit/c5e4f5c8c8db8283dc7f55b7a9ecc7e82a567d5c))
* **replay:** honor LLM concurrency ([4e36447](https://github.com/shixuan/crawl-me-maybe/commit/4e36447bc355195d0a187e4ddb1869057b4dadc7))
* **results:** display and count items ([dae7461](https://github.com/shixuan/crawl-me-maybe/commit/dae74617b5947a16ca4cffdd3a3a0fcbdd70af9c))
* **runtime:** retain pages only for active consumers ([8ca5cac](https://github.com/shixuan/crawl-me-maybe/commit/8ca5cac25439104ebee0bf3bc3148ce2d113e059))
* stabilize crawl lifecycle and frontier restoration ([8f1fd6b](https://github.com/shixuan/crawl-me-maybe/commit/8f1fd6b3a0da21d0b5ae0c215ca11a52a4aea46e))
* **storage:** persist and dedup items ([c9cbb82](https://github.com/shixuan/crawl-me-maybe/commit/c9cbb82f32a50c0119e2edd49881a8873f3d1a45))

## [0.7.0](https://github.com/shixuan/crawl-me-maybe/compare/v0.6.0...v0.7.0) (2026-10-07)


### Features

* **logging:** color logs by stage ([a6ce0c5](https://github.com/shixuan/crawl-me-maybe/commit/a6ce0c5efe5d64d2063a694c6ef0401386dbf4d2))


### Fixes

* **analysis:** validate split date evidence and retry corrections ([d8a760a](https://github.com/shixuan/crawl-me-maybe/commit/d8a760a8447eb54214fb528f84dd1e661590f0b3))
* dedup and time policy bugs ([3c4089a](https://github.com/shixuan/crawl-me-maybe/commit/3c4089a136a935f145f8b9a9f2104f6cfb744f4b))
* **dedup:** group only latest analyses with compact input ([0a7f6f5](https://github.com/shixuan/crawl-me-maybe/commit/0a7f6f5724f17608b6eaf10fa639b91507b1f8af))
* **dedup:** retry invalid grouping responses with feedback ([e6d7378](https://github.com/shixuan/crawl-me-maybe/commit/e6d7378d1d154ffcd3dfd77527fa08cce4944ab4))
* **time:** preserve expiry dates and hide past results by default ([2e08e6d](https://github.com/shixuan/crawl-me-maybe/commit/2e08e6de2d4577e168e378b5e3592b2e8bbbd9cf))


### Changed

* **logging:** render stage activity with Rich ([fe073d8](https://github.com/shixuan/crawl-me-maybe/commit/fe073d8a3f3d5f3a43f861f256afc706da7dd506))

## [0.6.0](https://github.com/shixuan/crawl-me-maybe/compare/v0.5.1...v0.6.0) (2026-10-04)


### Features

* **cli:** deduplicate stored analyses with shared grouping pipeline ([39191ee](https://github.com/shixuan/crawl-me-maybe/commit/39191ee7a9b6e62df0a757b81a6131acaaad52c6))
* **dedup:** group analyzed results with source cards and usage reporting ([49cd408](https://github.com/shixuan/crawl-me-maybe/commit/49cd40870becf6696ffb84eb9bbebe57415fe1fc))
* deduplicate results ([fe874cb](https://github.com/shixuan/crawl-me-maybe/commit/fe874cb8623f22fc1d46967d7b0bf1de56971ec6))
* **time:** infer goal time policy independently of extracted fields ([c4d908c](https://github.com/shixuan/crawl-me-maybe/commit/c4d908c294647a8bd01047c6298caafccb672f6b))


### Fixes

* **crawl:** enforce shared stage policies ([e784129](https://github.com/shixuan/crawl-me-maybe/commit/e784129818fc170b0f2fa6fb5fbb301b83cf67f1))
* **dedup:** use English overviews and compact card labels ([8f7e397](https://github.com/shixuan/crawl-me-maybe/commit/8f7e3971af3dcc2dbe6ba831ab91537c89446b51))


### Changed

* decoupling ([2b67a82](https://github.com/shixuan/crawl-me-maybe/commit/2b67a82b97563b4e438382e3aea6f089d9d9ccc1))
* **dedup:** keep grouping workflow in grouper module ([eb72c7b](https://github.com/shixuan/crawl-me-maybe/commit/eb72c7bb436e1e5a21100e3100507d915f78b030))
* isolate query and queue access ([bb9641c](https://github.com/shixuan/crawl-me-maybe/commit/bb9641cae15c0dca5f5fec0562339fb0ea7da519))
* **prompts:** centralize prompts and remove manual version tracking ([9ceb307](https://github.com/shixuan/crawl-me-maybe/commit/9ceb3077181535642ca18c6654fc37d18a01bee5))
* promtps management ([f9ce121](https://github.com/shixuan/crawl-me-maybe/commit/f9ce1216eeaace45e010044a9d8645d82b9a6aef))
* rename seed enhancer to expander ([84a8f00](https://github.com/shixuan/crawl-me-maybe/commit/84a8f00df66c295a5a23b9346c0b78371bf14c09))

## [0.5.1](https://github.com/shixuan/crawl-me-maybe/compare/v0.5.0...v0.5.1) (2026-09-20)


### Fixes

* **dashboard:** isolate run loading from filter updates ([7aaf8fc](https://github.com/shixuan/crawl-me-maybe/commit/7aaf8fc3083b35ef56f4e9a335afa7849a05af15))
* date time windows mismatch ([ca00b43](https://github.com/shixuan/crawl-me-maybe/commit/ca00b4302fd95a29032cfdb3520b075d177fc112))
* extract Instagram page text through platform adapters ([ee0d8dd](https://github.com/shixuan/crawl-me-maybe/commit/ee0d8dde49a885251eff941be594faf9f63a3a23))
* ig carousel candidates ([2aa854d](https://github.com/shixuan/crawl-me-maybe/commit/2aa854d217efe9f3fee7e130d15b38bc85e125e7))
* include final crawl report in run logs ([928462d](https://github.com/shixuan/crawl-me-maybe/commit/928462d94dee8c982fbab250b3770a308939b5f5))
* keep Instagram carousel media within parent posts ([c523a60](https://github.com/shixuan/crawl-me-maybe/commit/c523a605eee5c7c2f5957e5884341b52b8f05f9a))
* **pioneer:** refresh goal prompt date ([4e73d2b](https://github.com/shixuan/crawl-me-maybe/commit/4e73d2bcf6c33d8597e4d60157812673d06c5a3b))
* refresh goal prompt date ([307acdf](https://github.com/shixuan/crawl-me-maybe/commit/307acdfe220805a6ce2b516dca1e63786d2c5b11))
* validate and preserve event dates ([d3dcdbe](https://github.com/shixuan/crawl-me-maybe/commit/d3dcdbeffe50f3de1e537185f142becd371c6e6e))


### Changed

* centralize runtime state ([3a6785c](https://github.com/shixuan/crawl-me-maybe/commit/3a6785ccc59ef11241289c745bc2190501ad3482))
* engine.py ([b710fb8](https://github.com/shixuan/crawl-me-maybe/commit/b710fb8cdce4c7639cfb7b20995c6357e07237c4))
* persistance files ([3dcbf79](https://github.com/shixuan/crawl-me-maybe/commit/3dcbf7939aac57792b39bd3072fb5f5d34b7f5d1))
* **scheduler:** separate persistence worker ([c7dcdbd](https://github.com/shixuan/crawl-me-maybe/commit/c7dcdbd148ae113e2e00f3580c7a573ded9bf91e))
* separate analysis discovery and platform adapters ([b7eb019](https://github.com/shixuan/crawl-me-maybe/commit/b7eb0195f587fe6ff3bbca1f26f0ab05f60d08ea))
* separate scheduler workers ([917ae51](https://github.com/shixuan/crawl-me-maybe/commit/917ae511863110477a67f6a8db1f6fde45ef3ebd))
* **storage:** flatten module layout ([1f257c3](https://github.com/shixuan/crawl-me-maybe/commit/1f257c33da5224c4ae65e57248119f31e346085b))

## [0.5.0](https://github.com/shixuan/crawl-me-maybe/compare/v0.4.1...v0.5.0) (2026-09-12)


### Features

* **analyzer:** drop HUB and the links it endorsed ([9115ab5](https://github.com/shixuan/crawl-me-maybe/commit/9115ab57589453c0f346b6bdf8a562f70be03151))
* **analyzer:** read the dates a page gives for what it describes ([7d947a8](https://github.com/shixuan/crawl-me-maybe/commit/7d947a89e488594e8fcf87d9d90d200ad0e4e17c))
* **analyzer:** stop at the verdict on a page it discards ([4a81c69](https://github.com/shixuan/crawl-me-maybe/commit/4a81c694543e385991e776f6e87dd6d49abfa351))
* **cli:** group results by whether they have run out ([d0a8ed8](https://github.com/shixuan/crawl-me-maybe/commit/d0a8ed85fa696e8f123698663b7d506b3ccd25b8))
* **cli:** take a window for how far ahead still counts as open ([5b92ace](https://github.com/shixuan/crawl-me-maybe/commit/5b92acedc5cb0959642a3cf8b408ae57890fa7ee))
* **dashboard:** group results by when they run ([3cae049](https://github.com/shixuan/crawl-me-maybe/commit/3cae0498260c34e7e9025fcf7a2b982f9c984d91))
* **llm:** name the thinking effort once, translate it per model ([169b4a0](https://github.com/shixuan/crawl-me-maybe/commit/169b4a04989e18be6f24b6c186dcca44ff31a6b4))
* **pioneer:** propose extra seeds and verify them ([1fa5e4c](https://github.com/shixuan/crawl-me-maybe/commit/1fa5e4c8e3e2bb242ad8686a2ccae188724bfabb))
* seed enhancement ([42a5ac2](https://github.com/shixuan/crawl-me-maybe/commit/42a5ac2442bf74478376839208851250596e727b))
* support date window ([f91feb5](https://github.com/shixuan/crawl-me-maybe/commit/f91feb5918a27b6c8396f895b028e8ec6d79d7df))


### Fixes

* **cli:** say how much of each proposed seed was read ([ab9f155](https://github.com/shixuan/crawl-me-maybe/commit/ab9f1553c4202c33e5da7293f88193eb87deb7cf))
* **cli:** split the token bill by stage and fix the report's order ([40e8ad7](https://github.com/shixuan/crawl-me-maybe/commit/40e8ad7082557871eddd65e356e342f8d23a5297))
* **dashboard:** declared verdict order ([e1a1a56](https://github.com/shixuan/crawl-me-maybe/commit/e1a1a56ce0bea8277bd49e6bfedbc8ab3a0eeafa))
* **dashboard:** stop the controls reflowing and the date drifting ([8d3c257](https://github.com/shixuan/crawl-me-maybe/commit/8d3c257e49575d2137a51d48996cdee11cb242bc))
* **digest:** drop a block that only repeats the one before it ([2d326fe](https://github.com/shixuan/crawl-me-maybe/commit/2d326fed9b2c594cd56074069e03e4faa3d3bdea))
* **digest:** keep the answer that has the posts ([43a8a2a](https://github.com/shixuan/crawl-me-maybe/commit/43a8a2ad3e2469e66218f2df79109e45e4699535))
* **llm:** think less on an empty reply ([d22d52b](https://github.com/shixuan/crawl-me-maybe/commit/d22d52bc40ec01671586c5bd94731fedf60d9176))
* **logging:** keep startup lines until the run file exists ([57c3538](https://github.com/shixuan/crawl-me-maybe/commit/57c3538721bdd75a7656ff0a7f01dcbaa12d9aec))
* **logging:** say every item at INFO, count it at DEBUG ([7036eee](https://github.com/shixuan/crawl-me-maybe/commit/7036eee46eb64e54fb5ad922582be57a3a6f63fb))
* **pioneer:** age a waiting item once, not every pass ([8549cde](https://github.com/shixuan/crawl-me-maybe/commit/8549cdec472e6ed684bc6a49d749e2f00d6a771f))
* **pioneer:** ask a proposal only what one fetch can settle ([85b19be](https://github.com/shixuan/crawl-me-maybe/commit/85b19bef96a555e0e80502f6dceaee453d9d5c48))
* **pioneer:** show the ranker what analysis found, not the head tag ([d4ed97b](https://github.com/shixuan/crawl-me-maybe/commit/d4ed97b57e275133b735c274a27d8ec15ead9953))
* **ranker:** judge the analyzer's goal ([7a44e6a](https://github.com/shixuan/crawl-me-maybe/commit/7a44e6a98606d8d7e8fd54e1528939d2fd996e23))
* **scheduler:** end the run when a pump dies ([e55f5f4](https://github.com/shixuan/crawl-me-maybe/commit/e55f5f496b08cb2b7148f8dc95a87d7adcfa96af))
* **scheduler:** make a stop mean what it says ([cd87a4b](https://github.com/shixuan/crawl-me-maybe/commit/cd87a4bb1cf7c0c3837bf8a06ea9bfb68c2e66f3))
* **scheduler:** retire a source, not the whole run ([4192314](https://github.com/shixuan/crawl-me-maybe/commit/4192314a5251f17f76e28d49e81ae3549e6a10e7))
* **scheduler:** stop fetching past what analysis can take ([94fe559](https://github.com/shixuan/crawl-me-maybe/commit/94fe55910a00582235c58e540f13b9245920102c))
* **storage:** keep the dates an analysis read ([29c045c](https://github.com/shixuan/crawl-me-maybe/commit/29c045c00d36988950c05d2ccdba17314eebd794))


### Changed

* **logging:** make INFO a sentence, not a measurement ([0e99450](https://github.com/shixuan/crawl-me-maybe/commit/0e99450055fda29761e9f1a38ed660b003854725))
* one shape for counting, one rule for logging ([1f1bf9f](https://github.com/shixuan/crawl-me-maybe/commit/1f1bf9f63349ad0bc0edd0924e798b3675a5b37c))
* **state:** one funnel per seed, not five counters ([5821fb6](https://github.com/shixuan/crawl-me-maybe/commit/5821fb6082208644b9e6d367c3220ce94f6bd524))
* **state:** one record per page, not four maps ([227f887](https://github.com/shixuan/crawl-me-maybe/commit/227f8872eb13ae2f8725fdb7d6a2bc13dff18de3))
* **state:** split the run's state by who reads it ([0f925db](https://github.com/shixuan/crawl-me-maybe/commit/0f925db7cf1494266979e74bf70b6a183081db24))


### Performance

* save token usage ([3f7eba2](https://github.com/shixuan/crawl-me-maybe/commit/3f7eba26d9ffe35fefe9f495fe3c2faacede6445))

## [0.4.1](https://github.com/shixuan/crawl-me-maybe/compare/v0.4.0...v0.4.1) (2026-09-01)


### Fixes

* **cli:** end the session wait when the window closes ([629d3ab](https://github.com/shixuan/crawl-me-maybe/commit/629d3ab8ab5ec2d060de8cbdb316174e11727d06))
* **cli:** say how to fix a refused login ([8a2ea4a](https://github.com/shixuan/crawl-me-maybe/commit/8a2ea4a22f906b0e36905e87f22e4ebac346bc29))
* **config:** default logs to the format a person reads ([86bd8aa](https://github.com/shixuan/crawl-me-maybe/commit/86bd8aade425baaf90a942a0fca1f95729251333))
* make crawl session usable ([8d37eaf](https://github.com/shixuan/crawl-me-maybe/commit/8d37eafdf838b3fc532106c219c8299812b9ce97))

## [0.4.0](https://github.com/shixuan/crawl-me-maybe/compare/v0.3.1...v0.4.0) (2026-08-31)


### Features

* **dashboard:** filter by whether one named field is there ([96e4efd](https://github.com/shixuan/crawl-me-maybe/commit/96e4efd8c83eddec138edb9691c056e60a9020db))
* **digest:** let one crawl move between a platform and the open web ([9668280](https://github.com/shixuan/crawl-me-maybe/commit/966828022d58ebd38435055000fb68563dfb034f))
* **digest:** page through a listing ([09ca016](https://github.com/shixuan/crawl-me-maybe/commit/09ca016df59d10dca008514535f77bc12bdbaa4a))
* **digest:** read reddit, and refuse it without a browser ([99771e5](https://github.com/shixuan/crawl-me-maybe/commit/99771e5360194b7fe01463fa9218ed33523ed5f9))
* let one crawl cross between platforms and the open web ([4d4c306](https://github.com/shixuan/crawl-me-maybe/commit/4d4c30619d5f58db24f99c19550475bb91bb3f96))
* page through a listing ([34eb9fd](https://github.com/shixuan/crawl-me-maybe/commit/34eb9fdbb81b921ea3bf9455cf66e5c9eb325b99))
* **pioneer:** show the ranker how old a candidate is ([ad4d872](https://github.com/shixuan/crawl-me-maybe/commit/ad4d872f53057caf241d00febaa8d3e0ca554a54))
* read reddit ([5f0c304](https://github.com/shixuan/crawl-me-maybe/commit/5f0c304b387491e8e0669f6566b4c514f330e91a))


### Fixes

* **cli:** state the time window in force ([710f0c8](https://github.com/shixuan/crawl-me-maybe/commit/710f0c81c8d3bedcf76f5fb271b5d6f3528f3f65))
* **config:** state the crawler's own name once, without a version to rot ([18df8fc](https://github.com/shixuan/crawl-me-maybe/commit/18df8fc031744990f125477708c37f0850681fa5))
* **pioneer:** obey robots.txt ([dee0755](https://github.com/shixuan/crawl-me-maybe/commit/dee07550fcee40ce687fc0cd50a131ac4d3b3069))
* **storage:** keep one bad statement from hanging the close ([2831a1f](https://github.com/shixuan/crawl-me-maybe/commit/2831a1ff1636a92e77e099fab32ae203097760b3))


### Changed

* drop three fields nothing ever filled and a semaphore nothing awaited ([f8f4abd](https://github.com/shixuan/crawl-me-maybe/commit/f8f4abd7ced19df13d12bb2afc03770207007549))

## [0.3.1](https://github.com/shixuan/crawl-me-maybe/compare/v0.3.0...v0.3.1) (2026-08-25)


### Fixes

* **cli:** exit non-zero when the crawl was refused ([77adf54](https://github.com/shixuan/crawl-me-maybe/commit/77adf54eeada70ed7b7a65fdc152cba3541eb253))
* remove some dead code ([7cbd8e8](https://github.com/shixuan/crawl-me-maybe/commit/7cbd8e8c77ae768c78cb0fda3eb96880316c2feb))
* **scheduler:** feed the ranker what the analyzer established ([e5a2bd0](https://github.com/shixuan/crawl-me-maybe/commit/e5a2bd01ff375e249e4c5d2c254dd4aac4c1455f))
* **scheduler:** settle the fetches in the air when a run is interrupted ([75cb6fb](https://github.com/shixuan/crawl-me-maybe/commit/75cb6fb279f9b6ad6e8e76cff0aa536afc122415))


### Changed

* **llm:** stop asking for three fields nothing reads ([7f4ae05](https://github.com/shixuan/crawl-me-maybe/commit/7f4ae0519e0af0c2da5bda28b43fbc8089072a94))
* **schemas:** keep only the history fields the prompt reads ([2e0cef7](https://github.com/shixuan/crawl-me-maybe/commit/2e0cef7cc9f594ba79366cb4741af22a0e2bd010))
