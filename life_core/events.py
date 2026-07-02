"""
Conditional event engine.

Events create money changes, damage, pending choices, ambient world texture, and
small consequences.  Event templates are editable from the dashboard.
"""

from __future__ import annotations

import random
from typing import Any

from .assets import AssetManager
from .consequences import ConsequenceManager
from .economy import EconomyManager
from .models import WorldState
from .opportunities import OpportunityManager
from .storage import JsonStore, stable_id
from .work import WorkManager


DEFAULT_EVENT_TEMPLATES = [
    {
        "id": "lottery_small_win",
        "kind": "income",
        "weight": 0.025,
        "amount": 200,
        "description": "路过马叔小卖部时随手买的彩票中了小奖。",
        "participants": [],
        "tags": ["village", "lottery", "money"],
    },
    {
        "id": "student_extra_lesson_paid",
        "kind": "income",
        "weight": 0.07,
        "amount": 600,
        "description": "凉临时加了一节课，下课时把课费转了过来。",
        "consequence": "钱到账很轻，但肩颈沉了一点。",
        "tags": ["work", "teaching", "student"],
        "participants": [],
    },
    {
        "id": "private_salon_bonus",
        "kind": "income",
        "weight": 0.03,
        "amount": 1800,
        "description": "私人沙龙结束后，有人额外塞了一只信封，说今晚的返场很值。",
        "consequence": "她不太喜欢被感谢，但钱放进包里时没有拒绝。",
        "tags": ["work", "salon", "money"],
        "participants": [],
    },
    {
        "id": "sheet_music_commission",
        "kind": "income",
        "weight": 0.05,
        "amount": 1100,
        "description": "整理旧谱的委托结清了，对方说字迹难认所以多补了一点。",
        "tags": ["work", "score"],
        "participants": [],
    },
    {
        "id": "mall_theatre_short_performance_paid",
        "kind": "income",
        "weight": 0.035,
        "amount": 2600,
        "description": "澄桥剧院商场的小型开幕短演结算了，时间不长，灯光却很刺眼。",
        "consequence": "报酬不低，但城市商场的热闹让她回家后仍有点发空。",
        "tags": ["work", "city", "mall", "theatre"],
        "participants": [],
    },
    {
        "id": "bar_rescue_song_tip",
        "kind": "income",
        "weight": 0.025,
        "amount": 900,
        "description": "夜市酒吧临时救了一首短合奏，软软把小费分给了她。",
        "consequence": "钱不多，但楼下的鼓点在耳朵里留得太久。",
        "tags": ["work", "night", "bar"],
        "participants": [],
    },
    {
        "id": "patient_donation",
        "kind": "expense",
        "weight": 0.035,
        "amount": -300,
        "description": "刷手机看到重病患者求助，还是伸了手。",
        "consequence": "钱少了一点，但心里安静了一点。",
        "tags": ["donation", "phone", "money"],
        "participants": [],
    },
    {
        "id": "concert_ticket_temptation",
        "kind": "expense",
        "weight": 0.04,
        "amount": -680,
        "description": "刷到一场很想听的室内乐演出，票价不便宜，但座位还在。",
        "consequence": "买完票以后她把页面关掉，像关掉一盏太亮的灯。",
        "tags": ["concert", "desire", "city"],
        "participants": [],
    },
    {
        "id": "rain_taxi",
        "kind": "expense",
        "weight": 0.055,
        "amount": -75,
        "description": "雨变大了。她没有继续走，伸手拦了一辆出租车。",
        "tags": ["transport", "rain", "city"],
        "participants": [],
    },
    {
        "id": "treat_quan_dinner",
        "kind": "expense",
        "weight": 0.03,
        "amount": -360,
        "description": "和泉去餐厅吃饭，最后她付了账。",
        "consequence": "账单不轻，但泉说好吃的时候，她没有后悔。",
        "tags": ["friend", "food", "city"],
        "participants": [],
    },
    {
        "id": "neighbor_long_table_dinner",
        "kind": "expense",
        "weight": 0.045,
        "amount": -88,
        "description": "晒谷坪长桌又摆起来了，她买了点水果和饮料带过去。",
        "consequence": "花得不多，但被邻居们轮流打趣了一整晚。",
        "tags": ["village", "neighbor", "food"],
        "participants": [],
    },
    {
        "id": "aunt_lin_sends_soup",
        "kind": "ambient",
        "weight": 0.05,
        "description": "林姨端来一碗汤，说只是顺手多做了，连碗都不用急着还。",
        "consequence": "南溪巷的熟人气让她不用解释自己今天有没有好好吃饭。",
        "tags": ["village", "neighbor", "food"],
        "participants": [],
    },
    {
        "id": "rice_field_walk",
        "kind": "ambient",
        "weight": 0.045,
        "description": "傍晚去小田地看稻谷，水面倒着天色，鞋底沾了一点泥。",
        "consequence": "账本和日程都离她远了一小段路。",
        "tags": ["village", "field", "rest"],
        "participants": [],
    },
    {
        "id": "lotus_pond_fishing",
        "kind": "ambient",
        "weight": 0.04,
        "description": "谢老头把旧竹竿递给她，让她在小荷塘边坐一会儿。",
        "consequence": "什么也没钓上来，但她没有觉得这段时间被浪费。",
        "tags": ["village", "pond", "rest"],
        "participants": [],
    },
    {
        "id": "loach_muddy_shoes",
        "kind": "expense",
        "weight": 0.03,
        "amount": -36,
        "description": "孩子们抓泥鳅时把泥点甩到她鞋面上，她路过小卖部买了湿巾和一瓶水。",
        "consequence": "她本来想板起脸，最后还是被两个孩子笑散了。",
        "tags": ["village", "children", "pond"],
        "participants": [],
    },
    {
        "id": "kids_cave_map",
        "kind": "ambient",
        "weight": 0.035,
        "description": "小满和小雨把后山旧洞口画成一张秘密地图，认真邀请她当总指挥。",
        "consequence": "这件事幼稚得要命，却让她觉得南溪巷很活。",
        "tags": ["village", "children", "woods"],
        "participants": [],
    },
    {
        "id": "school_music_help",
        "kind": "income",
        "weight": 0.035,
        "amount": 450,
        "description": "巷口小学请她做了一节很短的小提琴示范课，孩子们安静得出奇。",
        "consequence": "钱不多，但她走出教室时听见有人在走廊里学她刚拉过的旋律。",
        "tags": ["village", "school", "teaching", "work"],
        "participants": [],
    },
    {
        "id": "city_supermarket_bulk_buy",
        "kind": "expense",
        "weight": 0.04,
        "amount": -230,
        "description": "去澄桥大超市补了米、牛奶、厨房纸和一点临期甜点。",
        "consequence": "省钱和想让生活舒服一点，在同一个购物车里挤着。",
        "tags": ["city", "supermarket", "daily"],
        "participants": [],
    },
    {
        "id": "mall_steak_after_rich_day",
        "kind": "expense",
        "weight": 0.025,
        "amount": -520,
        "description": "余额看起来很安全，她忽然想在澄桥商场吃一顿真正的牛排。",
        "consequence": "她点单时只犹豫了半秒，像允许自己把今天过得更宽一点。",
        "tags": ["city", "mall", "food", "wealthy"],
        "participants": [],
    },
    {
        "id": "city_studio_overnight",
        "kind": "expense",
        "weight": 0.035,
        "amount": -68,
        "description": "下班太晚，她没有赶回南溪巷，在城里二十三楼小寝室过夜，顺手买了热粥和洗漱用品。",
        "consequence": "窗外车流和楼下夜市都很亮，她站在窗边看了一会儿。",
        "tags": ["city", "studio", "night"],
        "participants": [],
    },
    {
        "id": "night_market_noise",
        "kind": "ambient",
        "weight": 0.035,
        "description": "二十三楼下的夜市和酒吧街一直到很晚都没安静，年轻人互相勾着肩从灯里走过。",
        "consequence": "她隔着玻璃看了一会儿，觉得热闹离自己很近，又没有真的碰到她。",
        "tags": ["city", "night", "studio"],
        "participants": [],
    },
    {
        "id": "village_rain_roof",
        "kind": "ambient",
        "weight": 0.04,
        "description": "南溪巷下了一阵急雨，大宅院瓦檐滴水，院子里的葡萄叶被打得很亮。",
        "consequence": "雨声把她从手机和账本里拉出来了一会儿。",
        "tags": ["village", "courtyard", "rain"],
        "participants": [],
    },
    {
        "id": "neighbor_borrow_salt",
        "kind": "ambient",
        "weight": 0.035,
        "description": "隔壁来借盐，顺手带走了她门口那袋要丢的旧纸箱。",
        "consequence": "熟人社会的边界很近，但有时候近得刚刚好。",
        "tags": ["village", "neighbor", "daily"],
        "participants": [],
    },
    {
        "id": "violin_bumped",
        "kind": "asset_damage",
        "weight": 0.012,
        "amount": -1200,
        "asset_id": "asset_main_violin",
        "description": "演出后台有人转身太急，琴盒被撞了一下。",
        "consequence": "她说没事，但那声闷响留在耳朵里。",
        "tags": ["instrument", "damage", "work"],
        "participants": [],
    },
    {
        "id": "violin_string_change",
        "kind": "expense",
        "weight": 0.035,
        "amount": -260,
        "description": "琴弦已经撑到极限，还是换了新的。",
        "tags": ["instrument", "repair"],
        "participants": [],
    },
    {
        "id": "performance_clothes_cleaning",
        "kind": "expense",
        "weight": 0.022,
        "amount": -180,
        "description": "演出服袖口溅了雨水和灰，只好送去清洗。",
        "tags": ["work", "clothing"],
        "participants": [],
    },
    {
        "id": "old_score_found",
        "kind": "goal_seed",
        "weight": 0.035,
        "amount": -120,
        "description": "旧书摊翻到一叠没人要的手写谱，她还是买了下来。",
        "tags": ["score", "goal", "book"],
        "participants": [],
    },
    {
        "id": "hongmu_violin_page_reopened",
        "kind": "ambient",
        "weight": 0.035,
        "description": "她又打开了红木小提琴的照片，盯了十几秒后把页面关掉。",
        "consequence": "高价值目标把随手消费压住了一截。",
        "tags": ["goal", "instrument", "violin"],
        "participants": [],
    },
    {
        "id": "patron_card",
        "kind": "network",
        "weight": 0.018,
        "description": "演出后有人递来名片，说如果她想出国听大师课，可以聊聊资助。",
        "consequence": "她把名片夹进谱子里，没有立刻答应。",
        "tags": ["network", "patron", "study"],
        "participants": [],
    },
    {
        "id": "annoying_manager",
        "kind": "network",
        "weight": 0.016,
        "description": "一个新的负责人开始用很烦的语气安排排练时间，像在安排机器。",
        "consequence": "她忽然很清楚：这份活如果变得太蠢，她随时会走。",
        "tags": ["work", "boundary"],
        "participants": [],
    },
    {
        "id": "mall_theatre_poster",
        "kind": "ambient",
        "weight": 0.035,
        "description": "澄桥剧院商场换了新的演出海报，灯箱亮得像一整面小型舞台。",
        "consequence": "城市的演出机会离南溪巷只有几里地，并不遥远。",
        "tags": ["city", "mall", "concert"],
        "participants": [],
    },
    {
        "id": "neighbor_basket_exchange",
        "kind": "ambient",
        "weight": 0.04,
        "description": "林姨把一篮青菜放到门口，说谢老头田里摘多了，不拿就蔫了。",
        "consequence": "这顿饭忽然有了来处，她也少花了一点买菜的钱。",
        "tags": ["village", "neighbor", "food", "daily"],
        "participants": [],
    },
    {
        "id": "pond_child_lost_boot",
        "kind": "ambient",
        "weight": 0.028,
        "description": "小雨在荷塘边丢了一只雨靴，半条巷子的孩子都趴在水边帮忙找。",
        "consequence": "事情很小，却把下午拖得又慢又吵。她没有真的生气。",
        "tags": ["village", "children", "pond", "daily"],
        "participants": [],
    },
    {
        "id": "cave_flashlight_batteries",
        "kind": "expense",
        "weight": 0.025,
        "amount": -42,
        "description": "孩子们说后山旧洞口太黑，她路过小卖部买了两板电池和一只便宜手电。",
        "consequence": "她明明说自己不参与，最后还是把手电递给了他们。",
        "tags": ["village", "children", "woods", "shop"],
        "participants": [],
    },
    {
        "id": "studio_quiet_keyboard_tryout",
        "kind": "goal_seed",
        "weight": 0.022,
        "amount": 0,
        "description": "二十三楼小寝室隔壁有人夜里练琴，她忽然又去看静音电钢琴的页面。",
        "consequence": "城市小房间如果能练习，似乎就不只是临时过夜的地方。",
        "tags": ["city", "studio", "goal", "instrument"],
        "participants": [],
    },
    {
        "id": "supermarket_imported_cheese",
        "kind": "expense",
        "weight": 0.026,
        "amount": -96,
        "description": "澄桥大超市进口奶酪打折，她站了半分钟，最后还是拿了一小块。",
        "consequence": "这不像必要消费，但晚上切开时她没有后悔。",
        "tags": ["city", "supermarket", "food", "comfort"],
        "participants": [],
    },
    {
        "id": "city_walk_instead_subway",
        "kind": "ambient",
        "weight": 0.034,
        "description": "天气还好，她没有进地铁，沿着河边慢慢走回南溪巷方向。",
        "consequence": "省下的钱很少，但她需要这一段不被任何人安排的路。",
        "tags": ["city", "transport", "rest", "frugal"],
        "participants": [],
    },
    {
        "id": "rich_day_small_taxi",
        "kind": "expense",
        "weight": 0.02,
        "amount": -118,
        "description": "余额让人安心，她从商场出来后直接打车回南溪巷，没有和雨较劲。",
        "consequence": "车窗上的雨线让她觉得今天可以稍微对自己好一点。",
        "tags": ["city", "transport", "rain", "wealthy"],
        "participants": [],
    },
    {
        "id": "charity_followup_message",
        "kind": "ambient",
        "weight": 0.02,
        "description": "上次捐助的病人家属发来一句很短的感谢，她看完后没有回复。",
        "consequence": "钱已经花出去了，但那件事没有完全从心里离开。",
        "tags": ["donation", "phone", "afterglow"],
        "participants": [],
    },
    {
        "id": "violin_humidity_care",
        "kind": "expense",
        "weight": 0.027,
        "amount": -140,
        "description": "南溪巷连着下雨，她给琴盒补了干燥剂和一块新的擦琴布。",
        "consequence": "这笔钱不显眼，却让她晚上合上琴盒时安心了一点。",
        "tags": ["instrument", "maintenance", "rain"],
        "participants": [],
    },
    {
        "id": "performance_makeup_missing",
        "kind": "expense",
        "weight": 0.018,
        "amount": -210,
        "description": "演出前发现常用的发夹和淡妆用品不见了，只好在商场临时补一套。",
        "consequence": "她讨厌这种被小东西逼着消费的感觉。",
        "tags": ["work", "performance", "mall", "expense"],
        "participants": [],
    },
    {
        "id": "score_copy_shop_delay",
        "kind": "expense",
        "weight": 0.024,
        "amount": -58,
        "description": "复印店把谱子装订慢了，她多等了二十分钟，又买了一杯热饮。",
        "consequence": "热饮的甜味压住了一点烦躁，但没有压住时间被浪费的感觉。",
        "tags": ["score", "city", "daily"],
        "participants": [],
    },
    {
        "id": "short_rehearsal_cash_paid",
        "kind": "income",
        "weight": 0.026,
        "amount": 1200,
        "description": "城东小音乐厅一场短排练临时结了现金，说下次还想请她来。",
        "consequence": "她把钱放进钱包，却没有答应下次一定来。",
        "tags": ["work", "concert", "income", "boundary"],
        "participants": [],
    },
    {
        "id": "school_parent_thank_you",
        "kind": "ambient",
        "weight": 0.025,
        "description": "巷口小学有家长在路上认出她，认真说孩子回家后一直在哼那段旋律。",
        "consequence": "这类感谢没有钱，却会让她短暂地不那么想逃开人群。",
        "tags": ["school", "children", "village", "teaching"],
        "participants": [],
    },
    {
        "id": "late_bar_noise_sleep_loss",
        "kind": "ambient",
        "weight": 0.024,
        "description": "楼下酒吧散场太晚，二十三楼窗户关紧了还是能听见笑声和鼓点。",
        "consequence": "第二天醒来时她会更想把安排排得松一点。",
        "tags": ["city", "night", "studio", "fatigue"],
        "participants": [],
    },
    {
        "id": "patron_invites_open_rehearsal",
        "kind": "network",
        "weight": 0.014,
        "description": "孟岚发来一张公开排练邀请，说只是去听，不谈资助也不谈条件。",
        "consequence": "这次邀请比名片轻一点，但仍然带着剧院圈的气味。",
        "tags": ["patron", "network", "concert", "city"],
        "participants": [],
    },
    {
        "id": "manager_contract_pressure",
        "kind": "network",
        "weight": 0.012,
        "description": "有人拿来一份长期合作协议，时间排得太满，语气却像这是一种优待。",
        "consequence": "她看完第一页就知道，自己不该把自由签出去。",
        "tags": ["work", "boundary", "contract"],
        "participants": [],
    },
    # ── 贫穷兜底：NPC接济事件 ──
    {
        "id": "bailout_aunt_lin_vegetables",
        "kind": "income",
        "weight": 0.045,
        "amount": 350,
        "description": "林姨送了一袋自家种的菜和一盒鸡蛋，说'最近菜多，吃不完'。",
        "consequence": "袋子很重，她提着爬楼的时候才想起林姨家的菜地其实没多大。",
        "tags": ["village", "neighbor", "gift", "bailout"],
        "metadata": {"gift_source": "npc_aunt_lin", "bailout": True},
        "participants": ["npc_aunt_lin"],
    },
    {
        "id": "bailout_quan_transfer",
        "kind": "income",
        "weight": 0.04,
        "amount": 600,
        "description": "泉转了一笔钱过来，备注写'上次说好的演出分成'，其实没有分成这回事。",
        "consequence": "她想退回去，但手指停在屏幕上很久，最后按了收款。",
        "tags": ["friend", "money", "gift", "bailout"],
        "metadata": {"gift_source": "npc_quan", "bailout": True},
        "participants": ["npc_quan"],
    },
    {
        "id": "bailout_ma_red_envelope",
        "kind": "income",
        "weight": 0.035,
        "amount": 400,
        "description": "马叔说'你上次帮我整理的那批谱子，我再补你点'，硬塞了一个红包。",
        "consequence": "红包的厚度不算大，但马叔塞的时候用了两只手。",
        "tags": ["village", "neighbor", "gift", "bailout"],
        "metadata": {"gift_source": "npc_uncle_ma", "bailout": True},
        "participants": ["npc_uncle_ma"],
    },
    {
        "id": "bailout_zhao_fish",
        "kind": "income",
        "weight": 0.03,
        "amount": 250,
        "description": "谢老头说'我家那鱼塘今年还行，你拿点去'，给了几条鱼和一小袋米。",
        "consequence": "鱼还活着，在塑料袋里偶尔摆一下尾巴。她觉得自己和这条鱼有点像。",
        "tags": ["village", "neighbor", "gift", "bailout"],
        "metadata": {"gift_source": "npc_grandpa_zhao", "bailout": True},
        "participants": ["npc_grandpa_zhao"],
    },
    {
        "id": "bailout_teacher_card",
        "kind": "income",
        "weight": 0.03,
        "amount": 300,
        "description": "何老师放了一张购物卡在你桌上，背面写着'教研组多的'。",
        "consequence": "教研组有没有多的卡她不关心，但何老师的字还是一如既往的横不平竖不直。",
        "tags": ["school", "teaching", "gift", "bailout"],
        "metadata": {"gift_source": "npc_teacher_he", "bailout": True},
        "participants": ["npc_teacher_he"],
    },
    {
        "id": "bailout_shen_violin",
        "kind": "ambient",
        "weight": 0.025,
        "amount": 0,
        "description": "段宏说'这把琴你先用着，不收钱'——你知道他其实可以收。他说这话的时候在擦桌角一块已经擦得很干净的桌面。",
        "consequence": "她没有说谢谢。她知道这两个字说出来，他就真的不会收钱了。",
        "tags": ["instrument", "craft", "gift", "bailout"],
        "metadata": {"gift_source": "npc_luthier_shen", "bailout": True},
        "participants": ["npc_luthier_shen"],
    },
]


_MOJIBAKE_MARKERS = ("寮楁礇", "鍩庡", "涓€", "濂规", "鐞", "鏃х", "杩戞", "璺")


def _looks_corrupt(row: dict) -> bool:
    text = " ".join(
        str(row.get(key, "")) for key in ("description", "consequence", "id")
    )
    return sum(1 for marker in _MOJIBAKE_MARKERS if marker in text) >= 2


class EventEngine:
    def __init__(
        self,
        store: JsonStore,
        economy: EconomyManager,
        assets: AssetManager,
        opportunities: OpportunityManager,
        consequences: ConsequenceManager,
        work: WorkManager,
        rng: random.Random | None = None,
    ):
        self.store = store
        self.economy = economy
        self.assets = assets
        self.opportunities = opportunities
        self.consequences = consequences
        self.work = work
        self.rng = rng or random.Random()
        self.store.ensure_dir("events")

    def ensure_defaults(self) -> None:
        defaults = self.default_templates()
        existing = self.store.ensure_json("events", "templates.json", default=defaults)
        if not isinstance(existing, list):
            existing = []

        defaults_by_id = {item["id"]: item for item in defaults}
        normalized: list[dict] = []
        seen: set[str] = set()
        for row in existing:
            if not isinstance(row, dict):
                continue
            item = self._normalize_template(row)
            item_id = item.get("id", "")
            if item_id in defaults_by_id:
                normalized.append(dict(defaults_by_id[item_id]))
                seen.add(item_id)
            elif item_id and not _looks_corrupt(item):
                normalized.append(item)
                seen.add(item_id)
        for item in defaults:
            if item["id"] not in seen:
                normalized.append(dict(item))

        if normalized != existing:
            self.store.write_json("events", "templates.json", data=normalized)
        self.store.ensure_json("events", "history.json", default=[])
        self.store.ensure_json("events", "pending_choices.json", default=[])

    def default_templates(self) -> list[dict[str, Any]]:
        return [self._normalize_template(item) for item in DEFAULT_EVENT_TEMPLATES]

    def roll_daily_events(
        self, date: str, state: WorldState, limit: int = 2
    ) -> list[dict[str, Any]]:
        self.ensure_defaults()
        events = []

        if self.rng.random() < self.work.work_probability(state):
            work_opp = self.work.generate_work_opportunity(date, state)
            if self.opportunities.add(work_opp):
                events.append(
                    {
                        "id": work_opp.id,
                        "kind": "work_opportunity",
                        "title": work_opp.title,
                        "description": work_opp.description,
                    }
                )

        templates = [
            self._normalize_template(row)
            for row in self.store.read_json("events", "templates.json", default=[])
            if isinstance(row, dict) and not _looks_corrupt(row)
        ]
        self.rng.shuffle(templates)
        weights = self._adjusted_weights(templates, state)
        for template in templates:
            if len(events) >= limit:
                break
            chance = weights.get(template["id"], template.get("weight", 0.01))
            if self.rng.random() > chance:
                continue
            event_id = stable_id(date, template["id"])
            if self.store.id_exists("events", "history.json", item_id=event_id):
                continue
            event = self._apply_template(date, template, event_id)
            events.append(event)
        return events

    def pending_choices(self) -> list[dict[str, Any]]:
        self.ensure_defaults()
        return [
            item
            for item in self.store.read_json(
                "events", "pending_choices.json", default=[]
            )
            if item.get("status", "pending") == "pending"
        ]

    def resolve_pending_choice(
        self, date: str, choice_id: str, option_id: str
    ) -> dict[str, Any]:
        self.ensure_defaults()
        rows = self.store.read_json("events", "pending_choices.json", default=[])
        target = None
        for row in rows:
            if row.get("status", "pending") == "pending" and str(
                row.get("id", "")
            ).startswith(choice_id):
                if target is not None:
                    return {"ok": False, "reason": "ambiguous"}
                target = row
        if not target:
            return {"ok": False, "reason": "not_found"}

        option = None
        for item in target.get("options", []):
            if item.get("id") == option_id:
                option = item
                break
        if not option:
            return {"ok": False, "reason": "option_not_found", "choice": target}

        effects = option.get("effects", {})
        ledger_entries = []
        if effects.get("income"):
            entry, created = self.economy.add_ledger_entry(
                date=date,
                entry_type="income",
                category=effects.get("category", "choice"),
                amount=float(effects["income"]),
                source="event_choice",
                description=option.get("result", option.get("label", "")),
                entry_id=stable_id(date, target["id"], option_id, "income"),
            )
            if created:
                ledger_entries.append(entry.to_dict())
        if effects.get("cost"):
            entry, created = self.economy.add_ledger_entry(
                date=date,
                entry_type="expense",
                category=effects.get("category", "choice"),
                amount=-abs(float(effects["cost"])),
                source="event_choice",
                description=option.get("result", option.get("label", "")),
                entry_id=stable_id(date, target["id"], option_id, "cost"),
            )
            if created:
                ledger_entries.append(entry.to_dict())
        if effects.get("opportunity"):
            data = effects["opportunity"]
            opp = self.opportunities.create(
                date=date,
                title=data.get("title", option.get("label", "")),
                kind=data.get("kind", "misc"),
                days_valid=int(data.get("days_valid", 3)),
                cost=float(data.get("cost", 0)),
                income=float(data.get("income", 0)),
                fatigue=float(data.get("fatigue", 0)),
                desire=float(data.get("desire", 0.5)),
                pressure=float(data.get("pressure", 0.2)),
                source="event_choice",
                description=data.get("description", option.get("result", "")),
                metadata=data.get("metadata", {}),
            )
            effects["created_opportunity_id"] = opp.id
        if effects.get("consequence") or option.get("result"):
            self.consequences.add(
                date=date,
                kind=target.get("kind", "choice"),
                intensity=float(effects.get("intensity", 0.45)),
                text=effects.get("consequence") or option.get("result", ""),
                days=int(effects.get("days", 2)),
                tags=["choice", target.get("kind", "")],
            )

        target["status"] = "resolved"
        target["resolved_at"] = date
        target["selected_option"] = option_id
        target["result"] = option.get("result", "")
        self.store.write_json("events", "pending_choices.json", data=rows)
        record = {
            "id": stable_id(date, "choice", target["id"], option_id),
            "date": date,
            "kind": "choice_resolved",
            "choice_id": target["id"],
            "option_id": option_id,
            "description": option.get("result", option.get("label", "")),
            "ledger_entries": ledger_entries,
            "effects": effects,
        }
        self.store.append_unique_list_item("events", "history.json", item=record)
        return {"ok": True, "choice": target, "option": option, "record": record}

    def _adjusted_weights(
        self, templates: list[dict], state: WorldState
    ) -> dict[str, float]:
        out = {}
        for template in templates:
            weight = float(template.get("weight", 0.01))
            tags = set(template.get("tags", []))
            kind = template.get("kind")
            if kind == "income" and state.financial_security < 0.35:
                weight *= 1.4
            if kind == "expense" and state.spending_temperature > 0.65:
                weight *= 1.25
            if kind == "asset_damage" and state.work_fatigue > 0.6:
                weight *= 1.35
            if "wealthy" in tags and state.spending_temperature < 0.6:
                weight *= 0.45
            if "village" in tags and state.work_fatigue > 0.62:
                weight *= 1.15
            if (
                "bailout" in tags
                and state.balance < state.budgets.get("safety_reserve", 60000) * 0.3
            ):
                weight *= 6.0  # Poverty bailout: strongly boost NPC help
            out[template["id"]] = max(0.0, min(0.5, weight))
        return out

    def _apply_template(
        self, date: str, template: dict, event_id: str
    ) -> dict[str, Any]:
        kind = template.get("kind", "")
        amount = float(template.get("amount", 0))
        description = template.get("description", "")
        event = {
            "id": event_id,
            "date": date,
            "kind": kind,
            "template_id": template.get("id"),
            "description": description,
            "tags": template.get("tags", []),
            "participants": template.get("participants", []),
        }
        if kind in ("income", "expense"):
            self.economy.add_ledger_entry(
                date=date,
                entry_type="income" if amount >= 0 else "expense",
                category=template.get("category", kind),
                amount=amount,
                source="event",
                description=description,
                entry_id=f"{date}_{template.get('id')}",
            )
        elif kind == "asset_damage":
            asset_id = template.get("asset_id", "asset_main_violin")
            self.assets.damage(date, asset_id, 0.12, description)
            self.economy.add_ledger_entry(
                date=date,
                entry_type="expense",
                category="instrument_repair",
                amount=amount,
                source="event",
                description=description,
                entry_id=f"{date}_{template.get('id')}_repair_estimate",
            )
        elif kind == "goal_seed":
            self.economy.add_ledger_entry(
                date=date,
                entry_type="expense",
                category="art_material",
                amount=amount,
                source="event",
                description=description,
                entry_id=f"{date}_{template.get('id')}",
            )
        elif kind == "network":
            pending = self._pending_choice_from_template(date, template, event_id)
            if pending:
                event["pending_choice_id"] = pending["id"]
        if template.get("consequence"):
            self.consequences.add(
                date,
                kind,
                float(template.get("consequence_intensity", 0.45) or 0.45),
                template["consequence"],
                days=int(template.get("consequence_days", 2) or 2),
                tags=template.get("tags", []),
            )
        self.store.append_unique_list_item("events", "history.json", item=event)
        return event

    def _pending_choice_from_template(
        self, date: str, template: dict, event_id: str
    ) -> dict[str, Any] | None:
        template_id = template.get("id", "")
        if template_id == "patron_card":
            choice = {
                "id": stable_id(date, event_id, "choice"),
                "date": date,
                "kind": "network",
                "source_event_id": event_id,
                "title": "要不要回应那张赞助人的名片？",
                "description": "对方说可以聊聊出国听大师课的资助。弗洛洛没有立刻答应，也没有把名片扔掉。",
                "status": "pending",
                "options": [
                    {
                        "id": "reply",
                        "label": "回一封很短的消息",
                        "result": "她回了一封很短的消息，只确认可以见面谈一次，不承诺更多。",
                        "effects": {
                            "consequence": "这件事像一张夹在谱子里的纸，很薄，但一直在。",
                            "opportunity": {
                                "title": "和赞助人见面谈一次",
                                "kind": "study",
                                "days_valid": 7,
                                "fatigue": 0.18,
                                "desire": 0.52,
                                "pressure": 0.42,
                                "description": "只谈一次，不接受绑定条件。她可以随时结束。",
                            },
                        },
                    },
                    {
                        "id": "wait",
                        "label": "先不回复",
                        "result": "她把名片夹进谱子里，决定等自己真的想清楚再说。",
                        "effects": {
                            "consequence": "不是拒绝，也不是答应。只是暂时不让它占据今天。"
                        },
                    },
                ],
            }
        elif template_id == "annoying_manager":
            choice = {
                "id": stable_id(date, event_id, "choice"),
                "date": date,
                "kind": "work_boundary",
                "source_event_id": event_id,
                "title": "是否继续和那个新负责人合作？",
                "description": "新的负责人开始用很烦的语气安排排练时间。弗洛洛很清楚自己可以走。",
                "status": "pending",
                "options": [
                    {
                        "id": "walk_away",
                        "label": "直接结束合作",
                        "result": "她把这份合作从日程里划掉了。少一笔钱，但空气安静了很多。",
                        "effects": {
                            "consequence": "她有点烦，但更多是松了一口气。",
                            "intensity": 0.5,
                        },
                    },
                    {
                        "id": "one_more_time",
                        "label": "只再接一次",
                        "result": "她只答应最后一次替班，并把边界说得很清楚。",
                        "effects": {
                            "opportunity": {
                                "title": "最后一次替班指挥",
                                "kind": "conducting",
                                "days_valid": 2,
                                "income": 3600,
                                "fatigue": 0.34,
                                "desire": 0.18,
                                "pressure": 0.66,
                                "description": "只此一次。结束后不再接受这个负责人的临时安排。",
                            },
                            "consequence": "钱值得考虑，但那种被安排成机器的感觉让她不舒服。",
                            "intensity": 0.58,
                        },
                    },
                ],
            }
        elif template_id == "patron_invites_open_rehearsal":
            choice = {
                "id": stable_id(date, event_id, "choice"),
                "date": date,
                "kind": "patron_boundary",
                "source_event_id": event_id,
                "title": "要不要去听孟岚给的公开排练？",
                "description": "孟岚说只是去听，不谈资助也不谈条件。弗洛洛仍然会判断这是不是新的绑定入口。",
                "status": "pending",
                "options": [
                    {
                        "id": "go_listen",
                        "label": "只去听，不承诺",
                        "result": "她去听了公开排练，结束后只说了几句专业意见，没有接任何长期话题。",
                        "effects": {
                            "consequence": "她确认自己仍然有离开的自由，这让剧院圈的邀请没有那么沉。",
                            "intensity": 0.42,
                            "opportunity": {
                                "title": "公开排练后短评顾问",
                                "kind": "consulting",
                                "days_valid": 5,
                                "income": 1600,
                                "fatigue": 0.16,
                                "desire": 0.34,
                                "pressure": 0.32,
                                "description": "只写一页短评，不参加长期项目。她可以接，也可以不接。",
                            },
                        },
                    },
                    {
                        "id": "skip",
                        "label": "不去",
                        "result": "她回了一个很短的拒绝。那天晚上她把时间留给了自己。",
                        "effects": {
                            "consequence": "少一个可能的机会，但她没有被剧院圈牵走。",
                            "intensity": 0.34,
                        },
                    },
                ],
            }
        elif template_id == "manager_contract_pressure":
            choice = {
                "id": stable_id(date, event_id, "choice"),
                "date": date,
                "kind": "contract_boundary",
                "source_event_id": event_id,
                "title": "是否拒绝那份长期合作协议？",
                "description": "协议时间太满，语气却像优待。它明显不适合弗洛洛的自由需求。",
                "status": "pending",
                "options": [
                    {
                        "id": "refuse",
                        "label": "直接拒绝",
                        "result": "她把协议退了回去，只说自己不接长期绑定的工作。",
                        "effects": {
                            "consequence": "拒绝后少了一条收入线，但呼吸变轻了。",
                            "intensity": 0.5,
                        },
                    },
                    {
                        "id": "convert_short",
                        "label": "改成一次短合作",
                        "result": "她只接受一次短合作，把日期和结束边界写得很清楚。",
                        "effects": {
                            "opportunity": {
                                "title": "一次性排练总谱校对",
                                "kind": "score",
                                "days_valid": 3,
                                "income": 2200,
                                "fatigue": 0.2,
                                "desire": 0.22,
                                "pressure": 0.5,
                                "description": "只做一次，不进入长期协议。",
                            },
                            "consequence": "她没有把自由签出去，但仍然把能赚的钱捡了一点回来。",
                            "intensity": 0.48,
                        },
                    },
                ],
            }
        else:
            return None
        self.store.append_unique_list_item(
            "events", "pending_choices.json", item=choice
        )
        return choice

    def _normalize_template(self, row: dict) -> dict:
        item = dict(row)
        item["id"] = str(
            item.get("id")
            or stable_id("event_template", item.get("description", ""), length=12)
        ).strip()
        item["kind"] = str(item.get("kind") or "ambient").strip()
        try:
            item["weight"] = max(0.0, min(0.5, float(item.get("weight", 0.01) or 0.01)))
        except (TypeError, ValueError):
            item["weight"] = 0.01
        try:
            item["amount"] = float(item.get("amount", 0) or 0)
        except (TypeError, ValueError):
            item["amount"] = 0.0
        item["description"] = str(item.get("description") or "")
        if "consequence" in item:
            item["consequence"] = str(item.get("consequence") or "")
        tags = item.get("tags", [])
        item["tags"] = tags if isinstance(tags, list) else []
        participants = item.get("participants", [])
        item["participants"] = participants if isinstance(participants, list) else []
        return item
