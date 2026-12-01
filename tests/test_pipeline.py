#!/usr/bin/env python3
"""
End-to-end test suite and strict secret-leak audit for listenhub-audio-drama.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import align_audio  # noqa: E402
import init_project  # noqa: E402
import listenhub_client  # noqa: E402
import listenhub_image  # noqa: E402
import listenhub_voice  # noqa: E402
import mix_audio  # noqa: E402
import prep_assets  # noqa: E402
import render_video  # noqa: E402
import script_builder  # noqa: E402


def make_sine_wav(path: Path, dur: float = 0.7, freq: int = 440) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={freq}:duration={dur}",
            "-ac",
            "1",
            "-ar",
            "44100",
            str(path),
        ],
        check=True,
    )


class TestListenHubAudioDrama(unittest.TestCase):
    def test_01_secret_redaction_and_zero_leak_audit(self) -> None:
        """Ensure zero real API keys or personal local paths exist anywhere in the repo."""
        self.assertEqual(listenhub_client.mask_key(None), "<unset>")
        self.assertEqual(listenhub_client.mask_key("lh_sk_1234567890abcdef"), "lh_sk_...cdef")

        # Scan every tracked text file in repository (excluding tests/ itself)
        secret_patterns = [
            re.compile(r"lh_sk_[A-Za-z0-9]{16,}"),  # real ListenHub key pattern
            re.compile(r"sk-[A-Za-z0-9]{20,}"),     # OpenAI-style real key
            re.compile(r"AIza[0-9A-Za-z\-_]{35}"),  # Google API key
            re.compile(r"/Users/[A-Za-z0-9._-]+/"), # personal macOS home path
        ]
        # Allowed obvious placeholder strings
        placeholders = {"lh_sk_your_key_here", "lh_sk_your_personal_key_here"}

        text_exts = {".py", ".md", ".js", ".html", ".json", ".txt", ".yml", ".yaml", ""}
        leaks = []
        for path in SKILL_ROOT.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(SKILL_ROOT)
            if any(part in {".git", "__pycache__", "tests"} for part in rel.parts):
                continue
            if path.suffix.lower() not in text_exts:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            for pat in secret_patterns:
                for m in pat.finditer(content):
                    token = m.group(0)
                    if token in placeholders:
                        continue
                    leaks.append(f"{rel}: matched {token!r}")
        self.assertEqual(leaks, [], f"Potential secret/path leaks found: {leaks}")

        # Verify missing key error guides user to their own ListenHub account
        old_env = os.environ.pop("LISTENHUB_API_KEY", None)
        old_cfg = listenhub_client.OPENAPI_CONFIG_PATH
        try:
            listenhub_client.OPENAPI_CONFIG_PATH = Path("/nonexistent/openapi.json")
            with self.assertRaises(listenhub_client.ListenHubError) as ctx:
                listenhub_client.require_api_key()
            msg = str(ctx.exception)
            self.assertIn("LISTENHUB_API_KEY", msg)
            self.assertIn("ListenHub", msg)
        finally:
            listenhub_client.OPENAPI_CONFIG_PATH = old_cfg
            if old_env is not None:
                os.environ["LISTENHUB_API_KEY"] = old_env

    def test_02_listenhub_voice_payload_schema(self) -> None:
        """Validate SeedAudio 1.5 default model, voice specs, 1400-char ceiling, and exclusions."""
        voices = listenhub_voice.parse_voice_specs(
            ["speaker:spk_01", "reference:https://example.com/v2.mp3"],
            model="listenhub-voice-1.5",
        )
        self.assertEqual(
            voices,
            [
                {"type": "speaker", "id": "spk_01"},
                {"type": "reference", "url": "https://example.com/v2.mp3"},
            ],
        )

        # Max 6 voices in 1.5, 3 in 1.0
        with self.assertRaises(ValueError):
            listenhub_voice.parse_voice_specs([f"speaker:s{i}" for i in range(7)], model="listenhub-voice-1.5")
        with self.assertRaises(ValueError):
            listenhub_voice.parse_voice_specs([f"speaker:s{i}" for i in range(4)], model="listenhub-voice-1.0")

        payload = listenhub_voice.build_generate_payload(
            text="60秒古风评书广播剧。旁白：话说大明开国。",
            duration_hint=60,
            voices=voices,
            audio_format="mp3",
        )
        self.assertEqual(payload["model"], "listenhub-voice-1.5")
        self.assertEqual(payload["mode"], "create")
        self.assertEqual(payload["durationHint"], 60)
        self.assertEqual(len(payload["voices"]), 2)

        # Over 1400 chars rejected
        with self.assertRaises(ValueError):
            listenhub_voice.build_generate_payload(text="字" * 1401)

        # Voices + image mutually exclusive
        with self.assertRaises(ValueError):
            listenhub_voice.build_generate_payload(
                text="旁白：测试",
                voices=voices,
                image={"url": "https://example.com/a.png"},
            )

    def test_03_listenhub_image_payload_schema(self) -> None:
        """Validate default Seedream 5.5 schema, 4K guard, and inlineData/fileData refs."""
        with tempfile.TemporaryDirectory() as td:
            ref_img = Path(td) / "sheet.png"
            Image.new("RGB", (64, 64), (240, 235, 225)).save(ref_img)

            payload = listenhub_image.build_image_payload(
                prompt="水墨皮影人物全身图，无文字",
                size="2K",
                ratio="3:4",
                references=[str(ref_img), "https://example.com/ref.png"],
            )
            self.assertEqual(payload["provider"], "bytedance")
            self.assertEqual(payload["model"], "seedream-5-5")
            self.assertEqual(payload["imageConfig"], {"imageSize": "2K", "aspectRatio": "3:4"})
            self.assertIn("inlineData", payload["referenceImages"][0])
            self.assertEqual(payload["referenceImages"][0]["inlineData"]["mimeType"], "image/png")
            self.assertIn("fileData", payload["referenceImages"][1])

            # seedream-5-5 rejects 4K
            with self.assertRaises(ValueError):
                listenhub_image.build_image_payload(prompt="test", model="seedream-5-5", size="4K")

    def test_04_script_builder_and_seedaudio_linter(self) -> None:
        """Validate verbatim template fill/check + SeedAudio 1.5 linter rules."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = "夜雨落在石板路上。他低声说：“天亮前必须出发。”"
            src_file = root / "source.txt"
            src_file.write_text(source, encoding="utf-8")

            tpl = (
                "【角色与音色】\n旁白：沉稳男声\n\n"
                "===正文开始===\n"
                "【旁白|低沉】{{夜雨~上。}}\n"
                "〔音效：远雷滚过〕\n"
                "【主角|坚定】{{他低声~出发。”}}\n"
                "===正文结束===\n"
            )
            tpl_file = root / "part1.tpl.txt"
            tpl_file.write_text(tpl, encoding="utf-8")

            out_dir = root / "out"
            res = script_builder.fill_templates(source, [tpl_file], out_dir)
            self.assertEqual(len(res), 1)
            filled_path = Path(res[0]["output"])
            ok, msg = script_builder.verify_verbatim(source, [filled_path])
            self.assertTrue(ok, msg)

            parsed = script_builder.parse_script_text(filled_path.read_text(encoding="utf-8"))
            exported = script_builder.export_seedaudio_text(parsed)
            self.assertTrue(exported["lint"]["ok"])
            self.assertIn("远雷滚过", exported["prompt"])

            # Linter catches >1400 chars, overlap, rushed speech, and vague words
            bad_prompt = (
                "[0.0s:2.0s] 旁白：“一二三四五六七八九十一二三四五” 配高级的音乐\n"
                "[1.5s:4.0s] 旁白：“重叠测试”\n" + ("充" * 1410)
            )
            lint = script_builder.lint_seedaudio_prompt(bad_prompt)
            self.assertFalse(lint["ok"])
            self.assertTrue(any("1400" in e for e in lint["errors"]))
            self.assertTrue(any("Overlapping" in e for e in lint["errors"]))
            self.assertTrue(any("rushed" in w for w in lint["warnings"]))
            self.assertTrue(any("Vague" in w for w in lint["warnings"]))

    def test_05_prep_assets_unwhite_and_puppet(self) -> None:
        """Ensure 4-edge unwhite keeps interior white shirt intact and puppet rim applies cleanly."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = Image.new("RGBA", (200, 200), (252, 250, 245, 255))
            d = ImageDraw.Draw(img)
            # Dark cloak outline with a white inner shirt
            d.rectangle([50, 40, 150, 170], fill=(35, 30, 28, 255))
            d.rectangle([80, 70, 120, 130], fill=(255, 255, 255, 255))

            # remove_holes=False keeps interior white shirt intact; remove_holes=True clears large enclosed white gaps
            unw_keep = prep_assets.op_unwhite(img, threshold=30, feather=10, remove_holes=False)
            self.assertEqual(unw_keep.getpixel((5, 5))[3], 0)        # outer background transparent
            self.assertEqual(unw_keep.getpixel((100, 100))[3], 255)  # interior white shirt preserved

            unw_holes = prep_assets.op_unwhite(img, threshold=30, feather=10, remove_holes=True, min_hole_area=600)
            self.assertEqual(unw_holes.getpixel((100, 100))[3], 0)   # large enclosed white gap cleared

            trimmed, meta = prep_assets.op_trim(unw_keep, pad=4)
            self.assertIn("foot_y", meta)
            puppet_cfg = {
                "rim_px": 4,
                "rim_color": [240, 232, 214, 255],
                "shadow_blur": 8,
                "shadow_offset": [4, 6],
                "shadow_color": [12, 10, 8, 120],
            }
            pup = prep_assets.op_puppet(trimmed, puppet_cfg)
            self.assertEqual(pup.mode, "RGBA")
            self.assertGreater(pup.width, trimmed.width)

            # Checkerboard contact sheet preview
            p1 = root / "pup.png"
            pup.save(p1)
            prev = root / "preview.png"
            prep_assets.make_checkerboard_preview([p1], prev)
            self.assertTrue(prev.exists())

    def test_06_align_audio_three_tiers(self) -> None:
        """Test Tier 1 (ListenHub Cloud ASR transcript) and Tier 3 (RMS envelope fallback)."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a1 = root / "a1.wav"
            a2 = root / "a2.wav"
            master = root / "master.wav"
            make_sine_wav(a1, dur=0.9, freq=420)
            make_sine_wav(a2, dur=0.9, freq=520)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(a1),
                    "-f", "lavfi", "-t", "0.5", "-i", "anullsrc=r=44100:cl=mono",
                    "-i", str(a2),
                    "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[out]",
                    "-map", "[out]", str(master),
                ],
                check=True,
            )

            script_path = root / "part1.txt"
            script_path.write_text(
                "===正文开始===\n"
                "【旁白|沉稳】夜色压低。\n"
                "【主角|低声】出发吧。\n"
                "===正文结束===\n",
                encoding="utf-8",
            )
            parsed = script_builder.parse_script_text(script_path.read_text(encoding="utf-8"))

            # Tier 1: Mock ListenHub Cloud ASR JSON response
            transcript_json = root / "transcript.json"
            transcript_json.write_text(
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "sentences": [
                                {
                                    "text": "夜色压低",
                                    "startMs": 50,
                                    "endMs": 880,
                                    "words": [
                                        {"text": "夜色", "startMs": 50, "endMs": 450},
                                        {"text": "压低", "startMs": 450, "endMs": 880},
                                    ],
                                },
                                {
                                    "text": "出发吧",
                                    "startMs": 1420,
                                    "endMs": 2250,
                                    "words": [
                                        {"text": "出发吧", "startMs": 1420, "endMs": 2250},
                                    ],
                                },
                            ]
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            words = align_audio.parse_listenhub_transcript(json.loads(transcript_json.read_text(encoding="utf-8")))
            self.assertEqual(len(words), 3)
            self.assertAlmostEqual(words[0]["start"], 0.05, places=2)

            db_frames, dur = align_audio.compute_rms_envelope(master, frame_ms=50)
            aligned_cloud = align_audio.align_lines_whisper(parsed["lines"], words, dur, db_frames)
            self.assertEqual(len(aligned_cloud), 2)
            self.assertLess(aligned_cloud[0]["end"], aligned_cloud[1]["start"])
            self.assertAlmostEqual(aligned_cloud[1]["start"], 1.42, delta=0.25)

            # Tier 3: RMS fallback without ASR
            islands = align_audio.detect_speech_islands(db_frames)
            aligned_rms = align_audio.align_lines_rms(parsed["lines"], islands, dur, db_frames)
            self.assertEqual(len(aligned_rms), 2)
            self.assertLess(aligned_rms[0]["start"], aligned_rms[1]["start"])

    def test_07_mix_audio_sidechain(self) -> None:
        """Verify fallback route mix_audio.py creates master m4a and exact timing.json."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            c1 = root / "c1.wav"
            c2 = root / "c2.wav"
            bgm = root / "bgm.wav"
            make_sine_wav(c1, dur=0.5, freq=440)
            make_sine_wav(c2, dur=0.5, freq=554)
            make_sine_wav(bgm, dur=2.5, freq=220)

            plan = {
                "lead_silence": 0.2,
                "tail_silence": 0.3,
                "sample_rate": 44100,
                "clips": [
                    {"id": "line-000", "role": "旁白", "text": "第一句", "file": str(c1), "gap_after": 0.2},
                    {"id": "line-001", "role": "主角", "text": "第二句", "file": str(c2), "gap_after": 0.0},
                ],
                "bgm": [{"file": str(bgm), "start": 0.0, "end": 2.2, "volume": 0.25}],
            }
            plan_path = root / "mix_plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            out_m4a = root / "master.m4a"
            out_timing = root / "timing.json"

            subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "mix_audio.py"),
                    "--plan",
                    str(plan_path),
                    "--output",
                    str(out_m4a),
                    "--timing",
                    str(out_timing),
                ],
                check=True,
                capture_output=True,
            )
            self.assertTrue(out_m4a.exists())
            self.assertTrue(out_timing.exists())
            timing = json.loads(out_timing.read_text(encoding="utf-8"))
            self.assertGreater(timing["duration"], 1.4)
            self.assertEqual(len(timing["lines"]), 2)
            self.assertEqual(timing["lines"][0]["confidence"], "exact")

    def test_08_anti_black_frame_guard_catches_unmounted_scene(self) -> None:
        """Simulate a mismatched CUSTOM_SCENES registration and verify render_mp4 aborts early."""
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "broken-proj"
            init_project.init_project(
                proj, title="Broken Guard Test", subtitle="", style_key="noir-manga", audio_path=None, script_path=None
            )
            # Overwrite scenes.js with a WRONG global name so scene-1 never mounts DOM children
            (proj / "stage" / "scenes.js").write_text(
                "window.WRONG_SCENES = { 'scene-1': { init(){}, render(){} } };\n",
                encoding="utf-8",
            )
            drama = json.loads((proj / "drama.json").read_text(encoding="utf-8"))
            drama["duration"] = 3.0
            drama["cover"] = ""
            drama["scenes"] = [{"id": "scene-1", "start": 0.0, "end": 3.0}]
            (proj / "drama.json").write_text(json.dumps(drama, ensure_ascii=False, indent=2), encoding="utf-8")
            init_project.sync_project(proj)

            out_mp4 = proj / "should-not-render.mp4"
            with self.assertRaises(RuntimeError) as ctx:
                render_video.render_mp4(
                    project_root=proj,
                    stage_rel="stage/index.html",
                    audio_path=None,
                    output_path=out_mp4,
                    duration=3.0,
                    fps=10,
                    width=640,
                    height=360,
                    query="export=1",
                    fade_out=0.0,
                    crf=24,
                    check_visual_guard=True,
                )
            self.assertIn("Visual pre-render guard FAILED", str(ctx.exception))
            self.assertIn("CUSTOM_SCENES", str(ctx.exception))
            self.assertFalse(out_mp4.exists())

    def test_09_chrome_cdp_e2e_and_determinism(self) -> None:
        """Full headless Chrome CDP determinism + MP4 render verification."""
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo-e2e"
            init_project.init_project(
                proj, title="SeedAudio 1.5 测试", subtitle="第一回", style_key="ink-shadow", audio_path=None, script_path=None
            )

            # Generate a visible background asset
            bg_path = proj / "assets" / "img" / "bg.png"
            bg = Image.new("RGB", (960, 540), (96, 78, 56))
            d = ImageDraw.Draw(bg)
            d.ellipse([260, 120, 700, 420], fill=(185, 130, 82))
            bg.save(bg_path)

            (proj / "stage" / "scenes.js").write_text(
                """(function(){
  window.CUSTOM_SCENES = window.CUSTOM_SCENES || {};
  window.CUSTOM_SCENES["scene-1"] = {
    init(host) {
      host.innerHTML = '<img id="bg" class="layer-bg" src="../assets/img/bg.png" />';
    },
    render(t, localT) {
      const bg = document.getElementById("bg");
      if (bg) bg.style.transform = `scale(${(1.02 + localT * 0.02).toFixed(4)})`;
    }
  };
})();
""",
                encoding="utf-8",
            )
            drama = json.loads((proj / "drama.json").read_text(encoding="utf-8"))
            drama["duration"] = 2.0
            drama["cover"] = "../assets/img/bg.png"
            drama["scenes"] = [{"id": "scene-1", "start": 0.0, "end": 2.0}]
            (proj / "drama.json").write_text(json.dumps(drama, ensure_ascii=False, indent=2), encoding="utf-8")
            (proj / "tools" / "timing.json").write_text(
                json.dumps(
                    {
                        "duration": 2.0,
                        "lines": [{"id": "line-000", "role": "旁白", "text": "端到端测试台词。", "start": 0.2, "end": 1.8}],
                        "cues": [],
                        "cards": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            init_project.sync_project(proj)

            det = render_video.check_determinism(
                project_root=proj,
                stage_rel="stage/index.html",
                times=[0.2, 1.0, 1.8],
                width=640,
                height=360,
                query="export=1",
            )
            self.assertTrue(det["ok"], f"Determinism failed: {det}")

            audio = proj / "audio" / "master.wav"
            make_sine_wav(audio, dur=2.0, freq=330)
            out_mp4 = proj / "e2e-out.mp4"
            res = render_video.render_mp4(
                project_root=proj,
                stage_rel="stage/index.html",
                audio_path=audio,
                output_path=out_mp4,
                duration=2.0,
                fps=12,
                width=640,
                height=360,
                query="export=1",
                fade_out=0.2,
                crf=24,
                check_visual_guard=True,
            )
            self.assertTrue(out_mp4.exists())
            self.assertEqual(res["frames"], 24)

            probe = json.loads(
                subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out_mp4)],
                    text=True,
                )
            )
            codec_types = {s["codec_type"] for s in probe["streams"]}
            self.assertEqual(codec_types, {"video", "audio"})

    def test_10_auto_split_long_captions(self) -> None:
        """Long narration lines auto-split cleanly at punctuation into <=24-char timed captions."""
        lines = [
            {
                "id": "line-000",
                "role": "旁白",
                "direction": "苍凉",
                "text": "可乱世哪会管你叫什么。至正四年，淮西大旱，蝗虫遮天蔽日，短短半月，爹娘大哥相继离去。",
                "start": 10.0,
                "end": 20.0,
                "confidence": "exact",
            }
        ]
        split = script_builder.split_long_lines(lines, max_chars=22)
        self.assertGreaterEqual(len(split), 2)
        self.assertTrue(all(len(x["text"]) <= 22 for x in split))
        self.assertEqual("".join(x["text"] for x in split), lines[0]["text"])
        self.assertAlmostEqual(split[0]["start"], 10.0, places=2)
        self.assertAlmostEqual(split[-1]["end"], 20.0, places=2)
        for prev, cur in zip(split, split[1:]):
            self.assertAlmostEqual(prev["end"], cur["start"], places=2)

    def test_11_starter_example_valid(self) -> None:
        """Bundled starter-ink-shadow example passes verbatim check and SeedAudio 1.5 lint."""
        ex = SKILL_ROOT / "examples" / "starter-ink-shadow"
        src = (ex / "source.txt").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            res = script_builder.fill_templates(src, [ex / "prompts" / "part1.tpl.txt"], Path(td))
            ok, msg = script_builder.verify_verbatim(src, [Path(res[0]["output"])])
            self.assertTrue(ok, msg)
        sa_prompt = (ex / "prompts" / "seedaudio-part1.txt").read_text(encoding="utf-8")
        lint = script_builder.lint_seedaudio_prompt(sa_prompt)
        self.assertTrue(lint["ok"], f"Starter SeedAudio prompt lint failed: {lint}")

    def test_12_broken_image_guard(self) -> None:
        """Pre-render visual guard rejects scenes referencing missing image paths."""
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "broken-img-proj"
            init_project.init_project(
                proj, title="Broken Img Test", subtitle="", style_key="ink-shadow", audio_path=None, script_path=None
            )
            drama = json.loads((proj / "drama.json").read_text(encoding="utf-8"))
            drama["duration"] = 2.0
            drama["coverImage"] = ""
            drama["scenes"] = [
                {
                    "id": "scene-01",
                    "start": 0.0,
                    "end": 2.0,
                    "background": "../assets/img/does-not-exist.png",
                }
            ]
            (proj / "drama.json").write_text(json.dumps(drama, ensure_ascii=False, indent=2), encoding="utf-8")
            init_project.sync_project(proj)

            with self.assertRaises(RuntimeError) as ctx:
                render_video.render_mp4(
                    project_root=proj,
                    stage_rel="stage/index.html",
                    audio_path=None,
                    output_path=proj / "fail.mp4",
                    duration=2.0,
                    fps=10,
                    width=640,
                    height=360,
                    query="export=1",
                    fade_out=0.0,
                    crf=24,
                    check_visual_guard=True,
                )
            self.assertIn("broken_imgs", str(ctx.exception))
            self.assertIn("does-not-exist.png", str(ctx.exception))

    def test_13_declarative_cinema_engine_zero_js(self) -> None:
        """Zero-JS declarative drama.json (camera shakes, 2 actors + ground shadows, leaves, card insert, flash) passes determinism & renders."""
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "declarative-v2"
            init_project.init_project(
                proj, title="零JS声明式电影测试", subtitle="v2.0", style_key="ink-shadow", audio_path=None, script_path=None
            )
            img_dir = proj / "assets" / "img"
            bg = Image.new("RGB", (960, 540), (74, 58, 44))
            ImageDraw.Draw(bg).ellipse([240, 90, 720, 440], fill=(165, 118, 76))
            bg.save(img_dir / "bg.png")

            actor = Image.new("RGBA", (220, 420), (0, 0, 0, 0))
            ImageDraw.Draw(actor).rectangle([40, 20, 180, 400], fill=(42, 34, 30, 255), outline=(240, 232, 212, 255), width=4)
            actor.save(img_dir / "hero.png")

            card = Image.new("RGB", (480, 320), (225, 210, 182))
            ImageDraw.Draw(card).rectangle([20, 20, 460, 300], outline=(140, 62, 42), width=6)
            card.save(img_dir / "card.png")

            # Do NOT touch stage/scenes.js — purely declarative drama.json!
            drama = json.loads((proj / "drama.json").read_text(encoding="utf-8"))
            drama["duration"] = 2.0
            drama["coverImage"] = "../assets/img/bg.png"
            drama["scenes"] = [
                {
                    "id": "scene-01",
                    "start": 0.0,
                    "end": 2.0,
                    "background": "../assets/img/bg.png",
                    "camera": {
                        "mode": "push-in",
                        "shakes": [{"at": 0.9, "duration": 0.4, "amp": 14}],
                    },
                    "mist": True,
                    "particles": {"type": "leaves", "count": 20, "opacity": 0.8},
                    "actors": [
                        {"id": "a1", "slot": "left", "src": "../assets/img/hero.png", "motion": "breathe", "groundShadow": True},
                        {"id": "a2", "slot": "right", "src": "../assets/img/hero.png", "motion": "walk", "flipX": True, "groundShadow": True},
                    ],
                    "inserts": [
                        {"start": 0.4, "end": 1.3, "src": "../assets/img/card.png", "mode": "card", "position": "center"}
                    ],
                    "flashes": [{"at": 0.9, "duration": 0.25, "color": "#d94b38", "peakOpacity": 0.45}],
                }
            ]
            (proj / "drama.json").write_text(json.dumps(drama, ensure_ascii=False, indent=2), encoding="utf-8")
            init_project.sync_project(proj)

            det = render_video.check_determinism(
                project_root=proj,
                stage_rel="stage/index.html",
                times=[0.3, 1.0, 1.7],
                width=640,
                height=360,
                query="export=1",
            )
            self.assertTrue(det["ok"], f"Declarative v2 determinism failed: {det}")

            out_mp4 = proj / "declarative-v2.mp4"
            res = render_video.render_mp4(
                project_root=proj,
                stage_rel="stage/index.html",
                audio_path=None,
                output_path=out_mp4,
                duration=2.0,
                fps=10,
                width=640,
                height=360,
                query="export=1",
                fade_out=0.0,
                crf=24,
                check_visual_guard=True,
            )
            self.assertTrue(out_mp4.exists())
            self.assertEqual(res["frames"], 20)

    def test_14_staging_audit_catches_placement_traps(self):
        """The audit must fail the four mistakes that render perfectly and still look broken."""
        import importlib

        audit = importlib.import_module("stage_audit")

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "stage").mkdir(parents=True)
            (proj / "assets" / "img").mkdir(parents=True)
            Image.new("RGB", (300, 400), (200, 200, 200)).save(proj / "assets" / "img" / "pose.png")

            drama = {
                "scenes": [
                    {
                        "id": "scene-a",
                        "background": "../assets/img/plate.png",
                        "actors": [
                            {"id": "giant", "src": "../assets/img/pose.png", "maxHeight": 900, "bottom": 120, "x": 1500},
                        ],
                        "inserts": [
                            {"start": 0, "end": 2, "mode": "card", "position": "right", "src": "../assets/img/pose.png"}
                        ],
                    },
                    {
                        "id": "scene-b",
                        "background": "../assets/img/plate.png",
                        "actors": [
                            {"id": "small", "src": "../assets/img/pose.png", "maxHeight": 480, "bottom": 120, "x": 900},
                            {"id": "inside", "src": "../assets/img/pose.png", "maxHeight": 480, "bottom": 120, "x": 905},
                        ],
                    },
                ]
            }
            codes = {i["code"] for i in audit.analyze_staging(drama, proj)}
            self.assertIn("actor_oversized", codes)
            self.assertIn("scale_jump_same_plate", codes)
            self.assertIn("actors_overlap", codes)
            self.assertIn("insert_covers_actor", codes)

            clean = {
                "scenes": [
                    {
                        "id": "scene-a",
                        "background": "../assets/img/plate.png",
                        "actors": [{"id": "ok", "src": "../assets/img/pose.png", "maxHeight": 420, "bottom": 150, "x": 700}],
                    }
                ]
            }
            self.assertEqual(audit.analyze_staging(clean, proj), [])

    def test_15_landmark_measure_matches_human_scale(self):
        """A 2.1 m door spanning 710 px puts a 1.72 m person at ~582 px."""
        import importlib

        audit = importlib.import_module("stage_audit")
        res = audit.measure((640, 300, 880, 1010), object_height_m=2.1, human_height_m=1.72)
        self.assertAlmostEqual(res["maxHeight"], 582, delta=3)
        self.assertEqual(res["bottom"], 1080 - 1010)

    def test_16_preview_gate_blocks_until_approved(self):
        """No render without a preview the user actually saw, and edits invalidate it."""
        import importlib

        gate = importlib.import_module("preview_stage")

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "tools").mkdir(parents=True)
            (proj / "stage").mkdir(parents=True)
            (proj / "drama.json").write_text('{"scenes": []}', encoding="utf-8")
            (proj / "tools" / "timing.json").write_text('{"duration": 1}', encoding="utf-8")
            (proj / "stage" / "drama-data.js").write_text("window.DRAMA_DATA={};", encoding="utf-8")

            ok, reason = gate.check_signoff(proj)
            self.assertFalse(ok)
            self.assertIn("no preview sign-off", reason)

            gate.write_signoff(proj, "reviewed by the user")
            ok, _ = gate.check_signoff(proj)
            self.assertTrue(ok)

            (proj / "drama.json").write_text('{"scenes": [1]}', encoding="utf-8")
            ok, reason = gate.check_signoff(proj)
            self.assertFalse(ok)
            self.assertIn("stale", reason)


if __name__ == "__main__":
    unittest.main(verbosity=2)
