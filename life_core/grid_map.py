"""
36-grid map for the important NPC world.
Each grid (0,0) to (5,5) is a distinct area with buildings.
GridMapManager handles queries, NPC positions, and encounters.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from .storage import JsonStore


# ─────────────────────────────────────────────
# Data structures
# ─────────────────────────────────────────────


@dataclass
class Building:
    id: str
    name: str
    purpose: str
    owner_npc_id: str = ""
    description: str = ""
    size: str = ""
    is_public: bool = True
    indoor: bool = True
    tags: list[str] = field(default_factory=list)
    created_at: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "purpose": self.purpose,
            "owner_npc_id": self.owner_npc_id,
            "description": self.description,
            "size": self.size,
            "is_public": self.is_public,
            "indoor": self.indoor,
            "tags": self.tags,
            "created_at": self.created_at,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Building":
        return cls(
            id=d.get("id", ""),
            name=d.get("name", ""),
            purpose=d.get("purpose", ""),
            owner_npc_id=d.get("owner_npc_id", ""),
            description=d.get("description", ""),
            size=d.get("size", ""),
            is_public=bool(d.get("is_public", True)),
            indoor=bool(d.get("indoor", True)),
            tags=list(d.get("tags", [])),
            created_at=d.get("created_at", ""),
            metadata=dict(d.get("metadata", {})),
        )


@dataclass
class GridCell:
    row: int
    col: int
    name: str
    kind: str
    description: str = ""
    size_estimate: str = ""
    walk_time: str = ""
    temperature: str = ""
    economy: str = ""
    population_density: str = ""
    buildings: list[Building] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    owner_npc_id: str = ""
    is_npc_home: bool = False
    special_rules: dict[str, Any] = field(default_factory=dict)
    visit_count: int = 0
    last_visited: str = ""

    def coord(self) -> str:
        return f"{self.row},{self.col}"

    def to_dict(self) -> dict:
        return {
            "row": self.row,
            "col": self.col,
            "name": self.name,
            "kind": self.kind,
            "description": self.description,
            "size_estimate": self.size_estimate,
            "walk_time": self.walk_time,
            "temperature": self.temperature,
            "economy": self.economy,
            "population_density": self.population_density,
            "buildings": [b.to_dict() for b in self.buildings],
            "tags": self.tags,
            "owner_npc_id": self.owner_npc_id,
            "is_npc_home": self.is_npc_home,
            "special_rules": self.special_rules,
            "visit_count": self.visit_count,
            "last_visited": self.last_visited,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "GridCell":
        return cls(
            row=int(d.get("row", 0)),
            col=int(d.get("col", 0)),
            name=d.get("name", ""),
            kind=d.get("kind", ""),
            description=d.get("description", ""),
            size_estimate=d.get("size_estimate", ""),
            walk_time=d.get("walk_time", ""),
            temperature=d.get("temperature", ""),
            economy=d.get("economy", ""),
            population_density=d.get("population_density", ""),
            buildings=[Building.from_dict(b) for b in d.get("buildings", [])],
            tags=list(d.get("tags", [])),
            owner_npc_id=d.get("owner_npc_id", ""),
            is_npc_home=bool(d.get("is_npc_home", False)),
            special_rules=dict(d.get("special_rules", {})),
            visit_count=int(d.get("visit_count", 0)),
            last_visited=d.get("last_visited", ""),
        )


# ─────────────────────────────────────────────
# Shared helpers
# ─────────────────────────────────────────────


def _b(id_: str, name: str, purpose: str, **kw) -> Building:
    return Building(id=id_, name=name, purpose=purpose, **kw)


def _cell(
    row: int,
    col: int,
    name: str,
    kind: str,
    *,
    description="",
    size="",
    walk="",
    temp="",
    economy="",
    pop="",
    buildings=None,
    tags=None,
    owner="",
    is_home=False,
    rules=None,
) -> GridCell:
    return GridCell(
        row=row,
        col=col,
        name=name,
        kind=kind,
        description=description,
        size_estimate=size,
        walk_time=walk,
        temperature=temp,
        economy=economy,
        population_density=pop,
        buildings=buildings or [],
        tags=tags or [],
        owner_npc_id=owner,
        is_npc_home=is_home,
        special_rules=rules or {},
    )


# ─────────────────────────────────────────────
# 36 default grid cells
# ─────────────────────────────────────────────


def _build_default_grids() -> dict[str, dict]:
    """Return raw dict data for all 36 grids (JSON-compatible)."""
    cells: dict[str, dict] = {}

    # ═══════════ Row 0: Cultural / Flower ═══════════
    cells["0,0"] = _cell(
        0,
        0,
        "古镇博物馆",
        "museum",
        description="由旧祠堂改建的镇博物馆，白墙黑瓦，门前两棵老槐树。馆内陈列着古镇的农耕器具、旧照片和文献。后院储藏室通风口旁的旧标本柜里，住着一条风干的鱼。",
        size="约800m²，主馆两层",
        walk="参观约40分钟，绕行5分钟",
        temp="馆内恒温18-22°C",
        economy="免费开放，靠镇财政补贴和少量捐款",
        pop="稀疏（管理员1人，偶尔有访客）",
        buildings=[
            _b(
                "bld_museum_main",
                "博物馆主馆",
                "文物陈列展厅",
                description="一层为农耕器具展，二层为古镇历史照片和文献。",
                size="约500m²",
            ),
            _b(
                "bld_museum_store_room",
                "博物馆储藏室",
                "未展出文物/标本存放",
                description="储藏室通风口正对老槐树。角落的旧标本柜第三格里住着一条风干的鱼。",
                size="约30m²",
                is_public=False,
            ),
        ],
        tags=["museum", "culture", "quiet", "history"],
        owner="npc_fish",
        is_home=True,
        rules={"wind_susceptible": True, "cat_visits": True},
    ).to_dict()

    cells["0,1"] = _cell(
        0,
        1,
        "古戏台",
        "stage",
        description="青石垒成的老戏台，逢年过节有班子来唱戏。平时总有老人在台下下棋，孩子在台边追逐。戏台一侧墙上有斑驳壁画。",
        size="戏台约80m²，连同广场约400m²",
        walk="约5分钟",
        temp="夏季26-32°C，冬季0-6°C",
        economy="无商业，社区文化场所",
        pop="适中（白天老人小孩多）",
        tags=["stage", "culture", "community", "entertainment"],
    ).to_dict()

    cells["0,2"] = _cell(
        0,
        2,
        "旧茶市",
        "market",
        description="古镇沿街的老茶市，青石板路两侧摆着茶摊。普洱、花茶、本地野茶都有。喝茶的人不急于买，卖茶的人不急于卖。茶香混着早晨的雾气。",
        size="约200m×30m 沿街",
        walk="逛完约15分钟",
        temp="夏季26-32°C",
        economy="中等，茶叶零售为主，少量批发",
        pop="适中（上午最热闹）",
        buildings=[
            _b(
                "bld_tea_stalls",
                "沿街茶摊",
                "茶叶零售",
                description="每个摊位约5m²，共有约15个摊",
                size="沿街分布",
            ),
            _b(
                "bld_old_teahouse",
                "老茶馆",
                "盖碗茶堂饮",
                description="传统老茶馆，竹椅方桌，全天供应热水。",
                size="约60m²",
            ),
        ],
        tags=["market", "tea", "daily", "village"],
    ).to_dict()

    cells["0,3"] = _cell(
        0,
        3,
        "老街商铺",
        "street",
        description="保留清末民初样式的沿街铺面，卖手工红糖、竹编、扎染布和铁器。铺面不大，店主们彼此都认识。下午阳光斜照青石板，影子拉得很长。",
        size="约150m×20m 沿街",
        walk="约12分钟",
        temp="夏季28-34°C",
        economy="中等偏低，手工业小本经营",
        pop="适中",
        buildings=[
            _b("bld_sugar_shop", "红糖铺", "手工红糖制作与销售", size="约20m²"),
            _b("bld_iron_shop", "铁匠铺", "铁器打造与销售", size="约25m²"),
        ],
        tags=["street", "craft", "shop", "daily"],
    ).to_dict()

    cells["0,4"] = _cell(
        0,
        4,
        "花卉园区",
        "garden",
        description="薯条上将的地盘。一间不大不小的花店，门面被花遮了一半。店后是几亩花田，种着玫瑰、绣球、雏菊和叫不出名字的野花。再往外是一个小花卉市场，附近镇上的人都来这里进花。",
        size="花店约60m²，花田约3亩(≈2000m²)，花市约300m²",
        walk="穿过花田约8分钟",
        temp="花棚内夏季28-35°C，冬季5-12°C",
        economy="良好，花卉零售+批发+婚庆定制",
        pop="适中（店主+帮工+顾客）",
        buildings=[
            _b(
                "bld_flower_shop_main",
                "薯条花店主店",
                "花卉零售展示",
                description="门口被花遮了一半，店内摆放着当日精选花卉。薯条上将大部分时间在这里。",
                size="约60m²",
            ),
            _b(
                "bld_flower_field",
                "花田",
                "花卉种植",
                description="约3亩花田，分区域种植玫瑰、绣球、雏菊等。田埂上有露水。",
                size="约2000m²",
                is_public=False,
            ),
            _b(
                "bld_flower_greenhouse",
                "花棚",
                "育苗",
                description="透明花棚，用于培育新苗和反季节花卉。温度偏高。",
                size="约100m²",
                is_public=False,
            ),
            _b(
                "bld_flower_market_stalls",
                "小花卉市场",
                "花卉批发/零售",
                description="开放市场区域，附近花农和进货商人在此交易。",
                size="约300m²",
            ),
        ],
        tags=["flower", "shop", "market", "nature", "important"],
        owner="npc_general_shu",
        is_home=True,
        rules={"allergy_zone": True},
    ).to_dict()

    cells["0,5"] = _cell(
        0,
        5,
        "花田瞭望台",
        "viewpoint",
        description="花田间一座废弃的防火瞭望台，铁架已生锈，但爬上去能看到整片花田和远处的古镇轮廓。傍晚时分风很大，吹得铁架吱吱作响。",
        size="瞭望台占地约20m²，高约8m",
        walk="爬上去约3分钟",
        temp="同花卉园区，风大时体感低2-3°C",
        economy="无",
        pop="稀疏",
        tags=["viewpoint", "nature", "quiet", "wind"],
    ).to_dict()

    # ═══════════ Row 1: Folk / Racetrack ═══════════
    cells["1,0"] = _cell(
        1,
        0,
        "温泉客栈",
        "inn",
        description="古镇口的老客栈，后院有温泉。房梁是旧木的，走起来吱呀作响。老板是个不爱说话的中年人，但会把早餐准时放在每间房门口。",
        size="约500m²，两层，12间客房",
        walk="参观约10分钟",
        temp="客房恒温，温泉池38-42°C",
        economy="中等，旅游旺季好",
        pop="适中（淡季稀疏）",
        buildings=[
            _b(
                "bld_inn_main",
                "客栈主楼",
                "住宿",
                description="两层旧木结构，12间客房。走廊灯是暖黄色的。",
                size="约400m²",
            ),
            _b(
                "bld_inn_hotspring",
                "后院温泉池",
                "温泉洗浴",
                description="青石砌成的小池，水温常年40°C左右。",
                size="约40m²",
            ),
        ],
        tags=["inn", "travel", "hot_spring", "rest"],
    ).to_dict()

    cells["1,1"] = _cell(
        1,
        1,
        "民俗广场",
        "square",
        description="古镇中心的青石广场，逢五逢十有集市。平时老太太们在这里晒豆子、剥玉米。偶尔有年轻人架起吉他唱歌，老人也不赶他们，只是笑着摇头。",
        size="约600m²",
        walk="约5分钟",
        temp="同区域",
        economy="集市日活跃，平日平淡",
        pop="白天密集，夜晚稀疏",
        tags=["square", "market", "community", "festival"],
    ).to_dict()

    cells["1,2"] = _cell(
        1,
        2,
        "小吃街",
        "food_street",
        description="从广场岔出去的一条窄巷，两边摊子冒着热气。炸洋芋、红糖糍粑、烤串、凉粉、醪糟。人多时得侧着身子走，人少时能听见油锅的滋滋声。",
        size="约100m×6m 窄巷",
        walk="走完约8分钟",
        temp="同区域，油烟味重",
        economy="良好，夜市最旺",
        pop="傍晚密集",
        tags=["food", "street", "night", "daily"],
    ).to_dict()

    cells["1,3"] = _cell(
        1,
        3,
        "染布坊",
        "workshop",
        description="仍在使用传统植物染的染布坊。门口竹竿上挂着一排排蓝染布料，在风里像一面面安静的旗帜。坊主是位六十多岁的老太太，手上有洗不掉的蓝色。",
        size="作坊约80m²，晾晒场约200m²",
        walk="约8分钟",
        temp="同区域，染缸区潮湿",
        economy="中等，手工染布定制",
        pop="稀疏",
        buildings=[
            _b(
                "bld_dye_workshop",
                "染布作坊",
                "传统植物染制作",
                description="染缸区，空气中弥漫靛蓝气味。",
                size="约80m²",
            ),
            _b(
                "bld_dye_drying",
                "晾晒场",
                "布料晾晒",
                description="竹竿挂满蓝染布，风过时如旗帜飘扬。",
                size="约200m²",
            ),
        ],
        tags=["craft", "workshop", "art", "tradition"],
    ).to_dict()

    cells["1,4"] = _cell(
        1,
        4,
        "停车场",
        "parking",
        description="赛马场外的大型空地，平时空空荡荡，赛马日挤满马车、三轮车和少量汽车。有几棵歪脖子梧桐，孩子们在空地踢球。",
        size="约600m²",
        walk="约5分钟",
        temp="同区域，无遮挡暴晒",
        economy="赛马日收停车费",
        pop="赛马日密集，平日空旷",
        tags=["parking", "racetrack", "open_space", "event"],
    ).to_dict()

    cells["1,5"] = _cell(
        1,
        5,
        "赛马区",
        "racetrack",
        description="以整宵安眠为核心的赛马综合区。高大的拱门上是比赛海报，往里是沙地跑道和可容纳8000人的观众席。北侧是宿舍区，走廊尽头有赌马大厅。跑道一圈约2000m，草屑和汗水的味道混在一起。",
        size="占地约500m×400m，含观众席/跑道/宿舍/赌马厅",
        walk="绕场一周约20分钟",
        temp="夏季暴晒35°C+，看台无遮挡",
        economy="赛马日流水极高",
        pop="赛马日满座8000人，平日空",
        buildings=[
            _b(
                "bld_racetrack_arch",
                "赛马场拱门",
                "入口大门",
                description="西式拱门风格，贴满海报和赔率表。参考东京竞马场入口。",
            ),
            _b(
                "bld_racetrack_ticket",
                "售票窗口",
                "门票销售",
                description="6个窗口，赛马日排长队。",
            ),
            _b(
                "bld_racetrack_stands",
                "观众席",
                "观赛座位",
                description="8000坐席水泥看台。终点线附近最抢手。",
                size="约3000m²",
            ),
            _b(
                "bld_racetrack_track",
                "沙地跑道",
                "比赛跑道",
                description="周长约2000m，沙地+部分草地跑道。",
            ),
            _b(
                "bld_racetrack_judge",
                "终点线裁判亭",
                "比赛裁判",
                description="位于终点线旁。",
            ),
            _b(
                "bld_stable_dorm",
                "整宵安眠宿舍",
                "赛马娘住所",
                description="约20m²的单间，床特别软。窗台有胡萝卜和方糖。墙上贴着比赛照片。",
                is_public=False,
            ),
            _b(
                "bld_stable_common",
                "公共马厩区",
                "马匹安置",
                description="可容纳约15匹马。",
                is_public=False,
            ),
            _b(
                "bld_betting_hall",
                "赌马大厅",
                "投注场所",
                description="大屏幕实时播放比赛，赔率板显示各马赔率。马券自动贩卖机8台。",
                size="约300m²",
            ),
        ],
        tags=["racetrack", "stadium", "horse", "stable", "betting", "important"],
        owner="npc_all_night_sleeper",
        is_home=True,
    ).to_dict()

    # ═══════════ Row 2: Commercial ═══════════
    cells["2,0"] = _cell(
        2,
        0,
        "古镇入口",
        "entrance",
        description="一座旧牌坊上书『青城古镇』四个字，字迹有些斑驳。牌坊下常有摆摊照相的、卖糖葫芦的和等客的黄色三轮车。这里是镇子与外界的分界线。",
        size="牌坊+前广场约300m²",
        walk="通过约3分钟",
        temp="同区域",
        economy="小摊经济",
        pop="适中",
        tags=["entrance", "village", "daily", "landmark"],
    ).to_dict()

    cells["2,1"] = _cell(
        2,
        1,
        "牌坊大道",
        "street",
        description="从入口牌坊一直延伸到镇中心的主干道，两侧种着梧桐树。夏天树荫能遮住大半条路。街灯是老式煤油灯样式，傍晚亮起来时很好看。",
        size="约300m×12m",
        walk="走完约12分钟",
        temp="夏季树荫下较凉",
        economy="沿街店铺中等",
        pop="适中",
        tags=["street", "main_road", "shade", "landmark"],
    ).to_dict()

    cells["2,2"] = _cell(
        2,
        2,
        "老药铺",
        "pharmacy",
        description="开了至少四十年的中药铺。一整面墙的抽屉柜，每格都贴着褪色的标签。老中医坐在柜台后面，不太说话但望闻问切一丝不苟。柜台上常年放着一壶甘草茶。",
        size="约80m²",
        walk="约5分钟",
        temp="药味重，通风一般",
        economy="中等，老主顾多",
        pop="稀疏",
        tags=["pharmacy", "medicine", "old", "daily"],
    ).to_dict()

    cells["2,3"] = _cell(
        2,
        3,
        "竹器坊",
        "workshop",
        description="老篾匠的作坊。门前堆着剖好的竹片，老人坐在小板凳上慢慢编着箩筐、竹篮和蟋蟀笼。编好的竹器挂在屋檐下，风一吹互相碰出清脆的声音。",
        size="作坊约60m²",
        walk="约5分钟",
        temp="同区域",
        economy="中低，手艺活",
        pop="稀疏",
        tags=["craft", "bamboo", "workshop", "daily"],
    ).to_dict()

    cells["2,4"] = _cell(
        2,
        4,
        "酿酒坊",
        "brewery",
        description="前店后厂的酿酒坊，门口摆着几口大缸。糯米酒、桂花酒和枸杞酒装在磨砂瓶里。酒坊主人是个沉默的中年人，但客人喝了一口之后的表情他会认真看。",
        size="作坊约100m²，店面约30m²",
        walk="约5分钟",
        temp="酿酒区恒温，略闷",
        economy="中等，自酿散酒",
        pop="稀疏",
        buildings=[
            _b(
                "bld_wine_shop",
                "酒坊店面",
                "零售",
                description="木架子上摆着酒坛，散装称重。",
                size="约30m²",
            ),
            _b(
                "bld_wine_cellar",
                "酿酒窖",
                "酿造",
                description="恒温窖，陈列发酵中的酒缸。",
                is_public=False,
            ),
        ],
        tags=["brewery", "food", "craft", "daily"],
    ).to_dict()

    cells["2,5"] = _cell(
        2,
        5,
        "酱园",
        "workshop",
        description="传统酱油和酱菜作坊。巨大的陶缸在院子里排成几行，盖着竹编斗笠。酱香味隔半条街就能闻到。老板娘嗓门很大，会招呼每个路过来尝尝刚出缸的酱黄瓜。",
        size="作坊约200m²，含晒场",
        walk="约5分钟",
        temp="同区域，晒场暴晒",
        economy="中等，口碑老店",
        pop="稀疏",
        buildings=[
            _b(
                "bld_sauce_vats",
                "晒酱场",
                "酱油/酱菜晾晒",
                description="几十口大陶缸排列有序，盖着竹斗笠。",
                size="约150m²",
            ),
            _b(
                "bld_sauce_shop",
                "酱园店面",
                "零售",
                description="出售酱油、酱菜、腐乳等。",
            ),
        ],
        tags=["food", "craft", "daily", "trade"],
    ).to_dict()

    # ═══════════ Row 3: Nanxi Lane (Phrolova's core) ═══════════
    cells["3,0"] = _cell(
        3,
        0,
        "南溪巷大宅院",
        "home",
        description="弗洛洛在乡下住的大宅院。院墙不高，夏天爬满牵牛花。葡萄架下有长桌，偶尔有朋友来吃饭。雨天能听见瓦檐滴水声，邻居喊一声就像隔着半个家。",
        size="约400m²（含院子）",
        walk="穿行约3分钟",
        temp="夏季26-31°C，冬季0-5°C",
        economy="无商业",
        pop="稀疏",
        buildings=[
            _b(
                "bld_phrolova_home_main",
                "主宅",
                "住宅",
                description="三间房+堂屋。弗洛洛的起居空间。",
                size="约150m²",
            ),
            _b(
                "bld_phrolova_grape_arbor",
                "葡萄架下长桌",
                "户外用餐/会客",
                description="夏天爬满葡萄藤，偶尔有朋友来吃饭。",
            ),
            _b(
                "bld_phrolova_shed",
                "工具棚",
                "储物",
                description="存放园艺工具和杂物。",
            ),
        ],
        tags=["home", "village", "courtyard", "phrolova"],
        is_home=True,
    ).to_dict()

    cells["3,1"] = _cell(
        3,
        1,
        "南溪巷",
        "street",
        description="窄巷、晒衣绳、石阶和总会有人停下来打趣的门口。巷子不深，但每一家都认识每一家。谁家今天炖了汤，半条巷子都知道。",
        size="约80m×4m",
        walk="走完约5分钟",
        temp="夏季巷内阴凉",
        economy="无商业，纯居住",
        pop="适中",
        tags=["village", "neighbor", "lane", "daily"],
    ).to_dict()

    cells["3,2"] = _cell(
        3,
        2,
        "晒谷坪长桌",
        "community",
        description="晒谷坪旁边摆着可折叠长桌。节气、生日、孩子考完试、谁家钓到鱼，都能变成邻里聚餐的理由。桌上永远是筷子比人多。",
        size="约200m²",
        walk="约3分钟",
        temp="同区域",
        economy="无商业",
        pop="聚餐日密集",
        tags=["community", "food", "neighbor", "festival"],
    ).to_dict()

    cells["3,3"] = _cell(
        3,
        3,
        "南溪小田地",
        "field",
        description="几块小田离巷口不远，稻谷季节有水声和青气。赵伯每天来看水。不是落后，是城市边缘保留下来的慢生活。",
        size="约600m²",
        walk="田间小路约8分钟",
        temp="夏季湿润凉爽",
        economy="自给自足",
        pop="稀疏",
        tags=["field", "rice", "village", "nature"],
    ).to_dict()

    cells["3,4"] = _cell(
        3,
        4,
        "小荷塘",
        "pond",
        description="荷叶、旧竹竿、水边泥印和孩子们压低声音抓泥鳅的地方。夏天蚊子多，但晚风很轻。偶尔能看到一只黑猫趴在塘边的石头上。",
        size="约300m²",
        walk="绕塘约6分钟",
        temp="夏季水边较凉",
        economy="无",
        pop="稀疏（孩子傍晚来）",
        tags=["pond", "lotus", "fish", "children", "nature"],
        rules={"cat_visits": True},
    ).to_dict()

    cells["3,5"] = _cell(
        3,
        5,
        "后山小林",
        "woods",
        description="一片不大的林子。坡上有旧洞口和孩子们编出来的探险路线。走深了会听见城市道路很远的声音。林子深处有一块平坦的石头，坐上去能看到半个镇子。",
        size="约2000m²",
        walk="深入约15分钟",
        temp="林内较凉，夏季蚊虫多",
        economy="无",
        pop="稀疏",
        tags=["woods", "adventure", "children", "nature", "quiet"],
    ).to_dict()

    # ═══════════ Row 4: Nanxi extension ═══════════
    cells["4,0"] = _cell(
        4,
        0,
        "巷口小学",
        "school",
        description="村里孩子们一起上学的地方。铃声一响整条巷子都会短暂安静，放学时又被脚步声填满。音乐教室里有一架音不准的旧钢琴。",
        size="约800m²，两层教学楼",
        walk="约8分钟",
        temp="同区域",
        economy="公立",
        pop="上学日密集",
        buildings=[
            _b("bld_school_building", "教学楼", "教室", description="两层，6间教室。"),
            _b(
                "bld_school_music_room",
                "音乐教室",
                "音乐教学",
                description="有一架音不准的旧钢琴。何老师常在此上课。",
            ),
        ],
        tags=["school", "children", "teaching", "education"],
    ).to_dict()

    cells["4,1"] = _cell(
        4,
        1,
        "马叔小卖部",
        "shop",
        description="巷口小卖部，矿泉水、酱油、蚊香、彩票和八卦都摆在同一个柜台边。马叔的消息永远比镇上快半天。",
        size="约30m²",
        walk="约2分钟",
        temp="同区域",
        economy="小本，稳定",
        pop="稀疏但人流不断",
        tags=["shop", "daily", "village", "gossip"],
    ).to_dict()

    cells["4,2"] = _cell(
        4,
        2,
        "南溪社区诊所",
        "clinic",
        description="小诊所，感冒药、创可贴和邻居们压低声音讲的近况都在这里。余医生讲话不重，但会把休息这件事说得没有商量余地。",
        size="约60m²",
        walk="约3分钟",
        temp="室内干净，消毒水味",
        economy="小本",
        pop="稀疏",
        tags=["clinic", "health", "village", "daily"],
    ).to_dict()

    cells["4,3"] = _cell(
        4,
        3,
        "旧琴坊",
        "workshop",
        description="木屑、松香和旧火炉的味道。墙上挂着几把几乎不标价的琴。桌上总摊着修了一半的琴。现在由学徒打理，老师傅已很少露面。",
        size="约100m²",
        walk="约5分钟",
        temp="冬季有火炉较暖",
        economy="中等，高端定制",
        pop="稀疏",
        tags=["instrument", "workshop", "craft", "music"],
    ).to_dict()

    cells["4,4"] = _cell(
        4,
        4,
        "南溪巷口公交站",
        "transport",
        description="站牌旧，车来得不算准。范师傅开着从南溪巷到澄桥城区的车，知道谁经常坐这班车。",
        size="站台约20m²",
        walk="—",
        temp="露天同区域",
        economy="公共交通",
        pop="等车时适中",
        tags=["transport", "bus", "daily", "village"],
    ).to_dict()

    cells["4,5"] = _cell(
        4,
        5,
        "澄桥河边步道",
        "walk",
        description="从城里回南溪巷方向会经过的河边路。石板路沿着河延伸，每隔一段有一张长椅。傍晚有人钓鱼，有人遛狗，有人在长椅上坐着什么都不做。",
        size="约400m×3m 沿河",
        walk="走完约25分钟",
        temp="河边湿度适中，傍晚凉爽",
        economy="无商业",
        pop="傍晚适中",
        tags=["walk", "river", "rest", "nature"],
    ).to_dict()

    # ═══════════ Row 5: Chengqiao City ═══════════
    cells["5,0"] = _cell(
        5,
        0,
        "澄桥剧院商场",
        "city_complex",
        description="玻璃幕墙的现代商业综合体。一楼到四楼是商场和餐厅，五楼是剧院和音乐厅。和南溪巷像两个相邻的世界。电梯里有淡淡的香薰味道。",
        size="约600m×400m，五层",
        walk="逛完约40分钟",
        temp="中央空调恒温22°C",
        economy="高端商业",
        pop="周末密集",
        buildings=[
            _b(
                "bld_mall_shopping",
                "商场1-4层",
                "购物/餐饮",
                description="包含服装、餐饮、超市等业态。",
            ),
            _b(
                "bld_mall_theatre",
                "剧院音乐厅",
                "演出/音乐会",
                description="五楼，可容纳约600人。城东小音乐厅的备用场地。",
            ),
        ],
        tags=["city", "mall", "theatre", "shopping", "modern"],
    ).to_dict()

    cells["5,1"] = _cell(
        5,
        1,
        "二十三楼小寝室",
        "home",
        description="弗洛洛在城里租的小寝室。下班晚了懒得回南溪巷时会住这里。窗外是车流、霓虹、楼下夜市和酒吧街的人声。冰箱里永远有半瓶喝了一半的牛奶。",
        size="约35m²",
        walk="—",
        temp="空调恒温",
        economy="无商业",
        pop="稀疏（弗洛洛一人）",
        tags=["city", "home", "studio", "phrolova"],
        is_home=True,
    ).to_dict()

    cells["5,2"] = _cell(
        5,
        2,
        "夜市酒吧街",
        "nightlife",
        description="夜市摊、酒吧门口、路边吉他和年轻男女互相勾着肩走过的人潮。热闹得近乎不真实。颜青在街角的酒吧驻唱，嗓音有点哑。",
        size="约300m×8m",
        walk="约15分钟",
        temp="夜间同区域",
        economy="夜间极旺",
        pop="夜晚密集",
        buildings=[
            _b(
                "bld_night_street_stalls",
                "沿街夜市摊",
                "小吃/小商品销售",
                description="各种小吃摊和小商品摊，油烟与香气混合。",
            ),
            _b(
                "bld_night_bar",
                "街角酒吧",
                "酒吧/驻唱",
                description="颜青在此驻唱。灯光昏暗，音乐声从门缝漏出来。",
            ),
        ],
        tags=["city", "night", "bar", "food", "music", "crowd"],
    ).to_dict()

    cells["5,3"] = _cell(
        5,
        3,
        "澄桥复印装订店",
        "shop",
        description="复印机热起来有一股纸粉味。邱姐认得弗洛洛的谱子，急件她会直接说：能赶就赶，赶不了就别硬接。",
        size="约40m²",
        walk="约3分钟",
        temp="室内，机器发热",
        economy="小本稳定",
        pop="稀疏",
        tags=["city", "shop", "score", "work", "daily"],
    ).to_dict()

    cells["5,4"] = _cell(
        5,
        4,
        "旧书摊",
        "bookstall",
        description="纸页潮湿，混着雨后铁栏杆的味道。陆伯守着这个摊子快三十年了。他知道哪些旧谱是真没人要，哪些是懂的人才会翻第二遍。",
        size="约20m²",
        walk="约3分钟",
        temp="露天半遮",
        economy="小本",
        pop="稀疏",
        tags=["book", "score", "memory", "art", "daily"],
    ).to_dict()

    cells["5,5"] = _cell(
        5,
        5,
        "商场二层安静餐厅",
        "restaurant",
        description="不算便宜，但座位之间隔得远。灯光明暗刚好，不会让人看清隔壁桌的表情。郝师傅偶尔会给熟人留一份没有写进菜单的当日菜。泉有时约弗洛洛来这里吃饭。",
        size="约200m²",
        walk="—",
        temp="室内恒温，灯光暖",
        economy="中高端餐饮",
        pop="用餐时间适中",
        buildings=[
            _b(
                "bld_restaurant_main",
                "餐厅主厅",
                "餐饮服务",
                description="座位间隔远，适合安静交谈。约可容纳80人。",
            ),
            _b(
                "bld_restaurant_kitchen",
                "后厨",
                "厨房",
                description="郝师傅的领地，偶尔会多做一份菜送给熟人。",
            ),
        ],
        tags=["city", "restaurant", "food", "friend", "quiet"],
    ).to_dict()

    return cells


# ─────────────────────────────────────────────
# GridMapManager
# ─────────────────────────────────────────────

PHROLOVA_HOME = "3,0"
PHROLOVA_DEFAULT_AREA = {"2,0", "2,1", "3,0", "3,1"}  # 弗洛洛默认2×2活动范围


class GridMapManager:
    """36格地图网格管理器。"""

    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("grid_map")

    # ─── 初始化 ───

    def ensure_defaults(self) -> None:
        existing = self.store.read_json("grid_map", "grid_map.json", default=None)
        defaults = _build_default_grids()
        if existing and isinstance(existing, dict) and "cells" in existing:
            cells = existing.get("cells", {})
            defaults_by_coord = defaults
            merged = dict(cells)
            for coord, cell_data in defaults_by_coord.items():
                if coord not in merged:
                    merged[coord] = cell_data
            existing["cells"] = merged
            existing.setdefault("roaming_positions", {})
            existing.setdefault("version", "2.0.0")
            self.store.write_json("grid_map", "grid_map.json", data=existing)
        else:
            self.store.write_json(
                "grid_map",
                "grid_map.json",
                data={
                    "version": "2.0.0",
                    "grid_size": {"rows": 6, "cols": 6},
                    "created_at": "",
                    "last_updated": "",
                    "cells": defaults,
                    "roaming_positions": {},
                },
            )

    def _load(self) -> dict:
        return self.store.read_json(
            "grid_map", "grid_map.json", default={"cells": {}, "roaming_positions": {}}
        )

    def _save(self, data: dict) -> None:
        data["last_updated"] = data.get("last_updated", "")
        self.store.write_json("grid_map", "grid_map.json", data=data)

    # ─── 基础查询 ───

    def get_cell(self, row: int, col: int) -> dict | None:
        data = self._load()
        return data.get("cells", {}).get(f"{row},{col}")

    def get_cell_by_coord(self, coord: str) -> dict | None:
        data = self._load()
        return data.get("cells", {}).get(coord)

    def get_all_cells(self) -> dict[str, dict]:
        data = self._load()
        return data.get("cells", {})

    def get_cell_by_npc(self, npc_id: str) -> dict | None:
        cells = self.get_all_cells()
        for coord, cell in cells.items():
            if cell.get("owner_npc_id") == npc_id:
                return cell
        return None

    def get_building(self, building_id: str) -> dict | None:
        cells = self.get_all_cells()
        for coord, cell in cells.items():
            for b in cell.get("buildings", []):
                if b.get("id") == building_id:
                    return b
        return None

    # ─── 距离/范围 ───

    def manhattan(self, a: str, b: str) -> int:
        ar, ac = map(int, a.split(","))
        br, bc = map(int, b.split(","))
        return abs(ar - br) + abs(ac - bc)

    def walk_time_estimate(self, a: str, b: str) -> str:
        dist = self.manhattan(a, b)
        minutes = dist * 3  # 平均每格约3分钟
        return f"约{minutes}分钟"

    def get_surrounding(self, coord: str, radius: int = 1) -> list[dict]:
        row, col = map(int, coord.split(","))
        cells = self.get_all_cells()
        result = []
        for r in range(max(0, row - radius), min(6, row + radius + 1)):
            for c in range(max(0, col - radius), min(6, col + radius + 1)):
                key = f"{r},{c}"
                if key in cells:
                    result.append(cells[key])
        return result

    def get_local_area_coords(self, coord: str, size: int = 2) -> list[str]:
        """Return a clamped local square around a grid coordinate.

        Args:
            coord: Grid coordinate in ``row,col`` form.
            size: Square side length. The RAG visibility default is ``2``.

        Returns:
            Existing grid coordinates in row-major order.

        Raises:
            ValueError: If the coordinate or size is invalid.
        """
        row, col = map(int, str(coord).split(","))
        size = max(1, min(int(size), 6))
        start_row = min(max(row - size // 2, 0), 6 - size)
        start_col = min(max(col - size // 2, 0), 6 - size)
        cells = self.get_all_cells()
        result = []
        for r in range(start_row, start_row + size):
            for c in range(start_col, start_col + size):
                key = f"{r},{c}"
                if key in cells:
                    result.append(key)
        return result

    def get_phrolova_default_area(self) -> list[dict]:
        cells = self.get_all_cells()
        return [cells[c] for c in PHROLOVA_DEFAULT_AREA if c in cells]

    def is_in_phrolova_area(self, coord: str) -> bool:
        return coord in PHROLOVA_DEFAULT_AREA

    # ─── 建筑管理 ───

    def add_building(
        self,
        coord: str,
        name: str,
        purpose: str,
        description: str = "",
        owner_npc_id: str = "",
    ) -> dict | None:
        data = self._load()
        cell = data.get("cells", {}).get(coord)
        if not cell:
            return None
        bid = f"bld_user_{len(cell.get('buildings', [])) + 1}"
        building = {
            "id": bid,
            "name": name,
            "purpose": purpose,
            "description": description,
            "owner_npc_id": owner_npc_id,
            "is_public": True,
            "tags": [],
            "created_at": "",
        }
        cell.setdefault("buildings", []).append(building)
        self._save(data)
        return building

    def remove_building(self, building_id: str) -> bool:
        data = self._load()
        for coord, cell in data.get("cells", {}).items():
            blist = cell.get("buildings", [])
            for i, b in enumerate(blist):
                if b.get("id") == building_id:
                    cell["buildings"].pop(i)
                    self._save(data)
                    return True
        return False

    def list_buildings(self, coord: str) -> list[dict]:
        cell = self.get_cell_by_coord(coord)
        return cell.get("buildings", []) if cell else []

    # ─── NPC位置管理 ───

    def set_npc_position(self, npc_id: str, coord: str) -> bool:
        data = self._load()
        data.setdefault("roaming_positions", {})[npc_id] = coord
        self._save(data)
        return True

    def get_roaming_position(self, npc_id: str) -> str | None:
        data = self._load()
        return data.get("roaming_positions", {}).get(npc_id)

    def move_random_adjacent(self, npc_id: str) -> str | None:
        current = self.get_roaming_position(npc_id)
        if not current:
            return None
        row, col = map(int, current.split(","))
        directions = [(0, 1), (0, -1), (1, 0), (-1, 0)]
        random.shuffle(directions)
        for dr, dc in directions:
            nr, nc = row + dr, col + dc
            if 0 <= nr < 6 and 0 <= nc < 6:
                new_coord = f"{nr},{nc}"
                self.set_npc_position(npc_id, new_coord)
                return new_coord
        return current

    # ─── 相遇池 ───

    def get_encounter_pool(self, coord: str) -> list[str]:
        """返回该格子可相遇的NPC ID列表。"""
        pool = []
        cell = self.get_cell_by_coord(coord)
        if not cell:
            return pool
        # 固定NPC
        if cell.get("owner_npc_id"):
            pool.append(cell["owner_npc_id"])
        # 乱晃NPC
        roaming = self._load().get("roaming_positions", {})
        for npc_id, pos in roaming.items():
            if pos == coord and npc_id not in pool:
                pool.append(npc_id)
        return pool

    # ─── 展示 ───

    def render_ascii_map(self) -> str:
        cells = self.get_all_cells()
        roaming = self._load().get("roaming_positions", {})
        lines = []
        # 列标
        header = "         " + "  ".join(f"   列{j}" for j in range(6))
        lines.append(header)
        lines.append("")
        for r in range(6):
            row_cells = []
            for c in range(6):
                cell = cells.get(f"{r},{c}", {})
                name = cell.get("name", "?")
                # 扼要显示
                short = name[:6] + ".." if len(name) > 8 else name
                row_cells.append(f"{short:>8}")
            lines.append(f"  行{r}  " + " │ ".join(row_cells))
            # NPC位置行
            npc_row = "       "
            for c in range(6):
                coord = f"{r},{c}"
                npcs_here = []
                for nid, pos in roaming.items():
                    if pos == coord:
                        npcs_here.append(nid.replace("npc_", ""))
                cell = cells.get(coord, {})
                if cell.get("owner_npc_id"):
                    owner = cell["owner_npc_id"].replace("npc_", "")
                    if owner not in npcs_here:
                        npcs_here.append(owner)
                if coord == PHROLOVA_HOME:
                    npcs_here.append("弗洛洛")
                label = " ".join(npcs_here) if npcs_here else ""
                npc_row += f"{label:<17}"
            lines.append(npc_row)
            if r < 5:
                lines.append("       " + "─" * 87)
            lines.append("")
        return "\n".join(lines)

    def render_cell_detail(self, coord: str) -> str:
        cell = self.get_cell_by_coord(coord)
        if not cell:
            return f"格子 {coord} 不存在。"
        parts = [
            f"📍 ({coord}) {cell.get('name', '')}",
            f"类型: {cell.get('kind', '')}",
            f"描述: {cell.get('description', '')}",
            f"面积: {cell.get('size_estimate', '')}",
            f"步行: {cell.get('walk_time', '')}",
            f"温度: {cell.get('temperature', '')}",
            f"经济: {cell.get('economy', '')}",
            f"人口: {cell.get('population_density', '')}",
        ]
        buildings = cell.get("buildings", [])
        if buildings:
            parts.append("─── 建筑 ───")
            for b in buildings:
                owner = (
                    f" [所有者: {b.get('owner_npc_id')}]"
                    if b.get("owner_npc_id")
                    else ""
                )
                parts.append(f"  • {b.get('name')}（{b.get('purpose')}）{owner}")
                if b.get("description"):
                    parts.append(f"    {b.get('description')}")
        if cell.get("owner_npc_id"):
            parts.append(f"NPC: {cell['owner_npc_id']}")
        if cell.get("is_npc_home"):
            parts.append("🏠 是NPC的家")
        parts.append(f"访问: {cell.get('visit_count', 0)} 次")
        return "\n".join(parts)
