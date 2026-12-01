# SeedAudio 1.5 Prompt Craft (ListenHub Voice 1.5)

Treat SeedAudio 1.5 (`listenhub-voice-1.5`) as a **timeline audio director**, not a plain TTS box. One prompt directs dialogue, character timbres, room acoustics, foley SFX, and musical beds simultaneously — up to 360 seconds in a single pass.

## The Five-Part Skeleton

Keeping this skeleton prevents early cutoff, speaker drift, and muddy mixes:

1. **Opening overview (1–2 lines)**: Total target duration, genre/mood, language, and the rule that speakers read only dialogue lines.
2. **Cast & vocal traits**: Age, gender, vocal register, texture, speaking pace, and emotional arc for each character. If binding `--voice` specs, map `@音频1`, `@音频2`, ... explicitly.
3. **Ambience & music bed**: Audible room floor, mic proximity, concrete instruments, and dynamic ducking when voices speak.
4. **Negative constraints**: State explicitly what must *not* appear (e.g. `全程无旁白以外的杂声`, `无电子鼓点`, `不要读出括号内的舞台提示`).
5. **Chronological timeline or verbatim drama body**: Dialogue + acting cues + timed foley SFX in strict story order.

## Four Hard Craft Rules

1. **Stay under 1400 characters per API request.**
   Run `python3 scripts/script_builder.py lint-seedaudio <prompt.txt>` before calling the API. For chapters longer than ~2.5 minutes, split into clean acts (`part1.txt`, `part2.txt`), generate each via `listenhub_voice.py`, and concatenate with FFmpeg.
2. **Describe audible physics, never vague adjectives.**
   - Avoid: `"高级的电影配乐"`, `"震撼的音效"`, `"cinematic music"`.
   - Use: `"稀疏古琴泛音配合低沉洞箫铺底，人声开口时退居背景"`, `"破陶碗底轻磕枯木杖，发出一声干脆发闷的笃，近场干声"`.
   - Specify four traits for every SFX: **source, action, texture, distance**.
3. **Match character count to time.**
   Natural Chinese drama delivery fits **6–8 characters per 3 seconds** (2.0–2.8 chars/s, slower on dramatic pauses). English fits **6–9 words per 3 seconds**. Cramming 25 Chinese characters into a 3-second slot forces rushed delivery and breaks downstream cues.
4. **Preserve source text verbatim for novel adaptations.**
   Use `{{start~end}}` anchors in a template file and run `script_builder.py fill` + `script_builder.py check` so zero characters are paraphrased or dropped.

## Example Drama Prompt (Chinese, ~50s, < 650 chars)

```text
60秒中文古风评书微广播剧，冷幽默开场后转入苍凉悲壮。只朗读角色台词，不要读出括号和方括号内的导演与音效提示。

【角色与音色】
- 旁白：成熟稳健男声，评书说书腔，机趣干脆，后期语气沉厚有力。
- 朱五四：淳朴憨厚的中年农夫男声，略带北方泥土味，慢悠悠扳指头念叨。
- 朱重八：十七岁清亮倔强少年男声，咬字干净带沙哑狠劲。

【声场与配乐】
前期暖黄茶馆说书氛围，稀疏琵琶短句轻挑；中段转入荒野旱风与远雷低鸣，洞箫独奏；尾声低沉堂鼓渐起，人声开口时配乐退居背景。

〔醒木清脆一拍，琵琶起兴〕
旁白（说书腔，机趣干脆）：我们从一个离谱到极点的档案说起。姓名，朱元璋，曾用名，朱重八。你没听错，老朱家起名不翻字典，全靠算术。
朱五四（老实巴交，扳指头）：咱爹叫朱初一，咱叫朱五四，你生下来凑个整，就叫重八吧，好养活！
〔旱风骤起，低沉洞箫切入〕
旁白（语气骤沉）：至正四年，淮西大旱。十七岁的朱重八领了一只破陶碗、一根打狗棍，独自走出皇觉寺山门。
〔破陶碗轻磕木杖，一声沉实的笃〕
朱重八（咬牙抬头，目光如炬）：天不给活路，那我就自己走一条出来！
〔堂鼓重击，气势收尾〕
旁白（高昂有力）：谁也想不到，这个满身尘土的小乞丐，将在二十四年后，建立大明！
```
