# 进度文件格式

## 有文件 / shell 的环境（Claude Code、Codex 等）

所有进度在工作目录 `.study/` 下，每个学习集一个 JSON：`.study/<set>.json`。用户粘贴的原文存为 `.study/<set>.source.md`。

文件里有标准答案。盲答阶段不要把它读给学习者看；需要列题目时用 `study_state.py show`（只输出题干和采分点个数）。提醒学习者这个文件相当于「答案本」。

```json
{
  "version": 1,
  "set": "little-red-riding-hood",
  "title": "小红帽",
  "source": "examples/little-red-riding-hood.md",
  "created": "2026-12-01",
  "chapters": [{"id": "ch1", "title": "出门前的叮嘱", "start": 0, "end": 420, "chars": 400}],
  "questions": [{
    "id": "ch1-q1", "chapter": "ch1", "type": "过程/因果链", "difficulty": "进阶",
    "stem": "……", "standard_answer": "……", "source_anchor": "……",
    "rubrics": [{"id": "r1", "text": "……", "source_quote": "……"}]
  }],
  "attempts": [{
    "qid": "ch1-q1", "mode": "learn", "round": 1, "date": "2026-12-01",
    "answer": "学习者原话",
    "checks": [{"rubric_id": "r1", "status": "partial", "note": "缺了……"}],
    "score": 1.5, "max_score": 3, "ratio": 0.5,
    "contradictions": ["说「猎人开枪打死了狼」→ 原文：没有开枪，用剪刀剪开狼肚子"],
    "auto_wrong": true, "manual_wrong": false, "peeked": false, "note": ""
  }],
  "cards": {
    "ch1-q1": {"status": "active", "since": "2026-12-01", "repetition": 0, "interval_days": 1, "ease_factor": 2.5,
               "good_streak": 0, "next_review": "2026-12-02", "last_reviewed": null, "history": []}
  }
}
```

- `chapter` 为列表时是跨章综合题。
- `mode`: `learn`（学习轮）或 `review`（复习，另带 `rating`）。申诉改判后的作答带 `amended_from`（原判定）。
- `contradictions`：作答里与原文矛盾的说法（讲错）。非空时 `auto_wrong` 为 true（得分率 < 60% 也会让它为 true）。旧进度文件没有这个字段，按空列表处理。
- `peeked`：只表示这一题是在学习者看过原文后答的（他看原文时正在答这题）。
- `cards` 只放错题池里的题；`since` 是入池日期，`history` 是每次复习的评价和下次日期。
- 日期只精确到天，按学习者本地日期。测试或补录时脚本可加 `--date YYYY-MM-DD`。

## 无文件模式（网页聊天，无法写文件）

每次「结束」或用户要求时，输出一个进度快照代码块，让学习者自己保存，下次开场贴回来：

```
## 学习进度快照 · 小红帽 · 2026-12-01
章节：ch1 出门前的叮嘱 ✅ 4/5 | ch2 林中遇狼 ✅ 2.5/4 | ch3 未开始
错题池（下次复习日 / 连续 good / EF / 入池原因）：
- ch2-q1 小红帽为什么离开大路？（2026-12-02 / 0 / 2.5 / 低于 60%）
- ch5-q1 猎人是怎么救出外婆和小红帽的？（2026-12-02 / 0 / 2.5 / 讲错）
- ch4-q2 ……（2026-12-02 / 0 / 2.5）
已掌握：无
```

快照里**不写标准答案和采分点内容**（避免下次开场被剧透）；下次贴回时，你按原文重新生成同一题的采分点再批改。
