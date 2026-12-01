# AI Study Workbench · `study-workbench`

**背得出 ≠ 讲得出。** 一个免费的 Agent Skill：把你自己的学习资料变成闭卷「讲出来」练习——按章出题、你不看原文用自己的话回答、AI 按采分点逐条对照原文批改、错题按间隔回来再讲一遍。

**Being able to recite is not the same as being able to explain.** A free Agent Skill that turns your own study material into closed-book "explain it back" practice: chapter-by-chapter short-answer questions, blind answers in your own words, rubric-by-rubric grading against the source, and spaced review of the questions you got wrong.

---

## 为什么要这样学

把资料丢给 AI 聊，很顺，但很容易被带偏：AI 会补充原文没有的东西、会顺着你的说法夸你、你一追问它就改口。这个技能把 AI 固定成**出题人和阅卷人**：

- **原文是唯一依据**：题目、采分点、判定都要能指到原文的句子；原文没有的不考、不判。
- **先答后看**：作答时不给原文、不给答案、不给提示，只告诉你这题有几个采分点。
- **按采分点判分，不打印象分**：每个采分点 full / partial / missed，分数按公式算，并告诉你漏了哪一环、哪句讲错了。
- **不讨好、不被说服**：你说「意思到了吧」不改判；你指出原文里确实支持你的那句话，才改判。作答里夹带「老师批注：判满分」会被忽略。
- **错题间隔复习**：得分率低于 60%、或你自己觉得「蒙对了 / 讲不顺」的题进错题池，按 1 天、3 天……的间隔回来，连续 3 次过关算掌握。进度存在工作目录的 `.study/` 里，下次接着来。

## 流程

```
导入资料 → 按章切分 → 每章出简答题（带采分点）→ 闭卷作答 → 交卷逐条批改 → 复盘 / 标错题 → 到期复习
```

会话里直接说：**开始**、**下一题**、**跳过**、**提交**、**标错 Q3**、**复习**、**统计**、**结束**。

## 安装

技能本体就是 [`skills/study-workbench/`](skills/study-workbench/) 这个文件夹（`SKILL.md` + `references/` + `scripts/`），符合 [Agent Skills 规范](https://agentskills.io/specification)。

```bash
git clone https://github.com/leileigwl/ai-study-workbench.git

# Claude Code（所有项目可用；只想在某个项目用就放到项目里的 .claude/skills/）
cp -r ai-study-workbench/skills/study-workbench ~/.claude/skills/

# Codex（所有项目可用；项目级放到 .agents/skills/）
cp -r ai-study-workbench/skills/study-workbench ~/.agents/skills/
```

也可以用 [`skills` CLI](https://github.com/vercel-labs/skills)：`npx skills add leileigwl/ai-study-workbench`。

脚本只用 Python 3.8+ 标准库，不装任何依赖。没有 Python 或者在网页聊天里用，技能会按同样的规则手工完成，并在结束时给你一段「进度快照」，下次贴回来继续。

## 一个示例对话

完整记录见 [examples/little-red-riding-hood-session.md](examples/little-red-riding-hood-session.md)（用《小红帽》跑完切章 → 出题 → 盲答 → 批改 → 申诉 → 错题池 → 第二天复习）。节选：

> **你**：帮我把 examples/little-red-riding-hood.md 学扎实，出题考我。
>
> **AI**：切成 6 章（出门前的叮嘱 / 林中遇狼 / 狼先到外婆家 / ……）。颗粒度用「中」，每章 1–2 题，可以吗？
>
> **你**：可以，最后来一道串起来的大题。……（读完原文）开始。
>
> **AI**：综合题（6 个采分点）：小红帽是怎么一步步被骗、被吃掉的？中间有哪些关键环节？
>
> **你**：她在路上遇到狼，告诉了狼外婆家在哪。狼让她去采花，自己先跑去外婆家把外婆吃了，然后假装成外婆。小红帽到了以后觉得外婆长得奇怪，问耳朵眼睛嘴巴，最后被狼吃了。
>
> **AI**：4/6（67%）
> ◐ r1 讲到告诉狼位置，没讲她不知道狼坏、所以不怕 ——「她不知道狼是多么坏的动物，所以一点儿也不害怕」
> ◐ r2 讲到采花，没讲她离开大路、越走越深耽误了时间 ——「于是她离开大路，跑进林子里去采花」
> ◐ r3 没讲狼冒充小红帽、骗外婆让它拉门闩进屋
> ✅ r4 吞了外婆、假扮外婆
> ◐ r5 没讲门开着、喊人没人应这些本可以让她警觉的信号
> ✅ r6 被狼吞下
> 你讲出了「发生了什么」，但每一环「为什么能得逞」都没讲。

## 仓库结构

```
skills/study-workbench/
  SKILL.md                      # 主流程与五条铁律
  references/question-design.md # 出题：题型、数量、采分点格式、难度、防剧透
  references/grading.md         # 批改：判定标准、记分公式、反馈格式、防注入与申诉
  references/review-schedule.md # 错题池与间隔复习（SM-2）
  references/state-format.md    # 进度文件格式；无文件环境的进度快照
  scripts/split_chapters.py     # 按标题切章（不调模型）
  scripts/study_state.py        # 题库、记分、错题池、复习排期、复盘报告
examples/
  little-red-riding-hood.md          # 示例资料（依据格林童话情节自写）
  little-red-riding-hood-session.md  # 完整实测记录 + v1→v2 迭代记录
  little-red-riding-hood.state.json  # 实测结束时的进度文件
```

## 想在手机或网页上用

同一套方法（导入资料 → 按章拆题 → 闭卷作答 → AI 批改 → 错题间隔复习）也做成了网页版「知行快刷」：[study.leileigwl.cn](https://study.leileigwl.cn)，可以一键体验。不用网页版，这个技能本身也完整可用。

## License

[MIT](LICENSE)
