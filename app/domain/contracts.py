PROFILE = {
    "title": "邻声馆·口述史剪辑重复线索",
    "summary": "口述史编辑审查两个录音节选是否讲述同一片段，依据已授权的切片给出可复核线索。",
    "object": "口述史授权录音节选及人工配对判定",
    "outcome": "附时码与最短借用路径的近重复待核清单和已处理配对台账",
    "workflow": ["录入匿名化转写", "对授权片段计算近重复", "沿人工确认的重复链借用转写召回候选",
                 "复核为重复或独立片段", "撤销许可后从所有结果方向移除"],
}
RECORDS = [
    {"id": "OH-A", "title": "访谈甲", "text": "the second bell marked the ferry departure across the estuary",
     "start_ms": 16000, "end_ms": 23300, "license": "archive", "version": 1},
    {"id": "OH-B", "title": "访谈乙", "text": "the second bell marked the ferry departure across estuary banks",
     "start_ms": 41000, "end_ms": 46700, "license": "archive", "version": 1},
    {"id": "OH-L", "title": "内阅访谈", "text": "the second bell marked the ferry departure across the estuary",
     "start_ms": 32000, "end_ms": 40100, "license": "desk", "version": 1},
    {"id": "OH-W", "title": "仓库口述", "text": "seasonal market sales guided lantern shipment north",
     "start_ms": 5800, "end_ms": 10400, "license": "archive", "version": 1},
]
POLICY = {"minimum_similarity": 0.45, "allowed": {"viewer": ["archive"], "editor": ["archive", "desk"],
          "publisher": ["archive", "desk"]}}
OTHER_POLICY = {**POLICY, "minimum_similarity": 0.92}
DEMOS = [({"clip": "OH-A"}, "OH-B"), ({"clip": "OH-W"}, None), ({"clip": "unknown"}, None)]
COMMANDS = {"resolve-pair": "复核当前版本的节选配对，直接比对不到也可由人工确认",
            "revoke-clip": "撤销某片段检索许可"}
