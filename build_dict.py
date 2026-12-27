import os
import re
import json
import glob
import time
import requests
from collections import Counter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
OUT_PATH = os.path.join(BASE_DIR, "dict.json")

MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]

# Core beginner HSK 1-3 words & common single characters to guarantee coverage
CORE_EASY_WORDS = [
    # Pronouns & people
    "我","你","您","他","她","它","我们","你们","他们","她们","它们","咱们","自己","大家","别人","谁",
    "这","那","哪","这里","这儿","那里","那儿","哪里","哪儿","这个","那个","哪个","这些","那些","这么","那么","怎么","怎么样","为什么","什么","多少","几",
    "人","男人","女人","孩子","儿子","女儿","爸爸","妈妈","父亲","母亲","哥哥","姐姐","弟弟","妹妹","朋友","同学","老师","学生","医生","警察","教授","先生","小姐","姑娘","夫人","老板","同事","家人","家人",
    # Time & space
    "现在","今天","明天","昨天","前天","后天","今年","明年","去年","早上","上午","中午","下午","晚上","夜里","刚才","以后","以前","之前","之后","时候","时间","小时","分钟","秒","天","月","年","星期","周","一直","总是","经常","常常","有时","偶尔","马上","立刻","刚刚","已经","终于","突然","忽然","原来","后来","然后","接着","先","再","又","还","才","就",
    "上","下","前","后","左","右","里","外","中","内","旁","旁边","中间","里面","外面","前面","后面","上面","下面","地方","位置","房间","家里","家","学校","公司","医院","公园","城市","国家","世界","地球","宇宙","太阳","月亮","星星","天空","空气","水","火","风","雨","雪",
    # Common verbs
    "是","不是","有","没有","在","去","来","回","到","走","跑","站","坐","睡","起床","吃","喝","看","看见","听","听见","说","说话","讲","告诉","问","回答","叫","喊","笑","哭","想","觉得","认为","以为","知道","认识","懂","明白","了解","理解","发现","找到","找","给","拿","放","带","送","买","卖","开","关","用","做","干","写","读","学","学习","教","工作","上班","休息","玩","开始","结束","完成","继续","停","停止","等","帮","帮忙","帮助","让","请","借","还","怕","害怕","喜欢","爱","讨厌","恨","希望","愿意","打算","准备","决定","相信","怀疑","担心","放心","注意","小心","忘记","忘","记得","记住","离开","进入","出来","出去","进来","进去","过来","过去","起来","下去","上来","下来","回来","回去","变成","成为","发生","出现","消失","存在","改变","影响","保护","解决","处理","检查","研究","实验","测试","证明","解释","说明","表示","感觉","感到","需要","应该","必须","可以","能","能够","会","要","想","敢","肯","得","值得",
    # Common adjectives & adverbs
    "好","不好","坏","大","小","多","少","长","短","高","低","矮","远","近","快","慢","早","晚","新","旧","老","年轻","冷","热","暖","凉","亮","暗","黑","白","红","蓝","黄","绿","重","轻","难","容易","简单","复杂","重要","主要","特别","普通","正常","奇怪","危险","安全","清楚","糊涂","真","假","对","错","不错","可以","行","不行","没关系","没问题","当然","一定","肯定","必须","大概","可能","也许","应该","其实","确实","实在","真的","非常","很","挺","太","最","更","比较","有点","一点","稍微","完全","简直","根本","几乎","差不多","一直","一共","一起","一样","一般","一边","所有","全部","整个","每个","其他","另外",
    # Function words / grammar
    "的","地","得","了","着","过","吗","呢","吧","啊","呀","哦","嗯","哎","喂","啦","嘛","呗","的","之","和","跟","同","与","或","或者","还是","但","但是","可是","不过","虽然","虽然","因为","所以","如果","要是","只要","只有","无论","不管","即使","哪怕","为了","关于","对于","由于","根据","按照","通过","除了","连","甚至","尤其","而且","并且","不仅","不但","也","都","全","只","光","才","就","再","又","还","却","竟然","居然","竟然","到底","究竟","反正","既然","否则","不然","于是","因此","所以","然而","毕竟","其实","只是","至少","最多","大概","大约","左右","以上","以下","之内","之外","之间","当中","之中",
    # Numbers & measure words
    "零","一","二","两","三","四","五","六","七","八","九","十","百","千","万","亿","半","第一","第二","个","只","条","本","张","件","位","名","次","遍","下","天","年","月","点","分","秒","种","类","样","些","点儿","块","元","米","公里","公斤","度","份","套","台","辆","架","艘","座","栋","家","所","场","回","趟","声","口","句","段","篇",
    # High-frequency Three-Body drama easy words
    "科学","物理","物理学","数学","技术","系统","信号","数据","电脑","计算机","手机","电话","照片","相机","电影","新闻","节目","记者","会议","报告","计划","任务","项目","结果","原因","问题","办法","方法","情况","事情","消息","信息","秘密","真相","证据","现场","调查","组织","中心","单位","领导","队长","同志","军官","士兵","人类","文明","生命","社会","历史","未来","命运","选择","机会","希望","梦想","自由","幸福","痛苦","害怕","紧张","冷静","认真","仔细","努力","坚持","放弃","失败","成功","自然","环境","光线","声音","颜色","味道","温度","时间","空间","速度","力量","能量","规则","规律","逻辑","条件","标准","范围","程度","方向","目标","意义","价值","作用","效果","反应","变化","发展","进步","下降","上升","增加","减少",
]


def call_gemini(prompt, api_key):
    last_err = None
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": 32768,
            },
        }
        for attempt in range(3):
            try:
                r = requests.post(url, json=payload, timeout=180)
                if r.status_code == 429 or r.status_code >= 500:
                    last_err = f"{model} {r.status_code}"
                    time.sleep(3 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    last_err = f"{model} {r.status_code}: {r.text[:200]}"
                    break
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text), model
            except Exception as exc:
                last_err = f"{model}: {exc}"
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"All models failed: {last_err}")


def extract_from_notes(files):
    """Extract all `한자(병음, 뜻)` entries already curated across all 30 episodes."""
    entries = {}
    pat = re.compile(r"([\u4e00-\u9fff]{1,6})\(([^,)]+),\s*([^)]+)\)")
    for fp in files:
        with open(fp, encoding="utf-8") as f:
            items = json.load(f)["items"]
        for it in items:
            nt = it.get("note", "")
            for m in pat.finditer(nt):
                hz = m.group(1).strip()
                py = m.group(2).strip()
                ko = m.group(3).strip()
                # Skip entries where pinyin part has Korean chars (e.g., `这(이것)`) or empty
                if not py or not ko or re.search(r"[\uac00-\ud7af]", py):
                    continue
                if len(ko) > 40 or len(py) > 36:
                    continue
                if hz not in entries:
                    entries[hz] = [py, ko]
    return entries


def extract_frequent_chars(files, top_n=400):
    c = Counter()
    for fp in files:
        with open(fp, encoding="utf-8") as f:
            items = json.load(f)["items"]
        for it in items:
            for ch in it.get("zh", ""):
                if "\u4e00" <= ch <= "\u9fff":
                    c[ch] += 1
    return [ch for ch, _ in c.most_common(top_n)]


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    files = sorted(glob.glob(os.path.join(DATA_DIR, "ep*.json")))
    entries = extract_from_notes(files)
    print(f"Extracted {len(entries)} entries from existing 30-episode study notes.")

    top_chars = extract_frequent_chars(files, top_n=350)
    missing = []
    seen = set(entries.keys())
    for w in CORE_EASY_WORDS + top_chars:
        if w not in seen and re.fullmatch(r"[\u4e00-\u9fff]{1,6}", w):
            seen.add(w)
            missing.append(w)

    print(f"Need to fetch {len(missing)} missing easy words / top frequent chars via Gemini...")

    batch_size = 120
    for bi in range(0, len(missing), batch_size):
        batch = missing[bi:bi + batch_size]
        prompt = f"""Provide concise Korean dictionary entries for each Simplified Chinese word/character below.
Use natural spoken Mandarin Pinyin with accurate tone marks, including:
- `不` sandhi (`bú` before 4th tone), `一` sandhi (`yí` before 4th tone, `yì` before 1/2/3rd tone)
- neutral tone for common particles/words (`ge`, `de`, `le`, `ma`, `shíhou`, `zhīdao`, `gàosu`, `míngbai`, `dìfang`, `péngyou`, `xǐhuan`, `rènshi`, `dōngxi`, `guānxi`, `shìqing`, `yìsi`)
Keep Korean meaning very short (1–4 words, e.g. `알다`, `가다`, `매우, 아주`, `문제`).

Words:
{json.dumps(batch, ensure_ascii=False)}

Output ONLY a valid JSON object mapping each Chinese word to `[pinyin, korean_meaning]`:
{{"word": ["pinyin", "뜻"]}}
"""
        res, model = call_gemini(prompt, api_key)
        added = 0
        if isinstance(res, dict):
            for k, v in res.items():
                if isinstance(v, list) and len(v) == 2 and v[0] and v[1]:
                    entries[k] = [str(v[0]).strip(), str(v[1]).strip()]
                    added += 1
        print(f"  [Batch {bi // batch_size + 1}/{(len(missing) + batch_size - 1) // batch_size}] {model}: +{added}", flush=True)
        time.sleep(1.0)

    # Write compact minified JSON (much faster download on mobile!)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = os.path.getsize(OUT_PATH) / 1024
    print(f"Saved {len(entries)} entries to dict.json ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
