"""
变量库管理模块。

变量库现在只作为手动素材库和历史数据查看入口，不再参与日记事实生成。
默认素材保持在现代生活、音乐学院、排练、演出、日常消费和人际关系范围内。
"""

import json
import os
import random
from typing import Any, Optional


FORBIDDEN_VAR_MARKERS = (
    "残星会",
    "残像",
    "彼岸空间",
    "乌洛波洛",
    "失亡彼岸",
    "频率神殿",
    "频率异常",
    "调律任务",
    "秘密护送任务",
    "陨石",
    "几百年",
    "数百年",
    "特莉丝",
    "伤痕",
    "克里斯托弗",
)


def _item_allowed(item: dict) -> bool:
    text = json.dumps(item, ensure_ascii=False)
    return not any(marker in text for marker in FORBIDDEN_VAR_MARKERS)


class VarLib:
    """单个变量库的管理类。"""

    def __init__(self, name: str, filepath: str):
        self.name = name
        self.filepath = filepath
        self.items: list[dict] = []
        self._load()

    def _load(self):
        """从 JSON 文件加载变量库，并清理早期废弃素材。"""
        if not os.path.exists(self.filepath):
            self.items = []
            return
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw_items = data if isinstance(data, list) else data.get("items", [])
            self.items = [
                item
                for item in raw_items
                if isinstance(item, dict) and _item_allowed(item)
            ]
            if len(self.items) != len(raw_items):
                self._save()
        except (json.JSONDecodeError, IOError):
            self.items = []

    def _save(self):
        """保存变量库到 JSON 文件。"""
        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(
                {"name": self.name, "items": self.items},
                f,
                ensure_ascii=False,
                indent=2,
            )

    def add(self, item: dict) -> int:
        """添加一个变量项，返回索引。"""
        self.items.append(item)
        self._save()
        return len(self.items) - 1

    def add_batch(self, items: list[dict]):
        """批量添加变量项。"""
        self.items.extend(item for item in items if _item_allowed(item))
        self._save()

    def remove(self, index: int) -> bool:
        """按索引删除变量项。"""
        if 0 <= index < len(self.items):
            self.items.pop(index)
            self._save()
            return True
        return False

    def edit(self, index: int, item: dict) -> bool:
        """按索引编辑变量项。"""
        if 0 <= index < len(self.items):
            self.items[index] = item
            self._save()
            return True
        return False

    def get(self, index: int) -> Optional[dict]:
        """按索引获取变量项。"""
        if 0 <= index < len(self.items):
            return self.items[index]
        return None

    def get_random(self, count: int = 1) -> list[dict]:
        """随机获取若干变量项。"""
        if not self.items:
            return []
        count = min(count, len(self.items))
        return random.sample(self.items, count)

    def get_random_value(self, field: str = "value") -> Any:
        """加权随机获取某个字段。权重: item.get("weight", 1)。"""
        if not self.items:
            return None
        weights = [item.get("weight", 1) for item in self.items]
        item = random.choices(self.items, weights=weights, k=1)[0]
        return item.get(field, item.get("value", str(item)))

    def search(self, keyword: str) -> list[dict]:
        """按关键词搜索变量项。"""
        results = []
        for item in self.items:
            item_str = json.dumps(item, ensure_ascii=False).lower()
            if keyword.lower() in item_str:
                results.append(item)
        return results

    def count(self) -> int:
        """返回变量项数量。"""
        return len(self.items)

    def list_all(self) -> list[dict]:
        """列出所有变量项。"""
        return self.items.copy()


class VarLibManager:
    """变量库总管理器。"""

    LIB_NAMES = [
        "names",
        "places",
        "organizations",
        "time_events",
        "events",
        "disasters",
        "anecdotes",
        "work",
        "career",
        "war",
        "epic",
        "food",
        "sleep",
        "concert",
        "weather",
        "mood",
        "thoughts",
        "activities",
        "encounters",
        "items",
        "rehearsal_tales",
        "city_vibes",
        "seasonal_reflections",
        "forgotten_objects",
        "street_observations",
        "late_night_moments",
    ]

    DEFAULT_ITEMS: dict[str, list[dict]] = {
        "names": [
            {"value": "泉", "type": "important_friend", "desc": "青梅竹马，很熟的人"},
            {"value": "林晓薇", "type": "female", "desc": "咖啡店老板，话很多"},
            {"value": "陈默", "type": "male", "desc": "书店店员，沉默寡言"},
            {"value": "苏雨桐", "type": "female", "desc": "音乐学院学生，容易紧张"},
            {"value": "韩墨白", "type": "male", "desc": "钢琴调音师，耳朵很准"},
            {"value": "许清歌", "type": "female", "desc": "合唱团指挥，同行"},
            {"value": "真骨鱼", "type": "male", "desc": "旧琴坊制琴师"},
            {"value": "唐若水", "type": "female", "desc": "图书馆管理员，推荐冷门书"},
        ],
        "places": [
            {"value": "音乐学院琴房", "type": "school", "desc": "走廊里总有人练音阶"},
            {
                "value": "城东小音乐厅",
                "type": "concert_hall",
                "desc": "后台窄，但观众离舞台很近",
            },
            {"value": "城南旧巷", "type": "street", "desc": "安静，适合慢慢走"},
            {
                "value": "旧书摊",
                "type": "bookstall",
                "desc": "偶尔能翻到手写批注的旧谱",
            },
            {
                "value": "真骨鱼的旧琴坊",
                "type": "workshop",
                "desc": "木屑、松香和旧火炉的味道",
            },
            {"value": "二十三楼小寝室", "type": "home", "desc": "地方不大，窗台有植物"},
            {"value": "便利店", "type": "shop", "desc": "排练后常路过"},
            {
                "value": "剧院商场",
                "type": "mall",
                "desc": "演出、短工和橱窗都在这里碰面",
            },
        ],
        "organizations": [
            {"value": "音乐学院", "type": "school", "desc": "读指挥相关方向"},
            {"value": "市立交响乐团", "type": "music", "desc": "本地大型乐团"},
            {"value": "城东小音乐厅", "type": "venue", "desc": "常有小型演出"},
            {"value": "独立室内乐小组", "type": "ensemble", "desc": "排练时间不算稳定"},
            {"value": "绿洲音乐节组委会", "type": "event", "desc": "偶尔发来合作消息"},
            {"value": "晨光唱片公司", "type": "business", "desc": "独立音乐厂牌"},
        ],
        "time_events": [
            {"value": "清晨五点", "type": "time", "desc": "窗外还没完全亮"},
            {"value": "上午十点", "type": "time", "desc": "琴房开始热闹"},
            {"value": "午后两点", "type": "time", "desc": "最容易犯困"},
            {"value": "傍晚六点", "type": "time", "desc": "排练结束的人往外走"},
            {"value": "深夜十一点", "type": "time", "desc": "适合写日记"},
            {"value": "梅雨季", "type": "season", "desc": "乐谱边角容易发潮"},
            {"value": "音乐节季", "type": "festival", "desc": "邀约和噪音一起变多"},
        ],
        "events": [
            {"value": "排练结束后去便利店买饭团", "type": "daily", "mood": "平静"},
            {"value": "被老师临时叫去旁听一节课", "type": "school", "mood": "专注"},
            {"value": "在旧书摊翻到一本带批注的总谱", "type": "music", "mood": "好奇"},
            {
                "value": "演出前把指挥棒落在琴房，又折回去拿",
                "type": "work",
                "mood": "紧张",
            },
            {
                "value": "泉发来消息，问她有没有好好吃饭",
                "type": "friend",
                "mood": "微暖",
            },
            {
                "value": "茶色镜片忘在包底，强光下右眼有点疼",
                "type": "health",
                "mood": "疲惫",
            },
            {"value": "窗台上的彼岸花开了一点", "type": "home", "mood": "安静"},
        ],
        "disasters": [
            {
                "value": "暴雨导致地铁晚点",
                "type": "traffic",
                "severity": "low",
                "desc": "排练差点迟到",
            },
            {
                "value": "琴房空调坏了",
                "type": "facility",
                "severity": "low",
                "desc": "所有人都练得没精神",
            },
            {
                "value": "演出场馆临时换灯光方案",
                "type": "venue",
                "severity": "medium",
                "desc": "强光让右眼不舒服",
            },
            {
                "value": "旧琴弦突然断了",
                "type": "instrument",
                "severity": "medium",
                "desc": "只好临时换备用弦",
            },
        ],
        "anecdotes": [
            {
                "value": "调音师说旧钢琴今天心情不好",
                "type": "music",
                "desc": "其实只是两个键不稳",
            },
            {
                "value": "排练室门口有人把节拍器忘在地上",
                "type": "daily",
                "desc": "它还在小声响",
            },
            {
                "value": "便利店阿姨记住了她常买的饭团口味",
                "type": "daily",
                "desc": "有点不好意思",
            },
            {
                "value": "书店店员把一本乐理书塞进打折区",
                "type": "book",
                "desc": "像在等她看见",
            },
        ],
        "work": [
            {
                "value": "给室内乐小组代排一晚",
                "type": "rehearsal",
                "desc": "钱不多，但节奏干净",
            },
            {
                "value": "为学生示范右手弓法",
                "type": "teaching",
                "desc": "说少一点，拉一遍就懂",
            },
            {
                "value": "整理一批旧乐谱",
                "type": "archive",
                "desc": "纸页很脆，要慢慢翻",
            },
            {
                "value": "参加小型弦乐演出",
                "type": "concert",
                "desc": "观众少，反而听得清楚",
            },
            {
                "value": "帮真骨鱼试记两把旧琴音色",
                "type": "workshop",
                "desc": "更像帮忙，不会被绑定",
            },
        ],
        "career": [
            {
                "value": "收到客座指挥邀约",
                "type": "opportunity",
                "desc": "要看排练时间能不能错开",
            },
            {
                "value": "独奏会录像被同学转发",
                "type": "recognition",
                "desc": "评论有点多，不太想看",
            },
            {
                "value": "老师建议她准备一次公开排练",
                "type": "school",
                "desc": "压力不小，但值得做",
            },
            {
                "value": "有人问她能不能长期带学生",
                "type": "teaching",
                "desc": "需要想清楚时间",
            },
        ],
        "war": [
            {"value": "排练时间和课程冲突", "type": "schedule", "desc": "只能重新排表"},
            {
                "value": "演出预算被压低",
                "type": "money",
                "desc": "现实问题会影响音色以外的东西",
            },
            {
                "value": "同组成员对速度处理意见不一",
                "type": "ensemble",
                "desc": "需要在下一次排练里解决",
            },
            {
                "value": "社交邀约太密",
                "type": "energy",
                "desc": "不是怕人，只是需要安静",
            },
        ],
        "epic": [
            {
                "value": "第一次把一整段排练真正压稳",
                "type": "growth",
                "desc": "手一抬，所有人都听见下一拍",
            },
            {
                "value": "在旧琴坊听见一把琴的声音后沉默很久",
                "type": "instrument",
                "desc": "喜欢，但价格也很真实",
            },
            {
                "value": "演出结束后没有立刻说话，只在后台坐了一会儿",
                "type": "concert",
                "desc": "掌声散了，身体才慢慢回来",
            },
        ],
        "food": [
            {"value": "便利店饭团", "type": "convenience", "desc": "排练后能迅速解决"},
            {"value": "深夜拉面", "type": "warm", "desc": "热气会让眼睛舒服一点"},
            {"value": "黑咖啡", "type": "drink", "desc": "不加糖，醒得快"},
            {"value": "街角小店的馄饨", "type": "warm", "desc": "老板娘会多加葱花"},
            {"value": "红醋栗果酱涂面包", "type": "favorite", "desc": "酸一点也没关系"},
            {"value": "什么都没吃", "type": "skip", "desc": "忘了，不值得夸"},
        ],
        "sleep": [
            {
                "value": "二十三楼小寝室",
                "type": "home",
                "desc": "旧钢琴靠墙，窗台有植物",
            },
            {
                "value": "音乐厅后台休息室",
                "type": "work",
                "desc": "演出结束后的短暂安静",
            },
            {"value": "巡演城市的小旅馆", "type": "travel", "desc": "每次都差不多"},
            {
                "value": "旧书摊旁的小咖啡店",
                "type": "rest",
                "desc": "坐着看谱，偶尔会睡着",
            },
            {"value": "没有睡好", "type": "insomnia", "desc": "眼睛疼，脑子停不下来"},
        ],
        "concert": [
            {"value": "小音乐厅独奏会", "type": "solo", "desc": "只拉小提琴，少说话"},
            {
                "value": "室内乐排练公开场",
                "type": "chamber",
                "desc": "距离近，细节藏不住",
            },
            {
                "value": "客座指挥一场学生乐团",
                "type": "conduct",
                "desc": "先把节奏稳住",
            },
            {
                "value": "街头音乐节短演出",
                "type": "festival",
                "desc": "嘈杂，但有时会遇到干净的瞬间",
            },
        ],
        "weather": [
            {"value": "晴朗", "type": "clear", "desc": "强光要小心"},
            {"value": "多云", "type": "cloudy", "desc": "适合出门"},
            {"value": "小雨", "type": "rain", "desc": "窗边的声音很稳"},
            {"value": "暴雨", "type": "rain", "desc": "回家路会麻烦"},
            {"value": "大风", "type": "wind", "desc": "谱夹要压好"},
            {"value": "闷热", "type": "hot", "desc": "排练室会很累"},
        ],
        "mood": [
            {"value": "平静", "type": "neutral", "desc": "能把事情一件一件排好"},
            {"value": "微暖", "type": "slight_positive", "desc": "不是很明显，但在"},
            {"value": "紧张", "type": "pressure", "desc": "演出前常见"},
            {"value": "疲惫", "type": "negative", "desc": "用眼太久或排练太满"},
            {"value": "好奇", "type": "positive", "desc": "遇到新的声音"},
            {"value": "矛盾", "type": "complex", "desc": "喜欢和负担同时出现"},
            {"value": "安静", "type": "neutral", "desc": "需要一点独处"},
        ],
        "thoughts": [
            {
                "value": "今天的节奏有点乱，先把最要紧的那一拍找回来。",
                "type": "daily",
                "trigger": "pressure",
            },
            {"value": "右眼有点疼。别问太细。", "type": "health", "trigger": "eye"},
            {
                "value": "泉又嘴硬。这个表情我见过。",
                "type": "friend",
                "trigger": "quan",
            },
            {
                "value": "钱的问题不浪漫，但会决定很多事。",
                "type": "money",
                "trigger": "expense",
            },
            {
                "value": "喜欢的东西可以先不买。先记住声音。",
                "type": "desire",
                "trigger": "instrument",
            },
            {"value": "人群不是问题，噪音才是。", "type": "social", "trigger": "crowd"},
            {
                "value": "今天如果能早点睡，就已经很好。",
                "type": "rest",
                "trigger": "night",
            },
        ],
        "activities": [
            {
                "value": "在小寝室练琴",
                "type": "indoor",
                "desc": "不拉太久，邻居也要休息",
            },
            {"value": "在音乐学院琴房读总谱", "type": "study", "desc": "铅笔削得很尖"},
            {"value": "去旧书摊翻谱", "type": "archive", "desc": "纸页潮，手要轻"},
            {
                "value": "和泉去便利店",
                "type": "friend",
                "desc": "没什么目的，也可以走一会儿",
            },
            {"value": "给窗台植物浇水", "type": "home", "desc": "彼岸花也在里面"},
            {"value": "整理下周排练表", "type": "planning", "desc": "不整理会乱"},
            {"value": "戴茶色镜片出门", "type": "health", "desc": "强光天更省事"},
        ],
        "encounters": [
            {
                "value": "在琴房门口遇到临时找谱的同学",
                "type": "school",
                "desc": "帮他指了一下柜子",
            },
            {
                "value": "在旧书摊遇到也翻总谱的人",
                "type": "music",
                "desc": "互相点头，没有多聊",
            },
            {"value": "在便利店碰见泉", "type": "friend", "desc": "他装作只是路过"},
            {
                "value": "在后台遇到紧张的学生",
                "type": "teaching",
                "desc": "让她先呼吸，再进拍",
            },
            {
                "value": "在旧琴坊遇到真骨鱼",
                "type": "workshop",
                "desc": "他又把那把琴拿出来了",
            },
        ],
        "items": [
            {"value": "旧小提琴", "type": "instrument", "desc": "用了很多年，声音很熟"},
            {"value": "旧钢琴", "type": "instrument", "desc": "有几个键不太稳"},
            {"value": "指挥棒", "type": "tool", "desc": "落拍前会先停一瞬"},
            {"value": "茶色镜片", "type": "health", "desc": "强光天需要"},
            {"value": "日程本", "type": "daily", "desc": "夹着几张票根"},
            {
                "value": "五线谱本",
                "type": "music",
                "desc": "写了很多只有自己看得懂的标记",
            },
            {"value": "窗台彼岸花", "type": "home", "desc": "别人问原因时，只说好看"},
        ],
    }

    def __init__(self, data_dir: str):
        self.data_dir = os.path.join(data_dir, "var_libs")
        os.makedirs(self.data_dir, exist_ok=True)
        self.libs: dict[str, VarLib] = {}
        self._init_all_libs()

    def _init_all_libs(self):
        """初始化所有变量库。"""
        for lib_name in self.LIB_NAMES:
            filepath = os.path.join(self.data_dir, f"{lib_name}.json")
            lib = VarLib(lib_name, filepath)
            if lib.count() == 0:
                default_items = self._get_default_items(lib_name)
                if default_items:
                    lib.add_batch(default_items)
            self.libs[lib_name] = lib

    def get_lib(self, name: str) -> Optional[VarLib]:
        """获取指定变量库。"""
        return self.libs.get(name)

    def create_lib(self, name: str, items: list[dict] = None) -> VarLib:
        """创建新的变量库。"""
        if name in self.libs:
            return self.libs[name]
        filepath = os.path.join(self.data_dir, f"{name}.json")
        lib = VarLib(name, filepath)
        if items:
            lib.add_batch(items)
        self.libs[name] = lib
        return lib

    def delete_lib(self, name: str) -> bool:
        """删除变量库。预定义库不可删除。"""
        if name in self.LIB_NAMES:
            return False
        if name in self.libs:
            filepath = os.path.join(self.data_dir, f"{name}.json")
            if os.path.exists(filepath):
                os.remove(filepath)
            del self.libs[name]
            return True
        return False

    def list_libs(self) -> dict[str, int]:
        """列出所有变量库及其项目数量。"""
        return {name: lib.count() for name, lib in self.libs.items()}

    def _get_default_items(self, lib_name: str) -> list[dict]:
        """获取变量库默认数据。"""
        return self.DEFAULT_ITEMS.get(lib_name, [])
