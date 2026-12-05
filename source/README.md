# 客户端来源

源快照日期为 2026-12-04，游戏界面版本 `2.10-27`，MuMu 已下载的 YooAsset 清单为 `DefaultPackage_27.bytes`。`client/` 中的文件 SHA-256 保存在事实 JSON 的 `source_hashes`。`baseline/剑心卡牌.v1.json` 是原始导出，其 SHA-256 为 `840e280d12366d4dd018e20644bb5925ec8a69e748e09dbffab0f7ce8484084d`。

| 文件 | 用途 |
|---|---|
| `tbcard.bytes` | `CardID`、剑心分组 `Hero=1002`、规格、起始阶位、显示和祭炼引用 |
| `tbcomp.bytes` | 各阶组件属性 |
| `tblang.bytes` | 道统、卡牌名称与本地化说明 |
| `tbbufflogic.bytes` | Buff 与主动、被动等显示条目的关联 |
| `buff_logic.bin.bytes` | 触发、条件、动作、目标选择器和参数 |
| `DefaultPackage_27.bytes` | 模拟器缓存中的版本资源清单 |
| `types.txt` | 从同版客户端托管程序集静态读取的 `EAttributeType`、`EEnchant`、`ETag` 枚举 |

`tbcard` 等表来自 `assets_res_config_gen.bundle`，效果定义来自 `assets_ecscombat_combatlogic_combat_config_bufflogic_playerbinary.bundle`。`scripts/read_card_bundle.py` 对已取得的本地包进行只读提取，所需的输入路径由操作者指定。程序完全匹配到了归档快照内的 5 个表和 2 个辅助来源文件。分析阶段使用的安装包和程序集留在临时工作区，交付目录保留生成和审计需要的文件。

`monsters/` 归档同一个配置包中的 `tb_Mosnter.bytes`、`tb_ascension_Mosnter.bytes` 和 `tbskill.bytes`。奇兽和功法生成时复用 `client/` 的卡牌、文本和效果表。`validate.py --verify-source` 从归档重建全集，并检查奇兽阵容引用的卡牌和功法。

[功法源表 `monsters/tbskill.bytes`](monsters/tbskill.bytes)由三个导出脚本共用。

| 用途 | 导出脚本 |
|---|---|
| 读取奇兽阵容所引用的功法配置 | [export_monsters.py](../scripts/export_monsters.py) |
| 生成全量功法图鉴，按阶位整理效果 | [export_skills.py](../scripts/export_skills.py) |
| 按功法 ID 关联开局角色的专属功法和阶段配置 | [export_heroes.py](../scripts/export_heroes.py) |

功法全集复用已归档的 `tbskill.bytes`、`tblang.bytes`、`tbbufflogic.bytes`、`buff_logic.bin.bytes` 和 `types.txt`。在同版 `Game.Runtime.dll` 中，`HeroAtlasPanel.BuildStaticCache` 按 `CSkill.Hero` 和 `CSkill.ShowInAtlas` 构建功法图鉴，`RefreshEmbeddedSkillDetail` 以 `MiniumTier` 计算显示价格，并逐阶调用客户端说明格式化函数。全量数据包含原始模板和文本键，便于对照客户端配置。

全量卡牌沿用 `client/` 下的剑心数据来源，按 `CCard.Hero` 归组，按 `CCard.ShowInAtlas` 统计展示标记。玄机、剑心、通宝的分组中文名来自 `CLIENT_FACTION_NAME_1001` 至 `1003`。同版 `tbhero` 中 `1000` 对应 `Common`，知识库标为通用。`0` 原样保存，查询中标为无道统。全量数据保留卡名和效果的原始文本键，并展开客户端效果定义中的命名选择器和对局数值表达式。

`chances/` 归档机缘、奖池、货品、解锁、时段和交互流程的原始配置，以及同版程序集的机缘枚举。`EncounterGuidePanel.BuildEncounterGuideItems` 从 `TbMerchantPool` 取数，`MerchantDetailPanel.ApplyMerchantConfig` 绑定 `Name`、`Desc`、`Story` 和 `ExpValue`。`chances/combat/` 来自安装资源中的独立战斗配置包，提供补充的查询槽和候选规则。重建会检查引用链并记录这两组来源的 SHA-256。

`heroes/` 归档 `tbhero`、`tb_hero_character`、`tb_hero_faction`、`tb_outfit`、专属功法档案和事件规则，以及道统升级覆盖表。备战界面 `PrepareBattlePanel` 从启用的 `TbHero` 分组中取 `HERO_SKIN` 形象，并按所选 `COutfit.HeroSkillId` 及 `OutfitId` 对应的 `CHeroSkillProfile` 显示功法。角色图鉴从角色表保留 `CharacterId` 到形象 ID 的映射，再按功法 ID、阶位关联功法全集。人物名使用 `CLIENT_CFG_OUTFIT_NAME_<ID>` 本地化。日数、等级和阶段切换均保存原始事件字段。
