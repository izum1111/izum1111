"""
NPC state and storyline manager.

NPCs are independent small lives in the world.  Their daily changes can create
work leads, comfort spending, goal pressure, consequences, and RAG memories.
"""

from __future__ import annotations

import random
from typing import Any

from .models import NPC, WorldState
from .storage import JsonStore, stable_id


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return round(max(low, min(high, value)), 3)


DEFAULT_NPCS = [
    # ═══════════════════════════════════════════════
    # 重要NPC（sub_type=important）
    # ═══════════════════════════════════════════════
    # ── 泉（保留·深化）──
    {
        "id": "npc_quan",
        "name": "泉",
        "role": "青梅竹马 / 重要朋友",
        "sub_type": "important",
        "movement_type": "fixed",
        "home_grid": "5,5",
        "relationship": 0.86,
        "trust": 0.82,
        "pressure": 0.02,
        "current_state": "最近在城里和南溪巷之间来回，会自然地问弗洛洛要不要顺路吃饭或听一场演出。",
        "recent_story": "泉发来一张新的演出海报，没有催她，只说也许她会想看。那种语气她很熟。",
        "next_possible_events": [
            "约餐厅",
            "发演出海报",
            "提醒她别又忘了吃饭",
            "陪她从音乐厅附近慢慢走一段",
        ],
        "tags": [
            "friend",
            "childhood_friend",
            "quan",
            "food",
            "daily",
            "city",
            "music",
            "important",
        ],
        "metadata": {
            "user_id": "1249274500",
            "address_names": ["泉"],
            "home_area": "澄桥城区",
            "connection": "青梅竹马、演出后的安静陪伴和日常消费诱因",
            "closeness_note": "对泉可以更松一点、更熟一点，也更敢轻轻怼他。",
        },
    },
    # ── 薯条上将（花匠·新增）──
    {
        "id": "npc_general_shu",
        "name": "薯条上将",
        "role": "花匠 / 花店老板 / 花卉市场经营者",
        "sub_type": "important",
        "movement_type": "fixed",
        "home_grid": "0,4",
        "owned_buildings": [
            "bld_flower_shop_main",
            "bld_flower_field",
            "bld_flower_greenhouse",
            "bld_flower_market_stalls",
        ],
        "relationship": 0.10,
        "trust": 0.10,
        "pressure": 0.20,
        "current_state": "正在培育新一批玫瑰品种，对花粉过敏但从不承认。",
        "recent_story": "新到的花种子中混进了一株野蔷薇，开得比所有玫瑰都好看，他每天都要去看一眼。",
        "next_possible_events": [
            "赶早市出货",
            "给新花种换土",
            "拒绝一个不懂花的大订单",
            "在花田边发现一株野花",
        ],
        "tags": ["flower", "shop", "market", "nature", "important"],
        "npc_params": {
            "allergy_level": 0.3,
            "daily_sales_target": 200,
            "flower_stock": 1560,
        },
        "metadata": {
            "user_id": "3469548474",
            "address_names": ["薯条", "薯条老师", "薯条上将"],
            "home_area": "花卉园区",
            "connection": "花店/花田/花市经营者",
        },
    },
    # ── 鱼（博物馆标本·新增）──
    {
        "id": "npc_fish",
        "name": "鱼",
        "role": "博物馆标本（风干的鱼）",
        "sub_type": "important",
        "movement_type": "passive",
        "home_grid": "0,0",
        "current_grid": "0,0",
        "relationship": 0.0,
        "trust": 0.0,
        "pressure": 0.0,
        "current_state": "在博物馆储藏室的旧标本柜里安静地待着，通风口偶尔有风穿过。",
        "recent_story": "今天又被风吹到了柜子边缘，在黑猫注视下悬在柜沿上晃了晃。",
        "next_possible_events": [
            "被风吹到地上",
            "被黑猫叼走",
            "被管理员放回原处",
            "在窗台上晒太阳",
        ],
        "tags": ["fish", "museum", "specimen", "quiet", "important"],
        "npc_params": {
            "wind_threshold": 0.6,
            "cat_move_p": 0.15,
            "hardness": 1.0,
            "diary_style": "environment_record",
        },
        "metadata": {
            "user_id": "1084870787",
            "address_names": ["鱼", "真骨鱼", "鱼老师"],
            "home_area": "古镇博物馆储藏室",
            "connection": "被动存在，环境叙事",
        },
    },
    # ── 凉（自由的大象·新增）──
    {
        "id": "npc_liang",
        "name": "凉",
        "role": "自由的大象 / 全城吉祥物",
        "sub_type": "important",
        "movement_type": "roaming",
        "home_grid": "",
        "current_grid": "",
        "relationship": 0.0,
        "trust": 0.0,
        "pressure": 0.0,
        "current_state": "今天不知道晃到哪个区域去了。有人说在花田看见了她，有人说在牌坊大道。",
        "recent_story": "昨天在古镇入口踩翻了一个水果摊，摊主笑着把香蕉捡起来说「大象来过，今天运气好」。",
        "next_possible_events": [
            "踩坏花田",
            "撞倒围墙",
            "躺在路中间晒太阳",
            "追着一只蝴蝶跑",
            "到河边喝水",
        ],
        "tags": ["elephant", "roaming", "auspicious", "free", "important"],
        "npc_params": {
            "move_probability": 0.60,
            "max_move_steps": 1,
            "destruct_p": 0.2,
            "auspicious": True,
        },
        "metadata": {
            "user_id": "2689001124",
            "address_names": ["凉老师", "凉", "凉皇"],
            "home_area": "全地图",
            "connection": "自由移动，被动破坏，居民视为吉祥物",
        },
    },
    # ── 羽墨（黑猫·新增）──
    {
        "id": "npc_yumo",
        "name": "羽墨",
        "role": "流浪黑猫 / 故事观察者",
        "sub_type": "important",
        "movement_type": "roaming",
        "home_grid": "",
        "current_grid": "0,0",
        "relationship": 0.05,
        "trust": 0.05,
        "pressure": 0.0,
        "current_state": "蹲在某个屋顶上，尾巴慢慢地甩着，看下面的世界。",
        "recent_story": "昨天在赛马场宿舍的马厩横梁上趴了一下午，看着整宵安眠睡了一整个上午。",
        "next_possible_events": [
            "观察薯条上将种花",
            "在博物馆屋顶上晒太阳",
            "和别的猫打架",
            "跟在凉后面",
        ],
        "tags": ["cat", "roaming", "observer", "fighter", "important"],
        "npc_params": {
            "move_probability": 0.60,
            "max_move_steps": 2,
            "observe_random_p": 0.1,
            "min_gap_days": 3,
            "fight_power": 0.95,
        },
        "metadata": {
            "user_id": "3038545204",
            "address_names": ["羽墨", "羽墨老师"],
            "home_area": "全地图（初始博物馆旁）",
            "connection": "流浪观察者，猫的视角",
        },
    },
    # ── 整宵安眠（赛马娘·马·新增）──
    {
        "id": "npc_all_night_sleeper",
        "name": "整宵安眠",
        "role": "赛马娘 / 中长距离追马跑者",
        "sub_type": "important",
        "movement_type": "fixed",
        "home_grid": "1,5",
        "owned_buildings": [
            "bld_racetrack_arch",
            "bld_racetrack_stands",
            "bld_racetrack_track",
            "bld_stable_dorm",
            "bld_betting_hall",
        ],
        "relationship": 0.08,
        "trust": 0.10,
        "pressure": 0.15,
        "current_state": "神鬼二象性中——看昨晚睡得好不好。今天暂时还是神状态。",
        "recent_story": "昨天训练时在最后200米发力，教练夸了一句。她装作不在意但耳朵高兴地转了转。",
        "next_possible_events": [
            "晨练时冲刺",
            "失眠导致鬼状态",
            "赛后洗澡时哼歌",
            "和别的马娘聊天",
        ],
        "tags": ["horse", "uma_musume", "racer", "racetrack", "important"],
        "npc_params": {
            "sleep_quality": 0.7,
            "state": "god",
            "race_distance": "middle_long",
            "best_style": "closing",
        },
        "metadata": {
            "user_id": "1134063438",
            "address_names": ["西修老师", "西修", "小茂密"],
            "home_area": "赛马区(1,5)",
            "connection": "赛马娘，神鬼二象性",
        },
    },
    # ── 柳絮（白鸽·新增）──
    {
        "id": "npc_pigeon_liuxu",
        "name": "柳絮",
        "role": "自由白鸽 / 天空巡游者",
        "sub_type": "important",
        "movement_type": "roaming",
        "home_grid": "",
        "relationship": 0.06,
        "trust": 0.05,
        "pressure": 0.01,
        "current_state": "在古镇上空一圈圈盘旋，偶尔落在某家屋顶上歪头看下面的人。",
        "recent_story": "昨天落在薯条上将的花棚顶上，站了很久——不知道是看花还是等薯条。",
        "next_possible_events": [
            "在空中盘旋三圈后落在陌生屋顶",
            "在民俗广场偷吃别人掉的面包屑",
            "对着一个看起来很严肃的人拉了一泡",
            "停在旧书摊的遮雨棚上歪头看陆伯整理书",
            "飞到赛马城看台上混在鸽群里蹭投食",
        ],
        "tags": ["pigeon", "roaming", "sky", "bird", "mischief", "important"],
        "npc_params": {
            "move_probability": 0.75,
            "max_move_steps": 3,
            "poop_probability": 0.08,
        },
        "metadata": {
            "user_id": "1527736886",
            "address_names": ["柳絮", "柳絮老师", "咕咕咕"],
            "home_area": "全图巡游",
            "connection": "天空视角的随机观察者和恶作剧者",
        },
    },
    # ═══════════════════════════════════════════════
    # 普通NPC（sub_type 默认 = "normal"）
    # ═══════════════════════════════════════════════
    # ── 原有NPC：保留不动 ──
    # ── 由重要NPC降级的普通NPC（原名已修复）──
    {
        "id": "npc_student_nanxi",
        "name": "南希",
        "role": "邻居学生 / 钢琴课学生",
        "relationship": 0.42,
        "trust": 0.48,
        "pressure": 0.36,
        "current_state": "准备音乐学院初试，家里希望她改学更稳定的专业。",
        "recent_story": "上节课结束时问能不能多加一次课，说得很轻。",
        "next_possible_events": ["请求加课", "考试前崩溃", "送来便宜但认真挑的茶"],
        "tags": ["student", "work", "neighbor", "school", "piano"],
        "metadata": {"home_area": "南溪巷", "connection": "短课收入和邻里压力"},
    },
    {
        "id": "npc_luthier_shen",
        "name": "段宏",
        "role": "制琴师",
        "relationship": 0.18,
        "trust": 0.22,
        "pressure": 0.08,
        "current_state": "旧琴坊的制琴师，手里有一把弗洛洛反复看过的红木小提琴。",
        "recent_story": "妻子去世后只做了三把琴，每把背板内侧都刻了一句短诗。",
        "next_possible_events": ["琴只保留到周五", "邀请试琴", "提醒她别用钱衡量音色"],
        "tags": ["instrument", "goal", "shop", "violin"],
        "metadata": {"home_area": "旧琴坊", "connection": "高价值目标和物品故事"},
    },
    {
        "id": "npc_music_hall_chen",
        "name": "陈理人",
        "role": "城东小音乐厅负责人",
        "relationship": 0.31,
        "trust": 0.34,
        "pressure": 0.2,
        "current_state": "常在缺指挥或替班时想起弗洛洛。",
        "recent_story": "知道她能力很强，也知道她不喜欢被长时间绑定。",
        "next_possible_events": ["临时替班指挥", "介绍赞助人", "压低报酬引发拒绝"],
        "tags": ["work", "concert", "network", "city"],
        "metadata": {"home_area": "城东小音乐厅", "connection": "短期专业工作"},
    },
    {
        "id": "npc_aunt_lin",
        "name": "林姨",
        "role": "隔壁婶婶 / 邻里饭桌组织者",
        "relationship": 0.53,
        "trust": 0.46,
        "pressure": 0.08,
        "current_state": "知道每家锅里今天煮了什么，也总能把聚餐说成顺手多做了几道菜。",
        "recent_story": "上次晒谷坪长桌吃饭时，林姨边夹菜边笑弗洛洛太会把自己藏起来。",
        "next_possible_events": ["邻里长桌饭", "送来一碗汤", "打趣她和泉"],
        "tags": ["neighbor", "food", "village", "daily"],
        "metadata": {"home_area": "南溪巷", "connection": "邻里聚餐和情绪缓冲"},
    },
    {
        "id": "npc_grandpa_zhao",
        "name": "谢老头",
        "role": "小田地照看人 / 钓鱼老手",
        "relationship": 0.39,
        "trust": 0.43,
        "pressure": 0.06,
        "current_state": "每天去小田地看水，也会在小荷塘边慢慢修旧竹竿。",
        "recent_story": "他说稻谷长得好不好不用急着下结论，等一场雨就知道了。",
        "next_possible_events": ["喊她看稻谷", "借鱼竿", "讲旧洞口的故事"],
        "tags": ["neighbor", "field", "pond", "village", "rest"],
        "metadata": {"home_area": "南溪巷", "connection": "休息和乡野日常"},
    },
    {
        "id": "npc_twins_xiaoman_xiaoyu",
        "name": "小满和小雨",
        "role": "巷子里的孩子 / 探险发起人",
        "relationship": 0.34,
        "trust": 0.31,
        "pressure": 0.14,
        "current_state": "两个孩子总在巷口小学、荷塘和后山小林之间跑来跑去。",
        "recent_story": "他们把旧洞口叫作秘密基地，认真邀请弗洛洛担任临时总指挥。",
        "next_possible_events": ["抓泥鳅", "探山洞", "围观练琴"],
        "tags": ["children", "school", "pond", "woods", "village"],
        "metadata": {"home_area": "南溪巷", "connection": "轻微打扰和生活感"},
    },
    {
        "id": "npc_teacher_he",
        "name": "江尽老师",
        "role": "巷口小学音乐老师",
        "relationship": 0.28,
        "trust": 0.3,
        "pressure": 0.18,
        "current_state": "学校音乐课器材不多，但她很愿意让孩子们多听一点真的演奏。",
        "recent_story": "江尽老师问过弗洛洛是否愿意偶尔给孩子们做一节小课，时间可以很短。",
        "next_possible_events": ["小学音乐小课", "孩子合唱排练", "借用旧谱架"],
        "tags": ["school", "children", "teaching", "work", "village"],
        "metadata": {"home_area": "巷口小学", "connection": "低压短课和邻里关系"},
    },
    {
        "id": "npc_uncle_ma",
        "name": "马叔",
        "role": "小卖部老板 / 偶尔载人去城里",
        "relationship": 0.35,
        "trust": 0.32,
        "pressure": 0.05,
        "current_state": "守着巷口小卖部，柜台上永远有蚊香、彩票和刚听来的消息。",
        "recent_story": "马叔说去澄桥商场那几里路不远，有时候他进货可以顺路带人。",
        "next_possible_events": ["顺路搭车", "彩票小奖", "听到商场活动"],
        "tags": ["neighbor", "shop", "transport", "lottery", "village"],
        "metadata": {"home_area": "南溪巷口", "connection": "通勤和小事件"},
    },
    {
        "id": "npc_cousin_yaoyao",
        "name": "瑶瑶",
        "role": "年轻邻居 / 城里夜市熟人",
        "relationship": 0.3,
        "trust": 0.26,
        "pressure": 0.11,
        "current_state": "白天在商场兼职，晚上常和朋友去二十三楼下的夜市酒吧街。",
        "recent_story": "她觉得弗洛洛城里小寝室的窗景很酷，常问她要不要下楼吃点东西。",
        "next_possible_events": ["夜市邀约", "酒吧门口遇见", "商场打折消息"],
        "tags": ["neighbor", "city", "night", "food", "mall"],
        "metadata": {"home_area": "澄桥城区", "connection": "城市夜生活和消费诱因"},
    },
    {
        "id": "npc_security_luo",
        "name": "罗叔",
        "role": "二十三楼公寓保安",
        "relationship": 0.22,
        "trust": 0.3,
        "pressure": 0.04,
        "current_state": "记得弗洛洛偶尔很晚回来，会把电梯口那盏灯留得亮一点。",
        "recent_story": "他说楼下夜市吵归吵，但半夜买热粥很方便。",
        "next_possible_events": ["提醒快递", "借伞", "说楼下酒吧太吵"],
        "tags": ["city", "studio", "night", "daily"],
        "metadata": {"home_area": "二十三楼公寓", "connection": "城市小寝室生活细节"},
    },
    {
        "id": "npc_bar_singer_yan",
        "name": "软软",
        "role": "夜市酒吧驻唱",
        "relationship": 0.16,
        "trust": 0.18,
        "pressure": 0.16,
        "current_state": "在楼下酒吧驻唱，嗓音有点哑，但对临时合奏很敏感。",
        "recent_story": "她听说弗洛洛会小提琴，半开玩笑说哪天救场可以分她一半小费。",
        "next_possible_events": ["酒吧短合奏", "夜里听见熟悉旋律", "拒绝太吵的邀约"],
        "tags": ["city", "night", "music", "work", "bar"],
        "metadata": {"home_area": "夜市酒吧街", "connection": "短演出和夜间气氛"},
    },
    {
        "id": "npc_chef_hao",
        "name": "郝师傅",
        "role": "澄桥商场餐厅主厨",
        "relationship": 0.18,
        "trust": 0.2,
        "pressure": 0.07,
        "current_state": "商场餐厅的主厨，偶尔会给熟人留一份没有写进菜单的当日菜。",
        "recent_story": "他听过弗洛洛演奏，觉得她吃饭太省时会影响手感。",
        "next_possible_events": ["牛排折扣", "餐厅留座", "送一份热汤"],
        "tags": ["city", "mall", "food", "comfort"],
        "metadata": {"home_area": "澄桥剧院商场", "connection": "富裕时的舒适消费"},
    },
    {
        "id": "npc_patron_meng",
        "name": "孟岚",
        "role": "剧院赞助人 / 艺术基金联系人",
        "relationship": 0.12,
        "trust": 0.14,
        "pressure": 0.24,
        "current_state": "偶尔出现在城东小音乐厅，欣赏弗洛洛的能力，但还不清楚她的边界。",
        "recent_story": "孟岚提过短期出国大师课资助，条件还没谈开。",
        "next_possible_events": ["赞助面谈", "大师课消息", "边界不清导致拒绝"],
        "tags": ["patron", "network", "concert", "study", "city"],
        "metadata": {"home_area": "剧院圈", "connection": "赞助机会和自由边界"},
    },
    {
        "id": "npc_copyshop_qiu",
        "name": "邱姐",
        "role": "复印装订店老板",
        "relationship": 0.2,
        "trust": 0.24,
        "pressure": 0.06,
        "current_state": "澄桥复印店老板，认得弗洛洛常来装订总谱，也知道她不喜欢被催。",
        "recent_story": "她会把急件说得很直接：能赶就赶，赶不了就别硬接。",
        "next_possible_events": ["总谱装订延误", "旧谱扫描优惠", "临时校对小活"],
        "tags": ["city", "score", "shop", "work", "daily"],
        "metadata": {
            "home_area": "澄桥复印装订店",
            "connection": "旧谱、合同和短校对工作",
        },
    },
    {
        "id": "npc_bus_driver_fan",
        "name": "范师傅",
        "role": "南溪巷口公交司机",
        "relationship": 0.18,
        "trust": 0.22,
        "pressure": 0.03,
        "current_state": "常开南溪巷到澄桥城区那班车，知道弗洛洛有时宁愿走路也不想挤车。",
        "recent_story": "他会提醒哪段路修了，哪天晚班车可能提前收。",
        "next_possible_events": ["顺路提醒", "雨天晚班车", "车上遇见熟人"],
        "tags": ["village", "city", "transport", "daily"],
        "metadata": {"home_area": "南溪巷口公交站", "connection": "通勤选择和省钱路线"},
    },
    {
        "id": "npc_clinic_dr_yu",
        "name": "余医生",
        "role": "社区诊所医生",
        "relationship": 0.16,
        "trust": 0.28,
        "pressure": 0.08,
        "current_state": "南溪社区诊所医生，见过弗洛洛疲劳到手冷的时候还说自己没事。",
        "recent_story": "她讲话不重，但会把休息这件事说得没有商量余地。",
        "next_possible_events": ["提醒休息", "开一点常备药", "看见邻居求助信息"],
        "tags": ["village", "clinic", "rest", "neighbor"],
        "metadata": {"home_area": "南溪社区诊所", "connection": "疲劳保护和现实身体感"},
    },
    {
        "id": "npc_bookstall_old_lu",
        "name": "陆伯",
        "role": "旧书摊摊主",
        "relationship": 0.21,
        "trust": 0.25,
        "pressure": 0.04,
        "current_state": "旧书摊摊主，知道哪些旧谱是真没人要，哪些是懂的人才会翻第二遍。",
        "recent_story": "他上次留了一本带批注的旧总谱，说弗洛洛不买也可以先看看。",
        "next_possible_events": ["旧谱上新", "手写批注线索", "便宜但占地方的谱箱"],
        "tags": ["book", "score", "goal", "city", "daily"],
        "metadata": {"home_area": "旧书摊", "connection": "旧谱收藏和低压艺术消费"},
    },
]


_MOJIBAKE_MARKERS = ("寮楁礇", "鍩庡", "涓€", "濂规", "鐞", "鏃х", "杩戞", "闄堢", "娉")


def _text_corrupt(text: Any) -> bool:
    value = str(text or "")
    return sum(1 for marker in _MOJIBAKE_MARKERS if marker in value) >= 2


def _row_corrupt(row: dict) -> bool:
    text = " ".join(
        str(row.get(key, ""))
        for key in ("name", "role", "current_state", "recent_story")
    )
    return _text_corrupt(text)


class NPCManager:
    def __init__(self, store: JsonStore):
        self.store = store
        self.store.ensure_dir("npcs")

    def ensure_defaults(self) -> None:
        existing = self.store.ensure_json(
            "npcs", "npcs.json", default=[dict(item) for item in DEFAULT_NPCS]
        )
        if not isinstance(existing, list):
            existing = []

        defaults_by_id = {item["id"]: item for item in DEFAULT_NPCS}
        rows: list[dict] = []
        seen: set[str] = set()

        for row in existing:
            if not isinstance(row, dict):
                continue
            row_id = str(row.get("id") or "")
            if row_id in defaults_by_id:
                rows.append(self._merge_builtin_row(row, defaults_by_id[row_id]))
                seen.add(row_id)
            elif row_id and not _row_corrupt(row):
                rows.append(row)
                seen.add(row_id)

        for item in DEFAULT_NPCS:
            if item["id"] not in seen:
                rows.append(dict(item))

        if rows != existing:
            self.store.write_json("npcs", "npcs.json", data=rows)

        self.store.ensure_json("npcs", "relationships.json", default={})
        self.store.ensure_json("npcs", "storylines.json", default={})
        self.store.ensure_json("npcs", "daily_story_log.json", default=[])
        self.store.ensure_json("npcs", "profiles.json", default={})
        self._sync_profiles_from_rows(rows)
        # Ensure roaming NPCs have an initial current_grid
        import random

        all_coords = [f"{r},{c}" for r in range(6) for c in range(6)]
        roster_changed = False
        for row in rows:
            if isinstance(row, dict) and row.get("movement_type") == "roaming":
                if not row.get("current_grid", "").strip():
                    row["current_grid"] = random.choice(all_coords)
                    roster_changed = True
        if roster_changed:
            self.store.write_json("npcs", "npcs.json", data=rows)

    def _merge_builtin_row(self, old: dict, default: dict) -> dict:
        if _row_corrupt(old):
            return dict(default)
        merged = dict(default)
        for key in (
            "name",
            "relationship",
            "trust",
            "pressure",
            "current_state",
            "recent_story",
            "sub_type",
            "movement_type",
            "home_grid",
            "current_grid",
            "role",
            "tags",
        ):
            if key in old and old[key] not in ("", None, []):
                if key == "tags" and isinstance(old[key], list):
                    merged[key] = list(set(old[key]) | set(merged.get(key, [])))
                    continue
                if key in (
                    "name",
                    "current_state",
                    "recent_story",
                    "role",
                ) and _text_corrupt(old[key]):
                    continue
                merged[key] = old[key]
        if isinstance(old.get("npc_params"), dict):
            merged["npc_params"] = {**merged.get("npc_params", {}), **old["npc_params"]}
        if isinstance(old.get("metadata"), dict):
            meta = dict(default.get("metadata", {}))
            meta.update(old["metadata"])
            merged["metadata"] = meta
        return merged

    def npcs(self) -> list[NPC]:
        self.ensure_defaults()
        return [
            NPC.from_dict(row)
            for row in self.store.read_json("npcs", "npcs.json", default=[])
        ]

    def get(self, npc_id: str) -> NPC | None:
        for npc in self.npcs():
            if npc.id == npc_id:
                return npc
        return None

    def upsert(self, npc: NPC) -> None:
        self.store.upsert_list_item("npcs", "npcs.json", item=npc.to_dict())

    def profiles(self) -> dict[str, Any]:
        self.ensure_defaults()
        return self.store.read_json("npcs", "profiles.json", default={})

    def rename(self, npc_id: str, name: str) -> dict[str, Any]:
        self.ensure_defaults()
        name = str(name or "").strip()
        if not npc_id or not name:
            return {"ok": False, "error": "missing_npc_id_or_name"}

        npcs = self.npcs()
        old_name = ""
        changed = False
        for npc in npcs:
            if npc.id == npc_id:
                old_name = npc.name
                npc.name = name
                changed = True
                break
        if not changed:
            return {"ok": False, "error": "npc_not_found", "id": npc_id}

        self.store.write_json("npcs", "npcs.json", data=[npc.to_dict() for npc in npcs])

        daily_log = self.store.read_json("npcs", "daily_story_log.json", default=[])
        for row in daily_log:
            if isinstance(row, dict) and row.get("npc_id") == npc_id:
                row["name"] = name
        self.store.write_json("npcs", "daily_story_log.json", data=daily_log)

        storylines = self.store.read_json("npcs", "storylines.json", default={})
        if isinstance(storylines, dict):
            for row in storylines.get(npc_id, []):
                if isinstance(row, dict) and "name" in row:
                    row["name"] = name
            self.store.write_json("npcs", "storylines.json", data=storylines)

        profiles = self.store.read_json("npcs", "profiles.json", default={})
        if isinstance(profiles, dict) and npc_id in profiles:
            profiles[npc_id]["name"] = name
            self.store.write_json("npcs", "profiles.json", data=profiles)

        return {"ok": True, "id": npc_id, "old_name": old_name, "name": name}

    def update_story(
        self,
        date: str,
        npc_id: str,
        state: str = "",
        story: str = "",
        pressure_delta: float = 0.0,
        dialogue: str = "",
        emotional_state: str = "",
    ) -> NPC | None:
        npc = self.get(npc_id)
        if not npc:
            return None
        if state:
            npc.current_state = state
        if story:
            npc.recent_story = story
        if dialogue:
            npc.dialogue = dialogue
        if emotional_state:
            npc.emotional_state = emotional_state
        npc.pressure = _clamp(npc.pressure + pressure_delta)
        self.upsert(npc)
        data = self.store.read_json("npcs", "storylines.json", default={})
        if not isinstance(data, dict):
            data = {}
        entry = {
            "id": stable_id(date, npc_id, state, story, dialogue),
            "date": date,
            "state": state,
            "story": story,
            "pressure_delta": pressure_delta,
        }
        if dialogue:
            entry["dialogue"] = dialogue
        if emotional_state:
            entry["emotional_state"] = emotional_state
        data.setdefault(npc_id, []).append(entry)
        data[npc_id] = data[npc_id][-180:]
        self.store.write_json("npcs", "storylines.json", data=data)
        self._touch_profile(npc, date)
        return npc

    def daily_story_updates(
        self, date: str, world_state: WorldState
    ) -> list[dict[str, Any]]:
        """Advance every NPC a small deterministic step for this date."""
        self.ensure_defaults()
        records = []
        daily_log = self.store.read_json("npcs", "daily_story_log.json", default=[])
        existing_ids = {row.get("id") for row in daily_log if isinstance(row, dict)}

        for npc in self.npcs():
            event = self._daily_event_for(npc, date, world_state)
            if not event:
                continue
            record_id = stable_id(date, "npc_daily", npc.id, event.get("key", ""))
            if record_id in existing_ids:
                continue

            npc.current_state = event.get("state", npc.current_state)
            npc.recent_story = event.get("story", npc.recent_story)
            npc.relationship = _clamp(
                npc.relationship + float(event.get("relationship_delta", 0))
            )
            npc.trust = _clamp(npc.trust + float(event.get("trust_delta", 0)))
            npc.pressure = _clamp(npc.pressure + float(event.get("pressure_delta", 0)))
            self.upsert(npc)

            record = {
                "id": record_id,
                "date": date,
                "npc_id": npc.id,
                "name": npc.name,
                "role": npc.role,
                "state": npc.current_state,
                "story": npc.recent_story,
                "relationship": npc.relationship,
                "trust": npc.trust,
                "pressure": npc.pressure,
                "tags": npc.tags,
                "importance": event.get("importance", 0.42),
                "impacts": event.get("impacts", []),
            }
            dialogue = self._dialogue_for_npc(npc, date, event)
            if dialogue:
                record["dialogue"] = dialogue
                npc.dialogue = dialogue
                self.upsert(npc)
            emotional_state = self._emotional_state_for_npc(npc, event)
            if emotional_state:
                record["emotional_state"] = emotional_state
                npc.emotional_state = emotional_state
                self.upsert(npc)
            records.append(record)
            daily_log.append(record)
            self._append_storyline(npc.id, record)
            self._touch_profile(npc, date, record)

        self.store.write_json("npcs", "daily_story_log.json", data=daily_log[-1200:])
        return records

    def _dialogue_for_npc(self, npc: NPC, date: str, event: dict) -> str:
        """Return a dialogue line for an NPC if today's event warrants one."""
        key = event.get("key", "")
        rng = random.Random(stable_id("npc_dialogue", date, npc.id, key))
        dialog_map: dict[str, list[str]] = {
            "npc_quan": [
                "吃了吗？没吃的话一起。",
                "海报发你了，感兴趣的话说一声。",
                "你最近有没有好好吃饭。",
            ],
            "npc_student_nanxi": [
                "老师……如果麻烦的话就算了。",
                "我练了，但有一段还是过不去。",
                "没事的，我自己再练练。",
            ],
            "npc_luthier_shen": [
                "把弓换了试试。",
                "音色这种东西，你听久了就知道了。嗯。",
                "这把琴不是用钱衡量的东西。",
            ],
            "npc_aunt_lin": [
                "不用特意来，不忙就过来喝一碗。",
                "今天炖了汤，你忙就不用来。",
                "你和泉到底怎么回事？我就是问问，不说也行。",
            ],
            "npc_teacher_he": [
                "如果下星期有时间，来给孩子们上一节吧。",
                "孩子们最近在排合唱，想到你如果来，他们会很安静地听。",
                "谱架又坏了一个，旧的实在撑不住了。",
            ],
            "npc_bar_singer_yan": [
                "嗓子今天不太行，你救救我。",
                "今晚要加一首，你要不要下来，小费分你一半。",
                "不来也没事，我知道上面比较安静。",
            ],
            "npc_music_hall_chen": [
                "不急，你看时间。",
                "报酬不会低，但也不会轻松。",
                "他不一定合适，但你可以先知道有这个事。",
            ],
            "npc_uncle_ma": [
                "城里商场有活动。",
                "要不要搭车？今天去城里。",
                "你上次的彩票没中。",
            ],
            "npc_bookstall_old_lu": [
                "这本你翻过没有？",
                "不买也可以先看看。",
                "手写的批注，懂的人会翻第二遍。",
            ],
            "npc_grandpa_zhao": [
                "今天水浅。",
                "稻谷快了。",
            ],
            "npc_cousin_yaoyao": [
                "听说了吗？夜市新开了一家。",
                "今晚夜市很热闹，来不来？",
                "打折，我帮你看了，不是智商税的那种。",
            ],
        }
        pool = dialog_map.get(npc.id, [])
        if not pool:
            return ""
        if rng.random() < 0.35:
            return rng.choice(pool)
        return ""

    def _emotional_state_for_npc(self, npc: NPC, event: dict) -> str:
        key = event.get("key", "")
        pressure = npc.pressure
        pressure_map: dict[str, str] = {
            "meal_invite": "期待",
            "quiet_checkin": "平静",
            "comfort_food": "满足",
            "background_daily": "平静",
        }
        if key in pressure_map:
            return pressure_map[key]
        if pressure > 0.6:
            return "烦躁"
        if pressure > 0.35:
            return "焦虑"
        if npc.relationship > 0.7 and pressure < 0.2:
            return "期待"
        if npc.relationship < 0.2:
            return "平静"
        return "平静"

    def _daily_event_for(
        self, npc: NPC, date: str, state: WorldState
    ) -> dict[str, Any] | None:
        rng = random.Random(
            stable_id(
                "npc_daily", date, npc.id, state.current_date, round(state.balance, 2)
            )
        )
        roll = rng.random()

        if npc.id == "npc_quan":
            if roll < 0.4:
                cost = 280 if state.spending_temperature >= 0.55 else 150
                return {
                    "key": "meal_invite",
                    "state": "泉今天也在城里，傍晚问她要不要顺路吃点东西。",
                    "story": "他说得很轻，好像只是刚好路过，但其实把餐厅、雨停的时间和回南溪巷的车都看好了。",
                    "relationship_delta": 0.018,
                    "trust_delta": 0.012,
                    "importance": 0.58,
                    "impacts": [
                        {
                            "type": "opportunity",
                            "title": "和泉吃一顿像样的晚饭",
                            "kind": "comfort_meal",
                            "days_valid": 2,
                            "cost": cost,
                            "fatigue": -0.02,
                            "desire": 0.64,
                            "pressure": 0.08,
                            "description": "不是必须的安排，但会让今天从账本里稍微抬起头。",
                        },
                        {
                            "type": "consequence",
                            "kind": "friend_afterglow",
                            "intensity": 0.34,
                            "text": "有人把邀请说得像顺路，反而让她更容易答应。",
                            "days": 1,
                            "tags": ["friend", "food"],
                        },
                    ],
                }
            return self._background_event(
                npc,
                "quiet_checkin",
                "泉发来一张新的演出海报，没有催她，只说也许她会想看。",
                0.44,
            )

        if npc.id == "npc_music_hall_chen":
            if roll < 0.38 and state.work_fatigue < 0.72:
                income = 3600 if state.reputation < 0.55 else 4600
                return {
                    "key": "conducting_lead",
                    "state": "陈理人听说下周可能缺一位替班指挥，先把消息压住没有群发。",
                    "story": "他知道弗洛洛不喜欢被长时间绑定，所以只问她能不能留一个晚上。",
                    "relationship_delta": 0.01,
                    "trust_delta": 0.01,
                    "pressure_delta": 0.018,
                    "importance": 0.64,
                    "impacts": [
                        {
                            "type": "opportunity",
                            "title": "城东小音乐厅替班指挥",
                            "kind": "conducting",
                            "days_valid": 3,
                            "income": income,
                            "fatigue": 0.32,
                            "desire": 0.42,
                            "pressure": 0.36,
                            "description": "短期、专业、可拒绝。报酬不错，但会消耗一整个晚上的精神。",
                        },
                        {
                            "type": "network_change",
                            "channel": "concert",
                            "delta": 0.025,
                            "reason": "陈理人继续把短期演出机会优先告诉她。",
                            "reputation_delta": 0.006,
                            "importance": 0.54,
                        },
                    ],
                }
            return self._background_event(
                npc,
                "hall_minor_news",
                "城东小音乐厅换了新的排练时间表，他在名单边上留了一个很浅的问号。",
                0.38,
            )

        if npc.id == "npc_teacher_he" and roll < 0.42:
            return {
                "key": "school_music_class",
                "state": "江尽老师今天在巷口小学排孩子合唱，旧谱架又坏了一个。",
                "story": "她问弗洛洛能不能下周来做一节很短的小提琴示范课，孩子们会很安静地听。",
                "relationship_delta": 0.01,
                "trust_delta": 0.012,
                "importance": 0.56,
                "impacts": [
                    {
                        "type": "opportunity",
                        "title": "巷口小学短小提琴示范课",
                        "kind": "teaching",
                        "days_valid": 4,
                        "income": 450,
                        "fatigue": 0.1,
                        "desire": 0.4,
                        "pressure": 0.18,
                        "description": "时间短，收入不高，但会让南溪巷的孩子们记住一次真正的演奏。",
                    }
                ],
            }

        if npc.id == "npc_bar_singer_yan" and roll < 0.34:
            return {
                "key": "bar_rescue_song",
                "state": "软软今晚嗓子有点哑，酒吧老板又临时想加一首小提琴伴奏。",
                "story": "她把话说得像玩笑：如果弗洛洛愿意下楼救一首，今晚小费分她一半。",
                "relationship_delta": 0.008,
                "pressure_delta": 0.012,
                "importance": 0.55,
                "impacts": [
                    {
                        "type": "opportunity",
                        "title": "夜市酒吧救一首短合奏",
                        "kind": "performance",
                        "days_valid": 1,
                        "income": 900,
                        "fatigue": 0.14,
                        "desire": 0.33,
                        "pressure": 0.28,
                        "description": "很短，也很吵。可以赚钱，但她完全有权利因为不想下楼而拒绝。",
                    }
                ],
            }

        if npc.id == "npc_patron_meng" and roll < 0.26:
            return {
                "key": "patron_boundary",
                "state": "孟岚让助理发来一场大师课的资料，条件写得礼貌但不够清楚。",
                "story": "弗洛洛看了两遍，没有立刻回复。她想听课，但不想被赞助变成一条绳子。",
                "pressure_delta": 0.025,
                "importance": 0.6,
                "impacts": [
                    {
                        "type": "opportunity",
                        "title": "和孟岚谈一次短期大师课资助",
                        "kind": "study",
                        "days_valid": 7,
                        "income": 0,
                        "fatigue": 0.16,
                        "desire": 0.54,
                        "pressure": 0.46,
                        "description": "只谈一次，不接受模糊绑定。她可以在任何让自己不舒服的地方停下。",
                    },
                    {
                        "type": "consequence",
                        "kind": "boundary_pressure",
                        "intensity": 0.42,
                        "text": "好的机会和不清楚的边界同时出现，让她需要多留一点心。",
                        "days": 2,
                        "tags": ["patron", "boundary"],
                    },
                ],
            }

        if npc.id == "npc_copyshop_qiu":
            if roll < 0.38:
                return {
                    "key": "score_copy_delay",
                    "state": "邱姐今天把一摞装订好的总谱放在柜台边，旁边还压着几页急着校对的手写谱。",
                    "story": "她问弗洛洛要不要顺手看几页，钱不多，但边界很清楚，今天看完今天结束。",
                    "trust_delta": 0.01,
                    "pressure_delta": 0.008,
                    "importance": 0.5,
                    "impacts": [
                        {
                            "type": "opportunity",
                            "title": "帮邱姐校对几页手写谱",
                            "kind": "score",
                            "days_valid": 2,
                            "income": 950,
                            "fatigue": 0.15,
                            "desire": 0.32,
                            "pressure": 0.24,
                            "description": "短页总谱校对，只做几页，不会演变成长时间工作。",
                        }
                    ],
                }
            return self._background_event(
                npc,
                "copy_shop_wait",
                "复印机今天卡纸三次，邱姐一边修一边说这种机器和人一样，累了就要停。",
                0.38,
            )

        if npc.id == "npc_bus_driver_fan":
            if roll < 0.36:
                return {
                    "key": "bus_route_tip",
                    "state": "范师傅说晚班车今晚可能提前收，去城里最好别拖到太晚。",
                    "story": "这不是大事，却会影响她今天是走路、省钱，还是直接打车回南溪巷。",
                    "trust_delta": 0.008,
                    "importance": 0.42,
                    "impacts": [
                        {
                            "type": "direct",
                            "title": "巷口公交晚班提醒",
                            "text": "通勤不是背景板。晚班车、雨和疲劳会改变她今天的交通选择。",
                            "tags": ["transport", "village", "city"],
                            "importance": 0.42,
                        }
                    ],
                }
            return self._background_event(
                npc,
                "bus_window",
                "公交从澄桥城区开回南溪巷时，车窗上晃过去一片商场灯和水田黑影。",
                0.36,
            )

        if npc.id == "npc_clinic_dr_yu":
            if roll < 0.42 or state.work_fatigue > 0.62:
                return {
                    "key": "rest_warning",
                    "state": "余医生看见弗洛洛手背有点凉，问她最近是不是又把工作排得太紧。",
                    "story": "她没有夸张，也没有吓人，只是把休息说成今天必须要认真对待的事。",
                    "pressure_delta": -0.01,
                    "trust_delta": 0.012,
                    "importance": 0.56,
                    "impacts": [
                        {
                            "type": "opportunity",
                            "title": "给自己留半天不接工作的时间",
                            "kind": "rest",
                            "days_valid": 2,
                            "fatigue": -0.18,
                            "desire": 0.58,
                            "pressure": 0.05,
                            "description": "不是逃避，是身体层面的必要留白。她不用为这半天解释。",
                        },
                        {
                            "type": "consequence",
                            "kind": "body_boundary",
                            "intensity": 0.42,
                            "text": "余医生的提醒让她更难继续假装自己不累。",
                            "days": 2,
                            "tags": ["rest", "clinic"],
                        },
                    ],
                }
            return self._background_event(
                npc,
                "clinic_small_talk",
                "社区诊所今天不忙，余医生把常备药盒重新贴了标签。",
                0.34,
            )

        if npc.id == "npc_bookstall_old_lu":
            if roll < 0.4:
                return {
                    "key": "annotated_score",
                    "state": "陆伯从书摊下面抽出一本带手写批注的旧总谱，说不是急着卖，只是觉得她会看懂。",
                    "story": "纸页有点潮，批注却很锋利。她说先不买，手指却停在价格那一页。",
                    "trust_delta": 0.01,
                    "importance": 0.58,
                    "impacts": [
                        {
                            "type": "goal_update",
                            "goal_id": "goal_old_mahler_score",
                            "action": "note",
                            "note": "陆伯留了一本带手写批注的旧总谱，让旧谱收藏不再只是抽象愿望。",
                            "importance": 0.58,
                        },
                        {
                            "type": "direct",
                            "title": "旧书摊的手写批注",
                            "text": "它不是必需品，但会让她之后几天少买几样没必要的小东西。",
                            "tags": ["score", "goal", "book"],
                            "importance": 0.48,
                        },
                    ],
                }
            return self._background_event(
                npc,
                "bookstall_rain",
                "旧书摊今天把防雨布压得很低，陆伯说潮气会让纸页先想起过去。",
                0.38,
            )

        return self._generic_tag_event(npc, roll, state)

    def _generic_tag_event(
        self, npc: NPC, roll: float, state: WorldState
    ) -> dict[str, Any]:
        tags = set(npc.tags)

        if "food" in tags or "comfort" in tags:
            cost = 220 if state.spending_temperature > 0.55 else 90
            return {
                "key": "comfort_food",
                "state": f"{npc.name}今天提到一顿热饭，语气像是在给平淡日子留个入口。",
                "story": "弗洛洛不一定会去，但这类邀请会轻轻推高她的消费欲望。",
                "relationship_delta": 0.006,
                "importance": 0.43,
                "impacts": [
                    {
                        "type": "opportunity",
                        "title": f"和{npc.name}顺路吃点好的",
                        "kind": "comfort_meal",
                        "days_valid": 2,
                        "cost": cost,
                        "fatigue": -0.02,
                        "desire": 0.46,
                        "pressure": 0.08,
                        "description": "小额舒适消费，不是必须，但会让日子更像自己的。",
                    }
                ]
                if roll < 0.4
                else [],
            }

        if "field" in tags or "pond" in tags:
            return {
                "key": "field_or_pond",
                "state": f"{npc.name}今天在田边或荷塘边待了很久。",
                "story": "稻谷、荷叶和旧竹竿把南溪巷的时间拉慢了一点。",
                "trust_delta": 0.006,
                "importance": 0.44,
                "impacts": [
                    {
                        "type": "opportunity",
                        "title": "去小田地和荷塘边透一口气",
                        "kind": "rest",
                        "days_valid": 2,
                        "fatigue": -0.1,
                        "desire": 0.62,
                        "pressure": 0.04,
                        "description": "不用花什么钱，只是从工作、账本和城市噪声里退出来一会儿。",
                    }
                ]
                if roll < 0.5
                else [],
            }

        if "children" in tags or "woods" in tags:
            return {
                "key": "children_adventure",
                "state": f"{npc.name}今天又把后山小林说成一张秘密地图。",
                "story": "孩子们认真商量要不要去旧洞口探险，还给弗洛洛留了一个临时总指挥的位置。",
                "relationship_delta": 0.005,
                "importance": 0.42,
                "impacts": [
                    {
                        "type": "direct",
                        "title": "孩子们的后山探险计划",
                        "text": "这件事不重要，却让南溪巷显得很活。",
                        "tags": ["children", "village", "daily"],
                        "importance": 0.4,
                    }
                ],
            }

        if "shop" in tags or "transport" in tags or "lottery" in tags:
            return {
                "key": "shop_news",
                "state": f"{npc.name}在巷口听到一点城里的消息。",
                "story": "澄桥剧院商场有活动，去城里不过几里地，远不到需要把日子切成两半。",
                "trust_delta": 0.005,
                "importance": 0.4,
                "impacts": [
                    {
                        "type": "direct",
                        "title": "巷口传来的城里消息",
                        "text": "现代城市的超市、剧院和商场一直在几里地外亮着。",
                        "tags": ["city", "village", "daily"],
                        "importance": 0.4,
                    }
                ],
            }

        if "night" in tags or "city" in tags:
            return {
                "key": "city_night",
                "state": f"{npc.name}今晚在城里的灯光、人声和夜市味道里出现了一次。",
                "story": "二十三楼窗外车水马龙，楼下年轻男女勾着肩走过，热闹和孤单都贴得很近。",
                "relationship_delta": 0.004,
                "importance": 0.42,
                "impacts": [
                    {
                        "type": "direct",
                        "title": "二十三楼外的城市夜景",
                        "text": "弗洛洛偶尔会在城里小寝室过夜，隔着玻璃看夜市和酒吧街的繁华。",
                        "tags": ["city", "night", "studio"],
                        "importance": 0.42,
                    }
                ],
            }

        return self._background_event(
            npc,
            "background_motion",
            f"{npc.name}今天也在自己的生活里轻微移动了一步。",
            0.32,
        )

    def _background_event(
        self, npc: NPC, key: str, story: str, importance: float
    ) -> dict[str, Any]:
        return {
            "key": key,
            "state": npc.current_state,
            "story": story,
            "pressure_delta": 0.0,
            "importance": importance,
            "impacts": [],
        }

    def _append_storyline(self, npc_id: str, record: dict[str, Any]) -> None:
        data = self.store.read_json("npcs", "storylines.json", default={})
        if not isinstance(data, dict):
            data = {}
        rows = data.setdefault(npc_id, [])
        if not any(
            row.get("id") == record.get("id") for row in rows if isinstance(row, dict)
        ):
            rows.append(
                {
                    "id": record.get("id"),
                    "date": record.get("date"),
                    "name": record.get("name"),
                    "state": record.get("state", ""),
                    "story": record.get("story", ""),
                    "relationship": record.get("relationship"),
                    "trust": record.get("trust"),
                    "pressure": record.get("pressure"),
                    "impacts": record.get("impacts", []),
                }
            )
        data[npc_id] = rows[-220:]
        self.store.write_json("npcs", "storylines.json", data=data)

    def _sync_profiles_from_rows(self, rows: list[dict]) -> None:
        profiles = self.store.read_json("npcs", "profiles.json", default={})
        if not isinstance(profiles, dict):
            profiles = {}
        changed = False
        valid_ids = set()
        for row in rows:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            npc = NPC.from_dict(row)
            valid_ids.add(npc.id)
            old = profiles.get(npc.id, {})
            profile = self._profile_from_npc(npc, old=old)
            if profile != old:
                profiles[npc.id] = profile
                changed = True
        for npc_id in list(profiles):
            if npc_id not in valid_ids and _text_corrupt(profiles[npc_id]):
                profiles.pop(npc_id, None)
                changed = True
        if changed:
            self.store.write_json("npcs", "profiles.json", data=profiles)

    def _touch_profile(self, npc: NPC, date: str, record: dict | None = None) -> None:
        profiles = self.store.read_json("npcs", "profiles.json", default={})
        if not isinstance(profiles, dict):
            profiles = {}
        old = profiles.get(npc.id, {})
        profile = self._profile_from_npc(npc, old=old)
        profile["last_seen"] = date or old.get("last_seen", "")
        profile["updated_at"] = date or old.get("updated_at", "")
        if record:
            profile["last_story_id"] = record.get("id", "")
            profile["last_story_date"] = record.get("date", date)
            profile["last_impacts"] = record.get("impacts", [])
        storylines = self.store.read_json("npcs", "storylines.json", default={})
        if isinstance(storylines, dict):
            profile["story_count"] = len(storylines.get(npc.id, []) or [])
        profiles[npc.id] = profile
        self.store.write_json("npcs", "profiles.json", data=profiles)

    DEEP_PROFILE_FIELDS = (
        "personality_traits",
        "personality_detail",
        "speech_pattern",
        "concerns",
        "current_life_stage",
        "secrets",
        "relationship_memories",
        "appearance_clues",
        "has_deep_profile",
    )

    def _profile_from_npc(self, npc: NPC, old: dict | None = None) -> dict:
        old = old or {}
        storylines = self.store.read_json("npcs", "storylines.json", default={})
        story_count = (
            len(storylines.get(npc.id, []) or [])
            if isinstance(storylines, dict)
            else int(old.get("story_count", 0) or 0)
        )
        old_note = old.get("profile_note", "")
        old_management = old.get("management_note", "")
        profile = {
            "id": npc.id,
            "name": npc.name,
            "role": npc.role,
            "tags": npc.tags,
            "relationship": npc.relationship,
            "trust": npc.trust,
            "pressure": npc.pressure,
            "current_state": npc.current_state,
            "recent_story": npc.recent_story,
            "next_possible_events": npc.next_possible_events,
            "first_seen": old.get("first_seen", ""),
            "last_seen": old.get("last_seen", ""),
            "updated_at": old.get("updated_at", ""),
            "story_count": story_count,
            "profile_note": old_note
            if old_note and not _text_corrupt(old_note)
            else self._default_profile_note(npc),
            "management_note": old_management
            if old_management and not _text_corrupt(old_management)
            else "可在世界页查看档案、改名，并通过每日世界更新继续积累故事线。",
            "metadata": npc.metadata,
        }
        for field in self.DEEP_PROFILE_FIELDS:
            if field in old:
                profile[field] = old[field]
        return profile

    def _default_profile_note(self, npc: NPC) -> str:
        tags = set(npc.tags)
        if "student" in tags or "school" in tags:
            return (
                "与教学、孩子、考试压力或巷口小学有关，可能间接影响弗洛洛的短课安排。"
            )
        if "instrument" in tags or "goal" in tags:
            return "与高价值物品、乐器故事和长期目标有关，可能推动新的消费目标。"
        if "work" in tags or "concert" in tags or "bar" in tags:
            return "与短期演出、替班、赞助或人脉机会有关，但不应发展成长时间压榨工作。"
        if "neighbor" in tags or "village" in tags:
            return "构成南溪巷熟人社会的一部分，会带来打趣、聚餐、闲聊和小麻烦。"
        if "night" in tags or "city" in tags:
            return "连接城里小寝室、夜市、酒吧街和现代城市生活。"
        return "世界中的独立人物，会随每日更新产生轻微变化。"

    def related(self, tags: list[str] | None = None, limit: int = 4) -> list[NPC]:
        tags = tags or []
        items = self.npcs()
        if tags:
            items.sort(
                key=lambda n: (
                    len(set(n.tags) & set(tags)),
                    n.relationship + n.trust + n.pressure,
                ),
                reverse=True,
            )
        else:
            items.sort(
                key=lambda n: n.relationship + n.trust + n.pressure, reverse=True
            )
        return items[:limit]

    def context_for_prompt(self, tags: list[str] | None = None) -> str:
        items = self.related(tags)
        if not items:
            return "今天没有特别浮上来的身边人。"
        lines = ["身边人变化："]
        for npc in items:
            base = f"- {npc.name}（{npc.role}）：{npc.current_state} {npc.recent_story}"
            if npc.dialogue:
                base += f" {npc.name}说：{npc.dialogue}"
            lines.append(base)
        return "\n".join(lines)

    # ═══════════════════════════════════════════
    # Task 3: NPC 双向影响
    # ═══════════════════════════════════════════

    def update_npc_after_interaction(
        self, npc_id: str, date: str, interaction_type: str = "social"
    ) -> NPC | None:
        """弗洛洛与NPC互动后更新NPC状态。"""
        npc = self.get(npc_id)
        if not npc:
            return None
        delta_map = {
            "work": (0.01, 0.01, 0.02),
            "social": (0.03, 0.02, 0.0),
            "goal": (0.02, 0.01, 0.01),
            "conflict": (-0.03, -0.02, 0.05),
        }
        rel_delta, trust_delta, pressure_delta = delta_map.get(
            interaction_type, (0.01, 0.01, 0.0)
        )
        npc.relationship = max(0.0, min(1.0, npc.relationship + rel_delta))
        npc.trust = max(0.0, min(1.0, npc.trust + trust_delta))
        npc.pressure = max(0.0, min(1.0, npc.pressure + pressure_delta))
        self.upsert(npc)
        self._record_interaction(npc_id, date, interaction_type, rel_delta, trust_delta)
        return npc

    def _record_interaction(
        self, npc_id: str, date: str, itype: str, rel_delta: float, trust_delta: float
    ) -> None:
        """记录互动历史。"""
        log = self.store.read_json("npcs", "interaction_log.json", default=[])
        log.append(
            {
                "id": stable_id(date, npc_id, itype, str(rel_delta)),
                "date": date,
                "npc_id": npc_id,
                "type": itype,
                "relationship_delta": rel_delta,
                "trust_delta": trust_delta,
            }
        )
        self.store.write_json("npcs", "interaction_log.json", data=log[-500:])

    def get_relationship(self, npc_id: str) -> dict:
        """获取NPC关系摘要。"""
        npc = self.get(npc_id)
        if not npc:
            return {"ok": False, "error": "not_found"}
        log = self.store.read_json("npcs", "interaction_log.json", default=[])
        recent = [x for x in log if x.get("npc_id") == npc_id][-20:]
        return {
            "ok": True,
            "npc_id": npc_id,
            "name": npc.name,
            "relationship": npc.relationship,
            "trust": npc.trust,
            "pressure": npc.pressure,
            "recent_interactions": recent,
        }

    def move_roamers(self) -> None:
        """移动所有 roaming NPC, 在世界推进前调用。"""
        import random

        all_coords = [(r, c) for r in range(6) for c in range(6)]

        defaults_map = {
            "npc_liang": (1, 0.60),
            "npc_yumo": (2, 0.60),
            "npc_pigeon_liuxu": (3, 0.75),
            "npc_twins_xiaoman_xiaoyu": (1, 0.40),
        }

        rows = self.store.read_json("npcs", "npcs.json", default=[])
        changed = False
        for npc in rows:
            if not isinstance(npc, dict):
                continue
            # Skip away NPCs
            if npc.get("status") == "away":
                continue
            if npc.get("movement_type") != "roaming":
                continue
            nid = npc.get("id", "")
            base_steps, move_chance = defaults_map.get(nid, (1, 0.5))
            params = npc.get("npc_params", {}) or {}
            base_steps = params.get("max_move_steps", base_steps)
            move_chance = params.get("move_probability", move_chance)

            if random.random() >= move_chance:
                continue

            steps = random.randint(1, max(1, base_steps))
            current = npc.get("current_grid", "").strip()
            if not current:
                current = random.choice([f"{r},{c}" for r, c in all_coords])
            cr, cc = map(int, current.split(","))

            for _ in range(steps):
                neighbors = []
                for dr, dc in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                    nr, nc = cr + dr, cc + dc
                    if 0 <= nr < 6 and 0 <= nc < 6:
                        neighbors.append(f"{nr},{nc}")
                if not neighbors:
                    break
                chosen = random.choice(neighbors)
                cr, cc = map(int, chosen.split(","))

            npc["current_grid"] = f"{cr},{cc}"
            changed = True

        if changed:
            self.store.write_json("npcs", "npcs.json", data=rows)

    def set_away(self, npc_id: str, reason: str = "", weeks: int = 2) -> dict:
        """Set NPC to away status for a period. Returns result dict."""
        rows = self.store.read_json("npcs", "npcs.json", default=[])
        for n in rows:
            if not isinstance(n, dict):
                continue
            if n.get("id") == npc_id:
                import datetime

                n["status"] = "away"
                n["away_reason"] = reason
                n["away_start"] = datetime.date.today().isoformat()
                n["away_weeks"] = weeks
                n["current_grid"] = ""  # Remove from map
                self.store.write_json("npcs", "npcs.json", data=rows)
                return {"ok": True, "npc_id": npc_id, "status": "away", "weeks": weeks}
        return {"ok": False, "error": "npc not found: " + npc_id}

    def return_away_npcs(self) -> list[str]:
        """Check and return any NPCs whose away period has ended."""
        import datetime

        today = datetime.date.today()
        rows = self.store.read_json("npcs", "npcs.json", default=[])
        returned = []
        for n in rows:
            if not isinstance(n, dict):
                continue
            if n.get("status") != "away":
                continue
            start_str = n.get("away_start", "")
            weeks = n.get("away_weeks", 2)
            try:
                start = datetime.date.fromisoformat(start_str)
                if (today - start).days >= weeks * 7:
                    n["status"] = "active"
                    n.pop("away_reason", None)
                    n.pop("away_start", None)
                    n.pop("away_weeks", None)
                    hg = n.get("home_grid", "")
                    n["current_grid"] = hg if hg else n.get("current_grid", "")
                    returned.append(n.get("name", n.get("id", "")))
                    # Reset relationship to 80% of pre-leave
                    if "relationship" in n:
                        n["relationship"] = round(n["relationship"] * 0.8, 4)
            except Exception:
                pass
        if returned:
            self.store.write_json("npcs", "npcs.json", data=rows)
        return returned
