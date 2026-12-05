# 万象奇局知识库

当前快照来自游戏客户端 `2.10-27`。在 Windows PowerShell 中进入本目录，使用 Python 3.10 或更新版本运行。生成、查询、校验和测试均使用标准库。

## 目录

| 目录 | 内容 |
|---|---|
| `data/` | [全量卡牌](data/cards/全量卡牌.json)、[功法图鉴](data/skills/功法图鉴.json)、[奇兽图鉴](data/monsters/奇兽图鉴.json)、[机缘图鉴](data/chances/机缘图鉴.json)、[角色图鉴](data/heroes/角色图鉴.json) |
| `indexes/` | 查询使用的卡牌语义索引，可从数据重建 |
| `source/` | 客户端原始配置、版本清单和历史校验基线 |
| `docs/` | 字段说明、游戏机制、[历史对局记录](docs/run_logs/README.md)、[实战技巧与策略](docs/strategies/README.md)和优化报告 |
| `schemas/`、`scripts/`、`tests/` | JSON 格式定义、命令行工具和测试 |

卡牌和功法各有一份全量主数据。卡牌的 `faction_id` 是所属道统，功法的 `faction_ids` 可以包含多个道统。`1002` 对应剑心，卡牌道统表也保留了「太一门」信息。旧版剑心卡牌导出保存在 [历史校验基线](source/baseline/剑心卡牌.v1.json) 中。

## 查询

全量卡牌库覆盖 `tbcard` 的 548 条配置。玄机 151、通宝 129、剑心 131、通用 128，另有 9 条源表道统字段为 0 的记录。各组的图鉴展示标记单独统计，源表道统为 0 的展示标记也原样保留。

卡牌查询统一读取全量数据。`card` 和 `compare` 默认优先匹配剑心，`filter` 和 `links` 默认筛选剑心。可用 `--faction 玄机`、`--faction 通宝`、`--faction 通用`、`--faction 无道统` 或 `--faction all` 选择范围。重名时可用卡牌 ID。盘面物品数、累计金币等对局依赖用公式表示，语义索引会标记尚未映射的操作，卡牌档案仍保留对应客户端文案。

```powershell
python scripts/query.py card 玉兔 --faction 玄机 --tier 低阶
python scripts/query.py filter --faction 通宝 --visibility visible --type 武器
python scripts/query.py filter --faction all --produces haste --limit 20
python scripts/query.py links --card 青锋 --faction 通宝
python scripts/query.py compare 青锋 玉兔 --tier 低阶
```

```powershell
python scripts/query.py card 青锋
python scripts/query.py card 120002 --tier 低阶 --refinement 连珠 --detail
python scripts/query.py filter --type 武器 --slots 2 --minimum-tier 低阶 --tier 中阶 --cooldown-max 5 --price-max 8 --stat attack ge 10 --has-refinement 武魂 --visibility visible --limit 3
python scripts/query.py links --responds-to haste_applied --trigger-type 伙伴 --visibility visible
python scripts/query.py links --produces haste --target-type 伙伴 --side ally --include-untyped-targets --tier 中阶 --limit 3
python scripts/query.py links --provides lingyun_reload --tier 中阶 --limit 3
python scripts/query.py links --card 石念珠 --seed-tier 中阶 --produces cooldown_reduction --side ally --tier 低阶
python scripts/query.py links --modifies haste --tier 中阶 --refinement 加速
python scripts/query.py compare 青锋 --tier 低阶 --tier 神阶 --refinement 武魂
python scripts/query.py compare 青锋 钓鱼竿 --tier 中阶
```

奇兽查询可以按天数列出图鉴名单、按名字查看完整阵容，也可以反查包含指定卡牌或功法的奇兽。

```powershell
python scripts/query.py monsters --day 7
python scripts/query.py monster 鲶鱼小将 --skill-effects
python scripts/query.py monsters --day 1 --card 龙须糖 --detail
python scripts/query.py skill 受训之身 --tier 低阶
```

功法可按名称或 ID 查详情，也可以按道统、阶位或关键词搜索。`skills --faction 剑心 --limit 100` 列出全集中图鉴可见的 76 个剑心功法。奇兽详情通过功法 ID 和阶位联查同一份全集。

```powershell
python scripts/query.py skills --faction 剑心 --limit 100
python scripts/query.py skill 烈性火 --faction 剑心 --tier 中阶
python scripts/query.py skills --faction 剑心 --keyword 暴击 --tier 神阶 --detail
python scripts/query.py skills --faction 剑心 --visibility hidden
```

`skills` 默认搜索图鉴展示项，`skill` 默认按完整配置查名字或 ID。同名功法会返回多个记录，可用 ID 精确查找。奇兽和功法的数据口径见[奇兽与功法](docs/rules/奇兽与功法.md)。

机缘图鉴收录六类共 135 条。可以按名字或 ID 查到图鉴说明、故事、经验、配置奖池、后续入口及已配置的交互流程。`chances` 默认查看主图鉴，`--visibility all` 可查看普通模式其余配置，`--mode ascension` 可查看飞升配置。[机缘字段与来源](docs/rules/机缘.md)

```powershell
python scripts/query.py chance 香食肆
python scripts/query.py chance 39440
python scripts/query.py chances --entrance 祭炼 --faction 剑心
python scripts/query.py chances --keyword 金币 --min-experience 1
python scripts/query.py chance 喵夫子 --expand-pools
```

### 开局角色

角色图鉴记录备战配置里启用的 11 个角色，包含所属道统、配置初始生命值、形象 ID、专属功法和阶段触发规则。`hero` 按角色名、角色 ID 或形象 ID 查询，会联查功法全集中的效果和能直接定位的生成卡牌。账号拥有和试用状态由游戏运行时决定。

```powershell
python scripts/query.py heroes --faction 剑心
python scripts/query.py hero 姜澄
```

查询输出 UTF-8 JSON，包含游戏版本。`card` 省略阶位时返回可用阶位，指定阶位时返回该阶位的基础数值、效果和动态属性。指定 `--refinement` 才返回具体祭炼效果。`--detail` 提供规则来源、属性状态和可用祭炼名。阶位可输入中文或数字 `1` 至 `4`。

筛选中的 `--type` 可重复，多个类型取交集，规格可用 `--slots 1|2|3` 或 `--type 小型` 等。`--minimum-tier` 精确匹配卡的起始阶位，`--tier` 匹配输出配置的阶位。`--price-max` 比较购买价，`--stat` 可重复，比较符为 `eq`、`lt`、`le`、`gt`、`ge`。各项数值条件都比较同一个阶位的**未祭炼静态基线**。没有对应静态值的配置会跳过该数值条件。`--has-refinement` 筛选可祭炼的卡，`--refinement` 则筛选到该祭炼的语义记录。可以用 `--visibility hidden` 查询图鉴隐藏卡。

联动查询默认命中未祭炼规则。指定 `--refinement` 查询该祭炼的规则，`--include-refinements` 可同时搜索多种状态。每条命中返回阶位、祭炼名、来源效果、匹配理由。`--position` 与 `--side` 匹配效果目标，`--trigger-position` 与 `--trigger-side` 匹配事件中的物品。按目标类型筛选时，`--include-untyped-targets` 可纳入未限定类型的己方目标，结果会注明这一点。`--limit` 截断卡牌列表并返回命中总数。联动结果属于候选，仍需结合目标过滤和盘面位置。

在对比结果中，`refinement_description` 保留客户端祭炼说明，`added_operations` 表示新增操作，`static_diff` 表示属性变化，`modified_base_lines` 列出原有效果前后对应行。`affected_base_effects` 用于说明文案未改变、底层取值受祭炼影响的效果。构筑计算时将表示同一变化的说明、数值和改写行对应起来。

## 生成与验证

```powershell
python scripts/export_cards.py
python scripts/export_monsters.py
python scripts/export_skills.py
python scripts/export_chances.py
python scripts/export_heroes.py
python scripts/validate.py --verify-source
python -m unittest discover -s tests -v
```

数据路径统一定义在 `scripts/kb_paths.py`。导出命令写入 `data/` 与 `indexes/`。需要分享专项清单时，可以按道统和可见性筛选，把命令输出保存成 JSON。查询的 `--root` 也可以读取旧布局的历史快照。

更新游戏版本时，先保留原始快照，再以 `--source`、`--version`、`--source-date` 和 `--output` 指定新来源和独立输出目录。`scripts/read_card_bundle.py --help` 提供从本地 UnityFS 包提取表的入口。新版本若调整二进制布局、枚举或规则编码，需核对后再更新读取器。详见[客户端来源说明](source/README.md)。

[字段说明](docs/rules/字段说明.md) · [游戏机制与索引口径](docs/rules/游戏机制.md) · [历史对局记录](docs/run_logs/README.md) · [实战技巧与策略](docs/strategies/README.md) · [优化报告](docs/优化报告.md)
