"""Offline smoke test for the notebook pipeline.

Runs with no API key: the fake provider stands in for the model, so this checks
parsing, prompt building, length checks, FILE-marker splitting and (optionally)
a real edge-tts render.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import io
import json
import math
from pathlib import Path
import tempfile
import threading
import time
from typing import List, Tuple
import zipfile

import httpx
import sqlmodel as sq
from sqlmodel import Session, SQLModel, create_engine
import typer

from ...context import ctx
from ...dao import Chapter, ChapterSummary, ChapterTranslation, Narration
from ...services.calculator import estimate
from ...services.coverage import (
    NotTranslated,
    novel_coverage,
    raw_allowed,
    resolve_language,
)
from ...services.jobs.service import _target_language
from ...services.llm import pool as pool_module
from ...services.llm.estimate import pack_groups, summary_tokens, translation_tokens
from ...services.llm.fake import generate as fake_generate
from ...services.llm.gemini import (
    AuthError,
    ChatResult,
    QuotaError,
    endpoint,
    generate as gemini_generate,
    payload_for,
)
from ...services.llm.keys import KeyStore, parse_key_lines
from ...services.llm.ledger import Ledger
from ...services.llm.models import (
    DEFAULT_SUMMARY_MODEL,
    DEFAULT_TRANSLATION_MODEL,
    MODELS,
    require,
    safe_caps,
)
from ...services.llm.prompts import summary_prompt, system_prompt
from ...services.llm.retry import retry_call
from ...services.llm.translate import (
    ChapterTooLarge,
    text_to_html,
    translate_chapter_html,
    translate_text,
)
from ...services.summarizer import (
    SummaryProfile,
    export_summaries,
    split_summaries,
    words_for,
)
from ...services.translators import should_translate


class _FakePool:
    def generate(self, task, system, prompt, **kwargs):
        return fake_generate(task, system, prompt)


def llm_smoke(
    tts: bool = typer.Option(
        False, "--tts", help="Also render a short real MP3/SRT with edge-tts."
    ),
) -> None:
    """Exercise keys, translation, summaries and narration without a key."""
    failures: List[str] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        typer.echo(f"{'PASS' if condition else 'FAIL'}  {name}{(' — ' + detail) if detail else ''}")
        if not condition:
            failures.append(name)

    def skip(name: str, detail: str = "") -> None:
        typer.echo(f"SKIP  {name}{(' — ' + detail) if detail else ''}")

    fake_key = "AQ.Ab8" + "x" * 30
    parsed = parse_key_lines(f"key1={fake_key},project-a\n{fake_key}\nnot-a-key")
    check(
        "key parser",
        len(parsed["added"]) == 1
        and parsed["duplicates"] == 1
        and parsed["invalid"] == 1
        and parsed["retired"] == 0,
    )

    aq_key = "AQ." + "Ab8RN6" + "y" * 30
    other_key = "AQ.Ab8" + "z" * 30
    with tempfile.TemporaryDirectory() as tmp:
        store = KeyStore(Path(tmp) / "keys.json")
        added = store.add_text(f"{aq_key}\n{other_key}\n{aq_key}\nnot-a-key")
        rows = store.raw()
        check(
            "AQ keys + project defaults",
            added["added"] == ["key1", "key2"]
            and added["duplicates"] == 1
            and added["invalid"] == 1
            and [item["project"] for item in rows] == ["p1", "p2"],
            f"projects={[item['project'] for item in rows]}",
        )

        labeled = "AQ.Ab8" + "q" * 30
        store.add_text(f"named={labeled},proj-a")
        last = store.raw()[-1]
        check(
            "explicit project label",
            last["project"] == "proj-a" and last["name"] == "named",
            f"{last['name']}={last['project']}",
        )

    moment = datetime(2026, 12, 2, 7, 30, tzinfo=timezone.utc)
    check(
        "pacific day key",
        pool_module.pacific_today(moment) == "2026-12-01"
        and pool_module.pacific_today(moment.replace(hour=8)) == "2026-12-02",
        pool_module.pacific_today(moment),
    )

    with tempfile.TemporaryDirectory() as tmp:
        engine = create_engine(
            f"sqlite:///{tmp}/ledger.db",
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        SQLModel.metadata.create_all(engine)
        ledger = Ledger(lambda: Session(engine))

        key_a = "AQ.Ab8" + "a" * 30
        key_b = "AQ.Ab8" + "b" * 30
        store = KeyStore(Path(tmp) / "keys.json")
        store.add_text(f"{key_a}\n{key_b}")
        projects = {key_a: "p1", key_b: "p2"}

        def limits_for(task: str) -> pool_module.TaskLimits:
            return pool_module.TaskLimits(
                model="gemini-3.1-flash-lite",
                rpm=4,
                tpm=4000,
                rpd=500,
                max_output_tokens=1000,
                temperature=0.0,
                timeout=30.0,
            )

        stats = {key: {"inflight": 0, "peak": 0, "calls": 0, "times": []} for key in (key_a, key_b)}
        guard = threading.Lock()

        def sender(key, model, system, prompt, *, max_tokens, temperature, timeout):
            with guard:
                info = stats[key]
                info["inflight"] += 1
                info["peak"] = max(info["peak"], info["inflight"])
                info["calls"] += 1
                info["times"].append(time.monotonic())
            time.sleep(0.05)
            with guard:
                stats[key]["inflight"] -= 1
            return ChatResult(
                text="ok",
                model=model,
                prompt_tokens=100,
                completion_tokens=100,
                total_tokens=200,
            )

        failures_in_threads: List[str] = []

        def worker(pool) -> None:
            try:
                for _ in range(2):
                    pool.generate("translate", "sys", "hello world " * 10)
            except Exception as error:
                failures_in_threads.append(f"{type(error).__name__}: {error}")

        previous_window = pool_module._WINDOW
        pool_module._WINDOW = 0.5
        try:
            pool = pool_module.KeyPool(store, limits_for, ledger=ledger, sender=sender)
            threads = [threading.Thread(target=worker, args=(pool,)) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            pool_module._WINDOW = previous_window

        check(
            "parallel dispatch: no failures",
            not failures_in_threads,
            failures_in_threads[0] if failures_in_threads else "",
        )

        def peak_in_window(times: List[float], window: float) -> int:
            return max(
                sum(1 for other in times if start <= other < start + window) for start in times
            )

        # 0.45 s is 90% of the pool's 0.5 s test window: five calls in that span
        # would also be five in 0.5 s, while adjacent windows cannot be merged
        # by the few milliseconds between a reservation and the sender call.
        check(
            "parallel dispatch: RPM cap held",
            all(peak_in_window(info["times"], 0.45) <= 4 for info in stats.values()),
            f"peaks={[peak_in_window(info['times'], 0.45) for info in stats.values()]}",
        )
        check(
            "parallel dispatch: TPM cap held",
            all(info["peak"] <= 3 for info in stats.values()),
            f"in-flight peaks={[info['peak'] for info in stats.values()]}",
        )

        today_rows = ledger.daily_rows(pool_module.pacific_today())
        requests = sum(row.requests for row in today_rows)
        tokens = sum(row.total_tokens for row in today_rows)
        check(
            "ledger matches usageMetadata",
            requests == 16 and tokens == 16 * 200,
            f"{requests} requests / {tokens} tokens",
        )

        restarted = pool_module.KeyPool(store, limits_for, ledger=ledger, sender=sender)
        used = [row["used_today"] for row in restarted.buckets()]
        check(
            "restart keeps RPD",
            sum(used) == 16 and all(value > 0 for value in used),
            f"used_today={used}",
        )

        engine2 = create_engine(
            f"sqlite:///{tmp}/ledger2.db",
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        SQLModel.metadata.create_all(engine2)
        ledger2 = Ledger(lambda: Session(engine2))
        store2 = KeyStore(Path(tmp) / "keys2.json")
        store2.add_text(f"{key_a}\n{key_b}")
        calls: List[str] = []

        def flaky(key, model, system, prompt, *, max_tokens, temperature, timeout):
            calls.append(key)
            if len(calls) == 1:
                raise QuotaError("quota exhausted", retry_after=30)
            return ChatResult(
                text="ok",
                model=model,
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
            )

        pool2 = pool_module.KeyPool(store2, limits_for, ledger=ledger2, sender=flaky)
        retried = pool2.generate("translate", "sys", "hi")
        first = projects.get(calls[0], "")
        cooled = {row["project"]: row["cooldown_seconds"] for row in pool2.buckets()}
        check(
            "429 cools one project and switches",
            len(calls) == 2
            and calls[0] != calls[1]
            and retried.total_tokens == 15
            and cooled.get(first, 0) > 0,
            f"calls={len(calls)} cooled={cooled}",
        )

    class _CountingPool:
        """Records each request; returns a long, valid translation body."""

        def __init__(self) -> None:
            self.calls: List[dict] = []

        def generate(self, task, system, prompt, **kwargs):
            self.calls.append({"prompt": prompt, "reserve": kwargs.get("reserve_tokens")})
            return ChatResult(
                text="word " * 2400,
                model="fake-counting",
                prompt_tokens=10,
                completion_tokens=10,
                total_tokens=20,
            )

    words = ("word " * 2000).strip()
    chapter_html = text_to_html(words)
    pool = _CountingPool()
    atomic = translate_chapter_html(pool, chapter_html, "Chapter 1", serial=1)
    check(
        "chapter atomicity: one request",
        len(pool.calls) == 1
        and atomic["parts"] == 1
        and bool(atomic["text"])
        and pool.calls[0]["prompt"].rstrip().endswith(words[-40:]),
        f"{len(pool.calls)} request(s), {len(atomic['html'])} chars",
    )
    check(
        "chapter atomicity: budget reserved",
        bool(pool.calls[0]["reserve"])
        and pool.calls[0]["reserve"]
        == translation_tokens(words, system_prompt(False), max_output=16000).reserve,
        f"reserved={pool.calls[0]['reserve']}",
    )

    huge = text_to_html("\n\n".join("word " * 2000 for _ in range(30)))
    pool = _CountingPool()
    try:
        translate_chapter_html(pool, huge, "Huge", serial=7)
        too_large = ""
    except ChapterTooLarge as error:
        too_large = str(error)
    check(
        "chapter_too_large fails before any request",
        bool(too_large)
        and not pool.calls
        and "chapter_too_large" in too_large
        and "chapter 7" in too_large,
        too_large[:80],
    )
    pool = _CountingPool()
    split = translate_chapter_html(pool, huge, "Huge", serial=7, allow_oversize_split=True)
    check(
        "oversize split is opt-in and part-counted",
        split["parts"] >= 2
        and len(pool.calls) == split["parts"]
        and bool(split["text"])
        and all(call["reserve"] for call in pool.calls),
        f"parts={split['parts']}, requests={len(pool.calls)}",
    )

    sample = "word " * 3000
    cost = summary_tokens(sample, 1200, 1350, "system", max_output=32000).reserve
    per_group = min(25, 60000 // cost)
    table = {
        count: len(
            pack_groups(
                list(range(count)),
                60000,
                lambda _: cost,
                max_per_group=25,
            )
        )
        for count in (1, 5, 10, 25)
    }
    expected_table = {count: math.ceil(count / per_group) for count in (1, 5, 10, 25)}
    groups_25 = pack_groups(list(range(25)), 60000, lambda _: cost, max_per_group=25)
    maximal = all((len(group) + 1) * cost > 60000 for group in groups_25[:-1] if len(group) < 25)
    check(
        "25 chapters pack to the 60k budget",
        table == expected_table
        and sum(len(group) for group in groups_25) == 25
        and all(len(group) * cost <= 60000 for group in groups_25)
        and maximal,
        f"{cost}/chapter, groups={[len(g) for g in groups_25]}, table={table}",
    )

    class _Translation:
        content_hash = "abc"
        is_available = True

    check(
        "resume predicate",
        should_translate(None, "abc")
        and not should_translate(_Translation(), "abc")
        and should_translate(_Translation(), "changed"),
    )

    attempts: List[int] = []

    def transient():
        attempts.append(1)
        if len(attempts) < 3:
            raise RuntimeError("transient")
        return "ok"

    check(
        "chapter retry: two retries then success",
        retry_call(transient, delays=(0.0, 0.0)) == "ok" and len(attempts) == 3,
        f"attempts={len(attempts)}",
    )
    stops: List[int] = []

    def always_fails():
        stops.append(1)
        raise RuntimeError("still failing")

    try:
        retry_call(always_fails, delays=(0.0, 0.0))
        gave_up = False
    except RuntimeError:
        gave_up = True
    check(
        "chapter retry: gives up after two",
        gave_up and len(stops) == 3,
        f"attempts={len(stops)}",
    )

    texts = [f"chapter {index} " + "word " * 50 for index in range(8)]

    def slow_item(item):
        index, text = item
        time.sleep((8 - index) * 0.005)  # later chapters finish first
        return index, len(text)

    stored = {}
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(slow_item, (index, text)) for index, text in enumerate(texts)]
        for future in as_completed(futures):
            index, size = future.result()
            stored[index] = size
    check(
        "parallel results stored by serial, not completion",
        [stored[index] for index in sorted(stored)] == [len(text) for text in texts],
        f"serials={sorted(stored)}",
    )

    check(
        "model catalog",
        set(MODELS) == {"gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"}
        and safe_caps(require("gemini-3.8-flash")) == {"rpm": 3, "tpm": 225000, "rpd": 20}
        and safe_caps(require(DEFAULT_TRANSLATION_MODEL)) == {"rpm": 11, "tpm": 225000, "rpd": 500}
        and DEFAULT_SUMMARY_MODEL == "gemini-3.5-flash-lite",
    )

    body = payload_for("gemini-3.1-flash-lite", "system", "hello", max_tokens=64)
    check(
        "native transport payload",
        endpoint("gemini-3.1-flash-lite").endswith("/models/gemini-3.1-flash-lite:generateContent")
        and body["systemInstruction"]["parts"][0]["text"] == "system"
        and body["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0},
    )

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}],
                "usageMetadata": {
                    "promptTokenCount": 12,
                    "candidatesTokenCount": 3,
                    "thoughtsTokenCount": 0,
                    "totalTokenCount": 15,
                },
            },
        )

    result = gemini_generate(
        "AQ.test-key",
        "gemini-3.1-flash-lite",
        "sys",
        "hi",
        max_tokens=8,
        transport=httpx.MockTransport(handler),
    )
    check(
        "native transport request",
        seen["url"].endswith("/models/gemini-3.1-flash-lite:generateContent")
        and seen["key"] == "AQ.test-key"
        and not seen["auth"]
        and result.text == "OK"
        and result.total_tokens == 15,
        f"{seen['url'].split('/')[-1]} key-header={bool(seen['key'])} auth-header={bool(seen['auth'])}",
    )

    def denied(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": 400,
                    "message": "API key not valid. Please pass a valid API key.",
                    "status": "INVALID_ARGUMENT",
                }
            },
        )

    try:
        gemini_generate(
            "AIza-bad",
            "gemini-3.1-flash-lite",
            "",
            "hi",
            transport=httpx.MockTransport(denied),
        )
        auth_rejected = False
    except AuthError:
        auth_rejected = True
    check("invalid key classified", auth_rejected)

    source = (
        "\u8d75\u8fb0\u770b\u7740\u773c\u524d\u7684\u5c11\u5973\u3002"
        "\u201c\u4f60\u4e0d\u6015\u5417\uff1f\u201d\u4ed6\u95ee\u9053\u3002\n\n"
        "\u5973\u5b69\u70b9\u4e86\u70b9\u5934\uff0c\u559d\u4e86\u4e00\u53e3\u5976\u8336\u3002"
    )
    translated = translate_text(_FakePool(), source, "Chapter 1: Test")
    check(
        "translation output",
        bool(translated["text"].strip()) and translated["title_en"] is not None,
        f"{len(translated['text'])} chars, title={translated['title_en']!r}",
    )

    profile = SummaryProfile(name="detailed", min_pct=40, max_pct=45)
    low, high = words_for(1000, profile)
    check("summary word band", (low, high) == (400, 450), f"{low}-{high}")

    chapters: List[Tuple[str, str, str, int, int]] = [
        ("chapter_0001.txt", "Chapter 1: Test", "word " * 400, *words_for(400, profile)),
        ("chapter_0002.txt", "Chapter 2: Test", "word " * 200, *words_for(200, profile)),
    ]
    raw = fake_generate("summary", "", summary_prompt(chapters)).text
    split = split_summaries(raw, [item[0] for item in chapters])
    check("summary splitting", len(split) == 2, f"{len(split)} of 2 files")

    from ...services.narration import chunk_text, clean_text, split_segments

    text = clean_text(
        "Chapter 1. Test.\n\n" + "The hall was quiet. " * 80 + "\n\n[System: welcome]"
    )
    segments = split_segments(text, "en-US-JennyNeural")
    chunks = chunk_text(clean_text(text), 700)
    check("narration planning", len(segments) >= 1 and len(chunks) >= 1, f"{len(chunks)} chunks")

    # ------------------------------------------------------------------ B9
    chinese = (
        "\u8d75\u8fb0\u770b\u7740\u773c\u524d\u7684\u5c11\u5973\u3002"
        "\u201c\u4f60\u4e0d\u6015\u5417\uff1f\u201d\u4ed6\u95ee\u9053\u3002"
    )
    check(
        "target language defaults to en",
        resolve_language(None) == "en"
        and resolve_language("") == "en"
        and resolve_language("DE") == "de",
        f"{resolve_language(None)} / {resolve_language('de')}",
    )
    check(
        "source path follows target, not novel language",
        raw_allowed("en", "en", "word " * 50)
        and raw_allowed("", "en", "word " * 50)
        and not raw_allowed("zh", "en", chinese)
        and not raw_allowed("", "en", chinese),
    )
    refusal = NotTranslated(7, "en", missing=3)
    check(
        "not_translated names the missing count",
        "not_translated" in str(refusal)
        and "3 chapters" in str(refusal)
        and "chapter 7" in str(NotTranslated(7, "en")),
        str(refusal),
    )
    check(
        "job target defaults from config",
        _target_language(None) == ctx.config.translator.target_language
        and ctx.config.translator.target_language == "en",
        _target_language(None),
    )

    page = ctx.novels.list(limit=100)
    novel = next(
        (item for item in page.items if (item.language or "").lower().startswith("en")),
        page.items[0] if page.items else None,
    )
    if novel is None:
        skip("coverage totals", "no novel in the data home")
        skip("summary export zip", "no novel in the data home")
    else:
        coverage = novel_coverage(novel.id, "en", ["detailed", "brief"])
        with ctx.db.session() as sess:
            chapters_total = sess.exec(
                sq.select(sq.func.count()).select_from(Chapter).where(Chapter.novel_id == novel.id)
            ).one()
            translation_rows = sess.exec(
                sq.select(ChapterTranslation).where(
                    ChapterTranslation.novel_id == novel.id,
                    ChapterTranslation.language == "en",
                )
            ).all()
            summary_rows = sess.exec(
                sq.select(ChapterSummary).where(
                    ChapterSummary.novel_id == novel.id,
                    ChapterSummary.language == "en",
                    ChapterSummary.profile == "detailed",
                )
            ).all()
            narration_rows = sess.exec(
                sq.select(Narration).where(
                    Narration.novel_id == novel.id,
                    Narration.language == "en",
                    Narration.source == "full",
                )
            ).all()

        translated_total = sum(1 for row in translation_rows if row.is_available)
        summary_total = sum(1 for row in summary_rows if row.is_available)
        narrated_total = 0
        for row in narration_rows:
            if not row.audio_artifact_id:
                continue
            try:
                ctx.artifacts.get(row.audio_artifact_id)
                narrated_total += 1
            except Exception:
                pass
        totals = coverage["totals"]
        check(
            "coverage counts match the DB",
            totals["chapters"] == chapters_total
            and totals["translated"] == translated_total
            and totals["summarized"].get("detailed", 0) == summary_total
            and totals["narrated"].get("full", 0) == narrated_total
            and totals["missing"] == chapters_total - totals["ready"],
            f"{totals['chapters']} chapters, {totals['translated']} translated, "
            f"{summary_total} detailed, {narrated_total} full audio",
        )
        if (novel.language or "").lower().startswith("en"):
            check(
                "en novel summarizes raw text",
                coverage["language"] == "en"
                and totals["ready"] == chapters_total
                and totals["missing"] == 0,
                f"ready={totals['ready']}/{chapters_total}",
            )
        else:
            skip("en novel summarizes raw text", f"first novel is {novel.language}")

        profiles = [name for name in coverage["profiles"] if totals["summarized"].get(name)]
        if not profiles:
            skip("summary export zip", "no stored summaries")
        else:
            data, filename, count = export_summaries(novel.id, profiles[0], "en")
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = archive.namelist()
                bodies = [archive.read(name).decode("utf-8") for name in names]
            listed = ctx.summarizer.list_page(
                novel_id=novel.id,
                profile=profiles[0],
                language="en",
                limit=5,
            )
            check(
                "summaries list and export zip",
                count > 0
                and len(names) == count
                and all(body.strip() for body in bodies)
                and filename.endswith(".zip")
                and listed["total"] >= len(listed["items"])
                and listed["items"][0]["profile"] == profiles[0],
                f"{count} files in {filename}, list total={listed['total']}",
            )

        picked = [item for item in coverage["chapters"] if item["ready"]][:10]
        profile_name = profiles[0] if profiles else "detailed"
        if len(picked) < 5:
            skip("calculator matches plan_groups", "fewer than 5 ready chapters")
        else:
            ids = [item["id"] for item in picked]
            serials = [item["serial"] for item in picked]
            planned = ctx.summarizer.plan_groups(
                ids,
                profile_name,
                "en",
                max_per_group=25,
                budget=ctx.config.translator.request_token_budget,
            )
            priced = estimate(
                novel.id,
                serials,
                operation="summary",
                profile=profile_name,
                chapters_per_request=25,
                target_language="en",
            )
            direct = estimate(
                novel.id,
                serials,
                operation="translate",
                target_language="en",
            )
            check(
                "calculator matches plan_groups",
                priced["chapters"] == len(ids)
                and priced["requests"] == len(planned)
                and priced["groups"] == [len(group) for group in planned]
                and priced["chapters_per_request"] == max(len(group) for group in planned)
                and direct["requests"] == len(serials)
                and direct["chapters_per_request"] == 1,
                f"summary groups={priced['groups']} vs {[len(g) for g in planned]}, "
                f"translate requests={direct['requests']}",
            )

    if tts:
        try:
            result = ctx.narrator.render(
                "Chapter 1. This is a narration smoke test.",
                voice="en-US-AndrewNeural",
                system_voice="",
            )
            check(
                "edge-tts render",
                len(result.mp3) > 1000 and "-->" in result.srt,
                f"{len(result.mp3)} bytes, {result.cues} cues",
            )
        except Exception as error:
            typer.echo(f"FAIL  edge-tts render — {type(error).__name__}: {error}")
            failures.append("edge-tts render")

    if failures:
        typer.echo(f"\n{len(failures)} check(s) failed: {', '.join(failures)}")
        raise typer.Exit(code=1)
    typer.echo("\nAll checks passed.")
