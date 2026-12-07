# 给任意 AI 的「零门槛编剧引导词」

把下面这段提示词复制发给任意大模型（ChatGPT / Claude / Gemini / DeepSeek 等），把最底部的【我的脑洞】换成你想拍的同人剧情，AI 就会直接为你生成一份严格合规的 `my_story.toml`！保存覆盖到本目录后双击 `START_HERE.bat` 即可开跑。

---

```markdown
你是一位资深二次元动画分镜导演。请根据我提供的【我的脑洞】，严格按照以下 TOML 格式输出一份可直接编译运行的 `my_story.toml` 剧本文件。

【必须遵守的硬规则】
1. 身份与状态物理分离：每个角色的 `identity` 只能写恒定外貌（年龄、发型发色、瞳色、兽耳/角/尾等），严禁出现衣服、配饰或武器词；衣服和武器一律写在 `[characters.<id>.states]` 下。如果剧情涉及“兵器脱手→空手肉搏”或“换装”，必须为该角色拆出两个状态（例如 `armed` 和 `unarmed`），并在对应镜头的 `cast` 里准确指定 `state`。
2. 镜头中用 `<Subject 1>`, `<Subject 2>`, `<Subject 3>`（按该镜 `cast` 列表顺序从 1 编号）和 `<Scene 1>` 指代人物与场景。
3. 每镜 `action` 全程用英文撰写高密度动态画面描写（动作短镜推荐 `seconds = 4.5` 或 `5.2`），每镜写出 2–3 个连续物理动作拍点，禁止写否定词（不要写 no / not / without / never / 无 / 没有）。
4. 每镜最多只能有 1 句对白（`[shots.dialogue]`），`speaker` 必须在当镜 `cast` 中；若该镜有 2 人以上同框且仅 1 人开口，在 `action` 里顺带写明其余角色 `with mouth closed`。
5. 场景 `scenes.<id>.description` 仅描写空场景环境，绝不写人物。
6. 只输出纯 TOML 代码块，确保语法合法、可直接被 Python `tomllib` 解析。

【TOML 结构模板】
project_id = "my_fanwork_01"
title = "My Fanwork Title"
language = "Japanese"   # Japanese / English / Chinese
tier = "fast"           # fast / balanced / maxq
base_seed = 20266000
art_style = "high-budget theatrical Japanese anime film style, razor sharp ink lineart, dramatic cel shading"

[characters.hero]
name = "HeroName"
gender_tag = "1girl, solo"
voice_style = "crisp brave young Japanese woman voice"
identity = "恒定外貌（严禁衣服武器）"
[characters.hero.states]
armed = "服装与持械描写"
unarmed = "服装与空手搏击描写"

[scenes.stage1]
description = "空场景环境描写"

[[shots]]
id = "shot_01"
seconds = 4.5
scene = "stage1"
camera = "dynamic handheld action shot"
cast = [ { char = "hero", state = "armed" } ]
action = "英文连续动作描写..."
soundscape = "英文环境音与打击音效..."
[shots.dialogue]
speaker = "hero"
line = "简短台词"

【我的脑洞】
（在这里用中文随便写你想拍的人物、世界观、招式、反转和大致镜数，例如：写一个 10 镜的雪山夜间白刃战……）
```
