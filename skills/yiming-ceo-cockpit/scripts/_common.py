#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
_common.py — yiming-ceo-cockpit 脚本共用工具（纯标准库）。

被 compute_metrics.py / ingest_text.py / import_table.py / check_workspace.py 引用。
数据层与六个看板的对应关系见 references/03_驾驶舱看板规范.md（经营总览 / 商品经营 / 内容渠道 /
外部机会 / 组织执行 / CEO 决策）。
统一三件事，避免各脚本口径不一致：
  1. 渠道名归一（天猫旗舰店→天猫、线下门店→线下、私域小程序→私域 ……）
  2. 中文金额/数字解析（12万3千=123000、1万1=11000、五万六千=56000、8.6万=86000）
  3. 日期解析、CSV 读取、企业档案取值、xlsx 读取（有 openpyxl 用 openpyxl，没有用内置解析）
"""
import csv
import io
import os
import re
import sys
import zipfile
from datetime import date, datetime, timedelta


def force_utf8_stdout():
    """Windows 控制台默认 GBK，打印中文/符号会报错；统一切到 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# ============================== 渠道归一 ==============================

CHANNELS = ["天猫", "抖音", "小红书", "线下", "私域", "京东", "拼多多", "视频号"]

# 越具体的别名越靠前（匹配时按长度降序）
CHANNEL_ALIAS = {
    "天猫旗舰店": "天猫", "天猫店": "天猫", "天猫": "天猫", "淘宝": "天猫", "tmall": "天猫", "猫": "天猫",
    "抖音小店": "抖音", "抖音电商": "抖音", "抖店": "抖音", "抖音": "抖音", "douyin": "抖音", "dy": "抖音",
    "小红书店铺": "小红书", "小红书": "小红书", "红书": "小红书", "薯店": "小红书", "xhs": "小红书",
    "线下门店": "线下", "线下直营": "线下", "线下店": "线下", "线下": "线下",
    "门店": "线下", "直营店": "线下", "直营": "线下", "实体店": "线下", "实体": "线下",
    "私域小程序": "私域", "企微小程序": "私域", "小程序": "私域", "企业微信": "私域", "企微": "私域",
    "微信": "私域", "社群": "私域", "会员": "私域", "私域": "私域",
    "京东": "京东", "jd": "京东", "拼多多": "拼多多", "pdd": "拼多多", "视频号": "视频号",
}
_ALIAS_SORTED = sorted(CHANNEL_ALIAS.items(), key=lambda kv: -len(kv[0]))


def norm_channel(v):
    """整格渠道名 → 标准渠道名；认不出的原样返回（不乱改）。"""
    v = (v or "").strip()
    if not v:
        return "未标注"
    low = v.lower()
    if low in CHANNEL_ALIAS:
        return CHANNEL_ALIAS[low]
    # 包含式匹配：「天猫旗舰店(官方)」「抖音-自营」
    for alias, std in _ALIAS_SORTED:
        if len(alias) >= 2 and alias.lower() in low:
            return std
    return v


def channel_style(existing_names):
    """已有表里怎么叫，新写入的就怎么叫：{标准名: 表里已在用的名字}。
    例：表里已有「线下门店」，新来的「线下直营」归一后仍写成「线下门店」，避免同一渠道被拆成两行。"""
    from collections import Counter
    cnt = Counter(str(x).strip() for x in existing_names if str(x).strip())
    style = {}
    for name, _ in cnt.most_common():
        style.setdefault(norm_channel(name), name)
    return style


def find_channel_in_text(text):
    """从一句话里找渠道，返回 (标准渠道, 命中的原文片段) 或 (None, None)。"""
    low = text.lower()
    best = None
    for alias, std in _ALIAS_SORTED:
        if alias == "猫":
            continue
        if alias.isascii():          # 英文别名要整词匹配，避免 today 里的 dy
            m = re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(alias.lower()), low)
            i = m.start() if m else -1
        else:
            i = low.find(alias)
        if i >= 0 and (best is None or i < best[0] or (i == best[0] and len(alias) > len(best[2]))):
            best = (i, std, alias)
    if best:
        return best[1], text[best[0]:best[0] + len(best[2])]
    return None, None


# ============================== 数字解析 ==============================

_CN_DIGIT = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
             "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_UNIT = {"千": 1000, "百": 100, "十": 10}
_LOWER_UNIT = {"千": 100, "百": 10, "十": 1}
_NUM_ATOM = r"(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九])"

# 文本里一串"像数字"的字符（用于从口语里切数字）
NUM_RUN = r"[0-9.零〇一二两三四五六七八九十百千万亿kKwW]+"


def _atom(s):
    if s in _CN_DIGIT:
        return float(_CN_DIGIT[s])
    return float(s)


def _section(s):
    """万以内的数：'3千5' '八十' '一百二' '8.6' '350' ''  → float；非法返回 None"""
    s = s.strip()
    if not s:
        return 0.0
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return float(s)
    if s in _CN_DIGIT:
        return float(_CN_DIGIT[s])
    pat = re.compile(r"(%s)?([千百十])|(%s)" % (_NUM_ATOM, _NUM_ATOM))
    tokens = list(pat.finditer(s))
    if not tokens or "".join(m.group(0) for m in tokens) != s:
        return None
    total, last_unit, zero_seen = 0.0, None, False
    for i, m in enumerate(tokens):
        num_s, unit, bare = m.group(1), m.group(2), m.group(3)
        if unit:
            n = _atom(num_s) if num_s else 1.0
            total += n * _UNIT[unit]
            last_unit = unit
        else:
            if bare in ("零", "〇"):
                zero_seen = True
                continue
            n = _atom(bare)
            if last_unit and i == len(tokens) - 1 and not zero_seen:
                total += n * _LOWER_UNIT[last_unit]      # 三千五 → 3500
            else:
                total += n
    return total


def _tail_after_wan(b):
    """'万'后面的尾巴：'3千'→3000；'1'→1000；'15'→1500；'3500'→3500；''→0"""
    b = b.strip()
    if not b:
        return 0.0
    if re.search(r"[千百十]", b):
        return _section(b)
    if re.fullmatch(r"\d+", b):
        L = len(b)
        return float(b) * (10 ** (4 - L)) if 1 <= L <= 3 else float(b)
    if b in _CN_DIGIT:
        return _CN_DIGIT[b] * 1000.0
    return None


def parse_cn_number(s):
    """口语金额/数量 → float。认不出返回 None。
    12万3千→123000  1万1→11000  3万5→35000  五万六千→56000  8.6万→86000
    4千→4000  八十→80  1.2w→12000  3k→3000  2亿→2e8  35%→0.35（带 % 时返回小数）
    """
    if s is None:
        return None
    t = str(s).strip().replace(",", "").replace("，", "").replace(" ", "").replace("\u3000", "")
    t = re.sub(r"[元块圆¥￥]", "", t)
    if not t:
        return None
    pct = t.endswith(("%", "％"))
    if pct:
        t = t[:-1]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kKwW])", t)
    if m:
        val = float(m.group(1)) * (1000 if m.group(2) in "kK" else 10000)
    elif "亿" in t:
        a, b = t.split("亿", 1)
        head = _section(a)
        rest = parse_cn_number(b) if b else 0.0
        val = None if head is None or rest is None else head * 1e8 + rest
    elif "万" in t:
        a, b = t.split("万", 1)
        head = _section(a)
        tail = _tail_after_wan(b)
        val = None if head is None or tail is None else head * 1e4 + tail
    else:
        val = _section(t)
    if val is None:
        return None
    val = round(val, 2)
    return val / 100.0 if pct else val


def to_num(v):
    """表格单元格 → float 或 None。数字/带逗号/带元/带万 都认。"""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return parse_cn_number(v)


# ============================== 日期 ==============================

def excel_serial_to_date(n):
    try:
        return (datetime(1899, 12, 30) + timedelta(days=float(n))).date()
    except (ValueError, OverflowError):
        return None


def to_date(v, today=None):
    """单元格/文本 → date。认 2026-10-07 / 2026/10/7 / 2026.10.07 / 2026年10月7日 / datetime / Excel 序列号 / 10-07"""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)):
        if 30000 < float(v) < 80000:
            return excel_serial_to_date(v)
        return None
    s = str(v).strip()
    if not s:
        return None
    m = re.match(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*[日号]?", s)
    if m:
        try:
            return date((today or date.today()).year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        return excel_serial_to_date(s)
    return None


# ============================== 表格读取 ==============================

def read_csv(path):
    """读 CSV（自动兼容 UTF-8 / UTF-8-BOM / GBK）→ (headers, rows)"""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="ignore")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows:
        return [], []
    return rows[0], [r for r in rows[1:] if any(str(c).strip() for c in r)]


def write_csv(path, header, rows):
    """统一写成 UTF-8 带 BOM（Excel 双击不乱码）。"""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def _col_letters_to_idx(ref):
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _read_xlsx_stdlib(path, sheet=None):
    """没有 openpyxl 时的兜底 xlsx 读取。返回 (sheet_name, rows[list[list]])。日期列是 Excel 序列号（float）。"""
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rid2target = {r.get("Id"): r.get("Target") for r in rels}
    sheets = [(s.get("name"), rid2target.get("{%s}id" % ns["r"])) for s in wb.find("m:sheets", ns)]
    name, target = sheets[0]
    if sheet:
        for n, t in sheets:
            if n == sheet:
                name, target = n, t
                break
    target = target.lstrip("/")
    if not target.startswith("xl/"):
        target = "xl/" + target
    root = ET.fromstring(z.read(target))
    out = []
    for row in root.iter("{%s}row" % ns["m"]):
        cells = {}
        for c in row.findall("m:c", ns):
            idx = _col_letters_to_idx(c.get("r"))
            t = c.get("t")
            v = c.find("m:v", ns)
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
            elif v is not None and v.text is not None:
                try:
                    val = float(v.text)
                    if val.is_integer():
                        val = int(val)
                except ValueError:
                    val = v.text
            else:
                val = None
            cells[idx] = val
        if cells:
            width = max(cells) + 1
            out.append([cells.get(i) for i in range(width)])
    return name, out


def read_xlsx(path, sheet=None):
    """读 xlsx → (sheet_name, rows)。优先 openpyxl（日期自动是 datetime）。"""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.worksheets[0]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        return ws.title, rows
    except ImportError:
        return _read_xlsx_stdlib(path, sheet)


def read_table_any(path, sheet=None):
    """csv / xlsx 通吃 → (headers, rows)，行内元素保持原始类型（xlsx 可能是 datetime/数字）"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv" or ext == ".txt":
        return read_csv(path)
    if ext in (".xlsx", ".xlsm"):
        _, rows = read_xlsx(path, sheet)
        rows = [r for r in rows if any(c not in (None, "") for c in r)]
        if not rows:
            return [], []
        header = [("" if h is None else str(h).strip()) for h in rows[0]]
        return header, rows[1:]
    raise ValueError("不支持的文件类型：%s（支持 csv / xlsx；老的 xls 请先另存为 xlsx）" % ext)


# ============================== 企业档案取值 ==============================

def read_profile_value(profile_path, label):
    """从 _企业档案.md 的表格里取某一行的值：| 日销售目标 | 43万元 | → '43万元'。
    取不到或是「待补」→ None。"""
    if not profile_path or not os.path.isfile(profile_path):
        return None
    with open(profile_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line.lstrip().startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and label in cells[0]:
                val = cells[1].replace("**", "").strip()
                if val and val not in ("待补", "—", "-", "无") and not val.startswith("（"):
                    return val
    return None


def find_profile(start_dir):
    """从 start_dir 往上找最多 3 层，找 _企业档案.md"""
    d = os.path.abspath(start_dir)
    for _ in range(4):
        p = os.path.join(d, "_企业档案.md")
        if os.path.isfile(p):
            return p
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    return None


# ============================== 表类型 ==============================

# 判断一个文件是哪张表（按文件名关键词；顺序有意义：先具体后宽泛）
TABLE_PATTERNS = [
    ("goal", ["经营目标", "目标台账", "表0"]),               # 表0：目标台账（AI 读目标的入口）
    ("meeting", ["周会结论", "周会纪要", "表7"]),            # 表7：周会结论台账
    ("decision", ["经营决策卡", "决策卡", "表6"]),          # 必须排在 log 前面：文件名里也带“决策”
    ("opp", ["外部机会", "机会验证", "表5"]),
    ("log", ["决策", "行动日志"]),
    ("sales", ["每日销售", "销售明细", "日销售", "日经营明细", "表1"]),
    ("sku", ["商品动销", "动销", "sku", "表2"]),
    ("member", ["会员", "表3"]),
    ("content", ["内容投放", "笔记", "内容", "表4"]),
]


def detect_table(fname):
    low = os.path.basename(fname).lower()
    for kind, pats in TABLE_PATTERNS:
        for p in pats:
            if p.lower() in low:
                return kind
    return None


# 目标表的标准列 → 源文件里可能叫什么（import_table 用）
FIELD_ALIASES = {
    "日期": ["日期", "统计日期", "交易日期", "业务日期", "订单日期", "日", "date", "biz_date", "stat_date"],
    "渠道": ["渠道", "平台", "店铺", "店铺名称", "销售渠道", "门店", "channel", "shop"],
    "访客数": ["访客数", "访客", "uv", "流量", "visitors"],
    "订单数": ["订单数", "成交订单", "成交订单数", "订单量", "单量", "订单", "orders"],
    "销售额": ["销售额", "成交金额", "成交额", "支付金额", "销售金额", "gmv", "营业额", "金额", "amount"],
    "退款额": ["退款额", "退款金额", "退货金额", "退货额", "退款", "refund"],
    "新客数": ["新客数", "新增客户", "新客", "新客人数", "新增客户数"],
    "投放花费": ["投放花费", "推广消费", "广告消耗", "广告费", "花费", "消耗", "推广费", "spend"],
    "周起始日": ["周起始日", "周开始日", "周起始", "起始日", "日期", "统计日期", "date"],
    "SKU": ["sku", "商品", "商品名称", "品名", "款式", "货品"],
    "吊牌价": ["吊牌价", "零售价", "标价", "单价", "price"],
    "周销量": ["周销量", "销量", "销售数量", "件数", "qty"],
    "周销售额": ["周销售额", "销售额", "销售金额", "成交金额", "gmv"],
    "期末库存": ["期末库存", "库存", "可用库存", "现有库存", "stock"],
    "本周到货": ["本周到货", "到货", "入库", "到货数量"],
    "新增会员": ["新增会员", "新增", "新会员", "new_member"],
    "活跃会员": ["活跃会员", "活跃"],
    "复购人数": ["复购人数", "复购"],
    "私域净增": ["私域净增", "私域增量", "私域"],
    "发布日期": ["发布日期", "发布时间", "日期"],
    "笔记标题": ["笔记标题", "标题", "内容名称", "名称"],
    "账号类型": ["账号类型", "账号"],
    "形式": ["形式", "类型", "笔记类型"],
    "主推SKU": ["主推sku", "主推", "关联商品", "商品"],
    "人群切片": ["人群切片", "目标人群", "人群标签", "人群"],
    "场景词": ["场景词", "关键词", "话题"],
    "曝光量": ["曝光量", "曝光", "展现", "阅读量", "impression"],
    "点赞": ["点赞", "赞", "点赞数"],
    "收藏": ["收藏", "收藏数"],
    "评论": ["评论", "评论数"],
    "商访": ["商访", "商品访客", "商品访客数", "商品页访客", "进店访客", "商详访客"],
    "加购": ["加购", "加购数", "加购人数", "购物车"],
    "成交订单数": ["成交订单数", "引导成交订单", "成交订单", "成交笔数"],
    "引导成交额": ["引导成交额", "引导成交", "成交额", "成交金额"],
    # 表2 新增的可选列（商品经营看板用）
    "加购数": ["加购数", "加购", "加购人数", "购物车"],
}

# 各表的"唯一键"和"必填列"
TABLE_SPECS = {
    "sales": {"key": ["日期", "渠道"], "required": ["日期", "渠道", "销售额"], "date_cols": ["日期"],
              "channel_cols": ["渠道"], "num_cols": ["访客数", "订单数", "销售额", "退款额", "新客数", "投放花费"]},
    "sku": {"key": ["周起始日", "SKU"], "required": ["周起始日", "SKU", "周销量"], "date_cols": ["周起始日"],
            "channel_cols": [], "num_cols": ["吊牌价", "周销量", "周销售额", "期末库存", "本周到货",
                                             "访客数", "订单数", "加购数", "退款额"]},
    "member": {"key": ["日期"], "required": ["日期", "活跃会员"], "date_cols": ["日期"],
               "channel_cols": [], "num_cols": ["新增会员", "活跃会员", "复购人数", "私域净增"]},
    "content": {"key": ["发布日期", "笔记标题"], "required": ["发布日期", "笔记标题", "曝光量"],
                "date_cols": ["发布日期"], "channel_cols": [],
                "num_cols": ["曝光量", "点赞", "收藏", "评论", "商访", "加购", "成交订单数",
                             "引导成交额", "投放花费"]},
}


def norm_key(v):
    return re.sub(r"[\s\-_（）()]", "", str(v or "").strip().lower())


def week_label(d, first_monday):
    """date → 'W01' 风格周次（以表内最早日期所在周的周一为 W01）"""
    return "W%02d" % ((d - first_monday).days // 7 + 1)


def monday_of(d):
    return d - timedelta(days=d.weekday())
