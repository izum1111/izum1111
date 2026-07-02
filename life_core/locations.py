"""
Locations and city-state changes.

The location list is a small editable map.  Built-in locations are refreshed
when their ids match, while user-created locations are kept.
"""

from __future__ import annotations

from .storage import JsonStore, stable_id


DEFAULT_LOCATIONS = [
    {
        "id": "loc_nanxi_courtyard",
        "name": "南溪巷大宅院",
        "kind": "home",
        "mood": "弗洛洛在乡下住的大宅院。院墙不高，葡萄架下有长桌，雨天能听见瓦檐滴水，邻居喊一声就像隔着半个家。",
        "price_level": 0.86,
        "tags": ["home", "village", "courtyard", "rest", "neighbor"],
    },
    {
        "id": "loc_nanxi_lane",
        "name": "南溪巷",
        "kind": "street",
        "mood": "窄巷、晒衣绳、石阶和总会有人停下来打趣的门口。大家互相认识，谁家今天炖了汤，半条巷子都知道。",
        "price_level": 0.82,
        "tags": ["village", "neighbor", "daily", "street"],
    },
    {
        "id": "loc_shared_dining_yard",
        "name": "晒谷坪长桌",
        "kind": "community",
        "mood": "晒谷坪旁边摆着可折叠长桌，节气、生日、孩子考完试、谁家钓到鱼，都能变成邻里聚餐的理由。",
        "price_level": 0.78,
        "tags": ["village", "food", "neighbor", "festival", "rest"],
    },
    {
        "id": "loc_rice_fields",
        "name": "南溪小田地",
        "kind": "field",
        "mood": "几块小田离巷口不远，稻谷季节有水声和青气。不是落后，只是城市边缘保留下来的慢生活。",
        "price_level": 0.72,
        "tags": ["village", "field", "rice", "walk", "rest"],
    },
    {
        "id": "loc_lotus_pond",
        "name": "小荷塘",
        "kind": "pond",
        "mood": "荷叶、旧竹竿、水边泥印和孩子们压低声音抓泥鳅的地方。夏天蚊子多，但晚风很轻。",
        "price_level": 0.7,
        "tags": ["village", "pond", "fish", "children", "rest"],
    },
    {
        "id": "loc_bamboo_hill",
        "name": "后山小林",
        "kind": "woods",
        "mood": "一片不大的林子，坡上有旧洞口和孩子们编出来的探险路线。走深了会听见城市道路很远的声音。",
        "price_level": 0.7,
        "tags": ["village", "woods", "children", "adventure", "rest"],
    },
    {
        "id": "loc_lane_school",
        "name": "巷口小学",
        "kind": "school",
        "mood": "村落里孩子们一起上学的地方，铃声一响，整条巷子都会短暂安静，然后又被放学的脚步声填满。",
        "price_level": 0.85,
        "tags": ["village", "school", "children", "teaching", "neighbor"],
    },
    {
        "id": "loc_corner_store",
        "name": "马叔小卖部",
        "kind": "shop",
        "mood": "巷口小卖部，矿泉水、酱油、蚊香、彩票和八卦都摆在同一个柜台边。",
        "price_level": 0.82,
        "tags": ["village", "shop", "daily", "lottery", "neighbor"],
    },
    {
        "id": "loc_city_mall_complex",
        "name": "澄桥剧院商场",
        "kind": "city_complex",
        "mood": "几里地外就是现代商场、超市、影院和剧院连在一起的街区。玻璃幕墙亮起来时，和南溪巷像两个相邻的梦。",
        "price_level": 1.24,
        "tags": ["city", "mall", "theatre", "concert", "shopping", "food"],
    },
    {
        "id": "loc_city_supermarket",
        "name": "澄桥大超市",
        "kind": "shop",
        "mood": "货架很亮，进口奶酪、打折蔬菜、厨房纸和临期甜点都在这里。省钱和想买点好的会同时发生。",
        "price_level": 1.02,
        "tags": ["city", "supermarket", "food", "shopping", "daily"],
    },
    {
        "id": "loc_city_studio_23f",
        "name": "城里二十三楼小寝室",
        "kind": "home",
        "mood": "弗洛洛在城里租的小寝室。下班晚了懒得赶回南溪巷时会住这里，窗外是车流、霓虹、楼下夜市和酒吧街的人声。",
        "price_level": 1.18,
        "tags": ["city", "home", "studio", "night", "rest"],
    },
    {
        "id": "loc_night_market_bar_street",
        "name": "二十三楼下夜市酒吧街",
        "kind": "nightlife",
        "mood": "夜市摊、酒吧门口、路边吉他和年轻男女互相勾着肩走过的人潮。热闹得近乎不真实。",
        "price_level": 1.32,
        "tags": ["city", "night", "food", "bar", "music", "crowd"],
    },
    {
        "id": "loc_south_piano_room",
        "name": "城南琴房",
        "kind": "work",
        "mood": "楼道有旧木地板味，下午能听见学生断断续续的音阶。这里适合短课，不适合把人绑成长期工作。",
        "price_level": 1.0,
        "tags": ["work", "student", "piano", "teaching"],
    },
    {
        "id": "loc_east_music_hall",
        "name": "城东小音乐厅",
        "kind": "concert",
        "mood": "后台窄，灯光旧，但观众离舞台很近。临时替班、短演出和人脉消息常从这里冒出来。",
        "price_level": 1.1,
        "tags": ["work", "concert", "network"],
    },
    {
        "id": "loc_old_bookstall",
        "name": "旧书摊",
        "kind": "shop",
        "mood": "纸页潮湿，常混着雨后铁栏杆的味道。偶尔能翻到没人要却让人放不下的旧谱。",
        "price_level": 0.8,
        "tags": ["book", "memory", "art", "score", "goal"],
    },
    {
        "id": "loc_luthier_shop",
        "name": "段宏的旧琴坊",
        "kind": "shop",
        "mood": "木屑、松香和旧火炉的味道，墙上挂着几把几乎不标价的琴，其中有一把手工红木小提琴。",
        "price_level": 1.6,
        "tags": ["instrument", "goal", "violin", "shop"],
    },
    {
        "id": "loc_river_walk",
        "name": "澄桥河边步道",
        "kind": "walk",
        "mood": "从城里回南溪巷方向会经过的河边路。天气好时，她会用走路替代一段地铁，让自己慢下来。",
        "price_level": 0.74,
        "tags": ["city", "walk", "transport", "rest", "frugal"],
    },
    {
        "id": "loc_lane_bus_stop",
        "name": "南溪巷口公交站",
        "kind": "transport",
        "mood": "几里地外的城市从这里开始变近。站牌旧，车来得不算准，但能把乡下和剧院商场接起来。",
        "price_level": 0.8,
        "tags": ["village", "city", "transport", "daily"],
    },
    {
        "id": "loc_copy_shop",
        "name": "澄桥复印装订店",
        "kind": "shop",
        "mood": "复印机热起来有一股纸粉味。总谱、合同、旧谱扫描和临时装订都可能在这里耽误时间。",
        "price_level": 0.96,
        "tags": ["city", "score", "daily", "work"],
    },
    {
        "id": "loc_mall_quiet_restaurant",
        "name": "商场二层安静餐厅",
        "kind": "restaurant",
        "mood": "不算便宜，但座位之间隔得远。她和泉偶尔会来这里吃一顿像样的饭。",
        "price_level": 1.38,
        "tags": ["city", "mall", "food", "friend", "wealthy"],
    },
    {
        "id": "loc_community_clinic",
        "name": "南溪社区诊所",
        "kind": "clinic",
        "mood": "小诊所离巷口不远，感冒药、创可贴和邻居们压低声音讲的近况都在这里。",
        "price_level": 0.9,
        "tags": ["village", "clinic", "neighbor", "daily"],
    },
]


_MOJIBAKE_MARKERS = ("寮楁礇", "鍩庡", "涓€", "濂规", "鐞", "鏃х", "杩戞", "闄堢")


def _looks_corrupt(row: dict) -> bool:
    text = " ".join(str(row.get(key, "")) for key in ("name", "mood", "kind"))
    return sum(1 for marker in _MOJIBAKE_MARKERS if marker in text) >= 2


class LocationManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("locations")

    def ensure_defaults(self) -> None:
        existing = self.store.ensure_json(
            "locations", "locations.json", default=DEFAULT_LOCATIONS
        )
        if not isinstance(existing, list):
            existing = []

        defaults_by_id = {item["id"]: item for item in DEFAULT_LOCATIONS}
        result: list[dict] = []
        seen: set[str] = set()

        for row in existing:
            if not isinstance(row, dict):
                continue
            row_id = str(row.get("id") or "")
            if row_id in defaults_by_id:
                result.append(dict(defaults_by_id[row_id]))
                seen.add(row_id)
            elif row_id and not _looks_corrupt(row):
                result.append(row)
                seen.add(row_id)

        for item in DEFAULT_LOCATIONS:
            if item["id"] not in seen:
                result.append(dict(item))

        if result != existing:
            self.store.write_json("locations", "locations.json", data=result)
        self.store.ensure_json("locations", "changes.json", default=[])

    def locations(self) -> list[dict]:
        self.ensure_defaults()
        return self.store.read_json("locations", "locations.json", default=[])

    def get(self, location_id: str) -> dict | None:
        for loc in self.locations():
            if loc.get("id") == location_id:
                return loc
        return None

    def by_tags(self, tags: list[str], limit: int = 3) -> list[dict]:
        items = self.locations()
        items.sort(
            key=lambda loc: len(set(tags) & set(loc.get("tags", []))), reverse=True
        )
        return items[:limit]

    def record_change(
        self, date: str, location_id: str, change: str, impact: str = ""
    ) -> dict:
        loc = self.get(location_id) or {"name": location_id}
        row = {
            "id": stable_id(date, location_id, change),
            "date": date,
            "location_id": location_id,
            "location_name": loc.get("name", location_id),
            "change": change,
            "impact": impact,
        }
        self.store.append_unique_list_item("locations", "changes.json", item=row)
        return row

    def apply_change(
        self,
        date: str,
        location_id: str,
        change: str,
        impact: str = "",
        price_delta: float = 0.0,
        tags: list[str] | None = None,
    ) -> dict:
        locations = self.locations()
        changed_loc = None
        for loc in locations:
            if loc.get("id") == location_id:
                if price_delta:
                    old = float(loc.get("price_level", 1.0))
                    loc["price_level"] = round(max(0.5, min(2.5, old + price_delta)), 3)
                if impact:
                    loc["recent_impact"] = impact
                if tags:
                    merged = list(dict.fromkeys(list(loc.get("tags", [])) + tags))
                    loc["tags"] = merged[:14]
                changed_loc = loc
                break
        if changed_loc:
            self.store.write_json("locations", "locations.json", data=locations)
        row = self.record_change(date, location_id, change, impact)
        if price_delta:
            row["price_delta"] = round(price_delta, 3)
        return row

    def recent_changes(self, limit: int = 5) -> list[dict]:
        changes = self.store.read_json("locations", "changes.json", default=[])
        return changes[-limit:]

    def context_for_prompt(self, tags: list[str] | None = None) -> str:
        tags = tags or []
        locs = self.by_tags(tags, limit=5) if tags else self.locations()[:5]
        lines = ["地点背景："]
        for loc in locs:
            lines.append(f"- {loc.get('name')}: {loc.get('mood')}")
        for change in self.recent_changes(4):
            lines.append(
                f"- 近期变化：{change.get('location_name')}：{change.get('change')}"
            )
        return "\n".join(lines)
