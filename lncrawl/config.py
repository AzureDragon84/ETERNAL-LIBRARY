from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from functools import cached_property
import json
import logging
import os
from pathlib import Path
from threading import RLock
from typing import Annotated, Any, Callable, Dict, List, Optional, Tuple, Type, TypeVar, cast
from urllib.parse import urlsplit
import uuid

import dotenv
import typer

from .utils import proxy_tools
from .utils.proxy_tools import ProxyExit

T = TypeVar("T")

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).parent.absolute()
APP_DIR = Path(
    os.getenv("LNCRAWL_DATA_PATH")
    or typer.get_app_dir(
        "LNCrawl",
        force_posix=True,
        roaming=True,
    )
).absolute()
DEFAULT_CONFIG_FILE = APP_DIR / "config.json"


class Sensitive:
    """Use with `typing.Annotated` on config property return types.

    Properties marked this way are listed in the admin API with `sensitive=True`.
    """


class Hidden:
    """Use with `typing.Annotated` on config property return types.

    Properties marked this way are left out of the admin settings list. Used for values
    the generic widgets cannot edit — anything structured — and for deprecated or
    development-only settings that should not be changed from the dashboard.
    """


# Summary length bands, as a percent of the source chapter's word count. The notebook's
# detailed band, plus the shorter band it recommends; both are editable from the dashboard.
_DEFAULT_SUMMARY_PROFILES = [
    {"name": "detailed", "min_pct": 40, "max_pct": 45, "min_words": 120, "max_words": 4000},
    {"name": "brief", "min_pct": 25, "max_pct": 30, "min_words": 120, "max_words": 4000},
]


# ------------------------------------------------------------------ #
#                            Utilitites                              #
# ------------------------------------------------------------------ #
def _serialize(obj: object) -> Any:
    if isinstance(obj, (str, int, float, bool, type(None))):
        return obj
    if isinstance(obj, (list, tuple, set)):
        return [_serialize(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    return str(obj)  # fallback for unknown types


def _deserialize(val: Any, typ: Type[T]) -> T:
    if val is None:
        return cast(T, None)
    if typ in (str, int, float, bool):
        return typ(val)  # type: ignore
    if typ == Decimal:
        return cast(T, Decimal(val))
    if typ == datetime:
        return cast(T, datetime.fromisoformat(val))
    if typ in (list, tuple, set):
        seq = json.loads(val) if isinstance(val, str) else val
        return cast(T, typ(seq))  # type: ignore
    if typ is dict:
        return cast(T, json.loads(val) if isinstance(val, str) else val)
    return cast(T, val)


def _traverse(obj: object) -> None:
    for name in dir(obj):
        if name.startswith("_"):
            continue
        attr = getattr(type(obj), name, None)
        if isinstance(attr, property) and attr.fset:
            value = getattr(obj, name)
            setattr(obj, name, value)
        elif isinstance(attr, cached_property):
            value = getattr(obj, name)
            if isinstance(value, _Section):
                _traverse(value)


def _merge(target: dict, source: dict) -> None:
    """Merge source into target, overriding existing values."""
    for key, value in source.items():
        if isinstance(target.get(key), dict) and isinstance(value, dict):
            _merge(target[key], value)
        else:
            target[key] = value


_N = TypeVar("_N", int, float)


def _at_least(name: str, value: _N, minimum: _N) -> _N:
    """Reject a number below *minimum* at the setter.

    The admin UI renders a plain number field from the return annotation, so nothing
    upstream stops a zero or a negative arriving. These values reach the scraper's own
    validation, which raises while a crawler is being constructed — after the setting
    is already saved, and for every source at once.
    """
    if value is None or value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return value


def _one_of(name: str, value: str, allowed: Tuple[str, ...]) -> str:
    """Reject a string outside *allowed* at the setter.

    Same reason as `_at_least`: the admin UI renders a free text field from a `str`
    annotation, so a typo is only caught wherever the value is finally read.
    """
    chosen = (value or "").strip().lower()
    if chosen not in allowed:
        raise ValueError(f"{name} must be one of: {', '.join(allowed)}")
    return chosen


def _source_domain(value: object) -> str:
    """One key for a source: lower case, no scheme, no `www.`, no path."""
    text = str(value or "").strip().lower()
    if not text:
        raise ValueError("source domain is required")
    if "://" not in text:
        text = f"//{text}"
    host = urlsplit(text).hostname or ""
    if host.startswith("www."):
        host = host[4:]
    if not host:
        raise ValueError(f"invalid source domain: {value!r}")
    return host


def _rate_limit(name: object, value: Any) -> float:
    """A requests-per-second value the scraper can use."""
    try:
        rps = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"rate limit for {name!r} must be a number") from None
    if not 0.1 <= rps <= 50:
        raise ValueError(f"rate limit for {name!r} must be between 0.1 and 50")
    return rps


def _update(target: dict, source: dict) -> dict:
    """Update target with source, returning deprecated values."""
    deprecated = {}
    for key, value in source.items():
        if key in target:
            if isinstance(target[key], dict) and isinstance(value, dict):
                inner = _update(target[key], value)
                if inner:
                    deprecated[key] = inner
            elif type(value) is type(target[key]):
                target[key] = value
            else:
                deprecated[key] = value
        else:
            deprecated[key] = value
    return deprecated


# ------------------------------------------------------------------ #
#                             Root Config                            #
# ------------------------------------------------------------------ #
class Config(object):
    def __init__(self) -> None:
        dotenv.load_dotenv()
        self.config_file: Path | None = None
        self._lock = RLock()
        self._data: dict[str, Any] = {}
        _traverse(self)
        # Section dictionaries are mutable; a shallow copy would let values loaded from a
        # config file leak into the defaults used by the next load.
        self._defaults = deepcopy(self._data)

    @cached_property
    def app(self):
        """Application Settings."""
        return AppConfig(self)

    @cached_property
    def db(self):
        """Database Settings."""
        return DatabaseConfig(self)

    @cached_property
    def crawler(self):
        """Crawler Settings."""
        return CrawlerConfig(self)

    @cached_property
    def server(self):
        """Server Settings."""
        return ServerConfig(self)

    @cached_property
    def mail(self):
        """Mail Settings."""
        return MailConfig(self)

    @cached_property
    def translator(self):
        """Translator Settings."""
        return TranslatorConfig(self)

    # -------------------------------------------------------------- #

    def load(self, file: Path | None = None) -> None:
        """
        Loads configurations from given file, env var or default config.

        - Loads from param `file` if provided
        - Loads from `LNCRAWL_CONFIG` env var if available
        - Loads from default config file otherwise
        """
        env_file = os.getenv("LNCRAWL_CONFIG")
        if not file and env_file:
            file = Path(env_file)

        file = file or DEFAULT_CONFIG_FILE
        if file == self.config_file:
            return

        if file.is_file():
            try:
                source = json.loads(file.read_text(encoding="utf-8"))
                assert isinstance(source, dict)

                self.config_file = None
                self._data = deepcopy(self._defaults)
                old_deprecated = source.pop("__deprecated__", {})

                # `source_rate_limits` is a free-form map. Seed it before `_update`
                # so its keys are known; otherwise every override is deprecated.
                crawler_source = source.get("crawler")
                if isinstance(crawler_source, dict):
                    source_limits = crawler_source.get("source_rate_limits")
                    if isinstance(source_limits, dict):
                        self._data.setdefault("crawler", {})["source_rate_limits"] = source_limits

                # `pipeline.censor` moved into the translator section when the two
                # admin tabs were merged; an explicit translator.censor wins. The
                # other pipeline knobs were only read by scripts that no longer
                # exist, so the whole section is dropped.
                legacy = source.pop("pipeline", None)
                if isinstance(legacy, dict) and "censor" in legacy:
                    source.setdefault("translator", {}).setdefault("censor", legacy["censor"])

                new_deprecated = _update(self._data, source)
                _merge(new_deprecated, old_deprecated)

                if new_deprecated:
                    self._data["__deprecated__"] = new_deprecated
            except Exception:
                logger.error(f"Failed to load config file: {file}", exc_info=True)
                return

        self.config_file = file
        logger.info(f"Config file: {file}")

        self.save()

    def save(self) -> None:
        if not self.config_file:
            return
        with self._lock:
            self.config_file.parent.mkdir(parents=True, exist_ok=True)
            # A per-process random suffix avoids two saves racing on the same temporary
            # file (thread_time_ns() modulo 1000 can repeat across threads).
            tmp = self.config_file.with_name(f"{self.config_file.name}.{uuid.uuid4().hex}.tmp")
            content = json.dumps(self._data, indent=2, ensure_ascii=False)
            try:
                tmp.write_text(content, encoding="utf-8")
                # The root config holds the admin password and API tokens. Set
                # the mode before the atomic replace so the secret is never
                # exposed through a default-umask temp file.
                os.chmod(tmp, 0o600)
                os.replace(tmp, self.config_file)
            finally:
                tmp.unlink(missing_ok=True)

    # -------------------------------------------------------------- #

    def get(self, section: str, key: str, default: T | Callable[[], T] | None = None) -> Any:
        sub: dict = self._data.setdefault(section, {})
        if key not in sub:
            if callable(default):
                sub[key] = default()
            elif default is not None:
                sub[key] = default
            else:
                raise ValueError(f"{section}.{key} is not set")
        return _deserialize(sub[key], type(sub[key]))

    def set(self, section: str, key: str, value: Any) -> None:
        with self._lock:
            sub: dict = self._data.setdefault(section, {})
            if sub.get(key) is not None:
                value = _deserialize(value, type(sub[key]))
            sub[key] = _serialize(value)
            self.save()


# ------------------------------------------------------------------ #
#                            Section Base                            #
# ------------------------------------------------------------------ #
class _Section(object):
    section: str

    def __init__(self, parent: Config) -> None:
        self.root = parent
        if not self.section:
            raise ValueError(f"section is not defined for {self}")

    def _get(self, key: str, default: T | Callable[[], Any]) -> T:
        return self.root.get(self.section, key, default)

    def _set(self, key: str, value: Any) -> None:
        self.root.set(self.section, key, value)


# ------------------------------------------------------------------ #
#                             App Section                            #
# ------------------------------------------------------------------ #
class AppConfig(_Section):
    section = "app"
    name = "Eternal Library"

    @cached_property
    def version(self) -> str:
        return (ROOT_DIR / "VERSION").read_text(encoding="utf8").strip()

    @cached_property
    def app_dir(self) -> Path:
        return APP_DIR

    @property
    def openai_key(self) -> Annotated[str, Sensitive, Hidden]:
        """OpenAI API Key.

        Your key for OpenAI or compatible APIs. Leave empty if you do not use those features.
        """
        return self._get("openai_api_key", "")

    @openai_key.setter
    def openai_key(self, v: str) -> None:
        self._set("openai_api_key", v)

    @property
    def admin_email(self) -> str:
        """Admin Email.

        Sign-in email for the built-in administrator account (for example in the web interface).
        The default is `"admin"`.
        """
        return self._get("admin_email", "admin")

    @admin_email.setter
    def admin_email(self, v: str) -> None:
        self._set("admin_email", v)

    @property
    def admin_password(self) -> Annotated[str, Sensitive]:
        """Admin Password.

        Password for the built-in administrator. Defaults to `"admin"`; choose a strong password
        on any shared or public setup.
        """
        return self._get("admin_password", "admin")

    @admin_password.setter
    def admin_password(self, v: str) -> None:
        self._set("admin_password", v)


# ------------------------------------------------------------------ #
#                         Translator Section                         #
# ------------------------------------------------------------------ #
class TranslatorConfig(_Section):
    section = "translator"

    @property
    def enabled(self) -> bool:
        """Enable Translation.

        Master switch for the whole translation feature. When off, translation jobs cannot be
        started and the reader serves original content only; the dashboard stays available so
        keys can still be managed. Enabled by default.
        """
        return self._get("enabled", True)

    @enabled.setter
    def enabled(self, v: bool) -> None:
        self._set("enabled", bool(v))

    @property
    def provider(self) -> Annotated[str, Hidden]:
        """Provider.

        `gemini` calls the native Gemini `generateContent` endpoint with the keys stored in
        the app data directory. `fake` is a deterministic offline backend for testing the
        pipeline without a key; never use it for real translation. Default is `gemini`.
        """
        return self._get("provider", "gemini")

    @provider.setter
    def provider(self, v: str) -> None:
        self._set("provider", _one_of("provider", v, ("gemini", "fake")))

    @property
    def model(self) -> str:
        """Translation Model.

        Model used for translation. The catalog (`gemini-3.8-flash`,
        `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`) provides its RPM/TPM/RPD caps.
        Default is `gemini-3.5-flash-lite`.
        """
        return str(self._get("model", "gemini-3.5-flash-lite"))

    @model.setter
    def model(self, v: str) -> None:
        if not str(v).strip():
            raise ValueError("model cannot be empty")
        self._set("model", str(v).strip())

    @property
    def llm_workers(self) -> int:
        """LLM Workers.

        How many model requests may run at once. One API project serves one request at a
        time, so the useful maximum is the number of projects you added. With 12 keys in 12
        projects, `4` means 4/12 and `12` means 12/12. It sets the glossary batch width, the
        summary batch width and the number of translation jobs that run together.
        Default is `4`.
        """
        return int(self._get("llm_workers", 4))

    @llm_workers.setter
    def llm_workers(self, v: int) -> None:
        self._set("llm_workers", max(1, min(64, int(v))))

    @property
    def summary_model(self) -> str:
        """Summary Model.

        Model used for chapter summaries. Its caps come from the same catalog and are
        tracked against its own model bucket. Default is `gemini-3.5-flash-lite`.
        """
        return str(self._get("summary_model", "gemini-3.5-flash-lite"))

    @summary_model.setter
    def summary_model(self, v: str) -> None:
        if not str(v).strip():
            raise ValueError("summary model cannot be empty")
        self._set("summary_model", str(v).strip())

    @property
    def summary_source(self) -> str:
        """Summary Source.

        Which text a summary reads: `translation` uses the target-language
        translation and refuses untranslated chapters; `auto` uses the
        translation when it exists and the original text otherwise; `source`
        always uses the original text. Default is `translation`.
        """
        return str(self._get("summary_source", "translation")).strip().lower()

    @summary_source.setter
    def summary_source(self, v: str) -> None:
        self._set(
            "summary_source",
            _one_of("summary_source", str(v), ("translation", "source", "auto")),
        )

    @property
    def censor(self) -> bool:
        """Soften Explicit Content.

        When on, translation renders explicit sexual content and extreme gore in
        non-graphic language while keeping the plot intact. Off by default.
        """
        return bool(self._get("censor", False))

    @censor.setter
    def censor(self, v: bool) -> None:
        self._set("censor", bool(v))

    @property
    def request_timeout(self) -> int:
        """LLM Request Timeout (seconds).

        Maximum time to wait for one request. Chapter translation can take minutes on slow
        models, so keep this high, but a hung provider connection must not leave a job
        at 0% for a quarter of an hour. Default is 300 (5 minutes).
        """
        return int(self._get("request_timeout", 300))

    @request_timeout.setter
    def request_timeout(self, v: int) -> None:
        self._set("request_timeout", int(v))

    @property
    def rpm(self) -> int:
        """Translation Requests Per Minute.

        Per GCP project, shared by all keys in that project. `0` uses the selected
        model's RPM from the catalog, scaled by `quota_rpm_factor`. Default is 0.
        """
        return int(self._get("rpm", 0))

    @rpm.setter
    def rpm(self, v: int) -> None:
        self._set("rpm", _at_least("rpm", int(v), 0))

    @property
    def tpm(self) -> int:
        """Translation Tokens Per Minute.

        Per GCP project, counting prompt and output tokens; never pooled across projects.
        `0` uses the model catalog value × `quota_tpm_factor`. Default is 0.
        """
        return int(self._get("tpm", 0))

    @tpm.setter
    def tpm(self, v: int) -> None:
        self._set("tpm", _at_least("tpm", int(v), 0))

    @property
    def rpd(self) -> int:
        """Translation Requests Per Day.

        Per GCP project, resetting at midnight Pacific like the notebook. `0` uses the
        model catalog value × `quota_rpd_factor`. Default is 0.
        """
        return int(self._get("rpd", 0))

    @rpd.setter
    def rpd(self, v: int) -> None:
        self._set("rpd", _at_least("rpd", int(v), 0))

    @property
    def summary_rpm(self) -> int:
        """Summary Requests Per Minute.

        The summary model's own bucket, separate from translation. `0` uses the catalog
        value × `quota_rpm_factor`. Default is 0.
        """
        return int(self._get("summary_rpm", 0))

    @summary_rpm.setter
    def summary_rpm(self, v: int) -> None:
        self._set("summary_rpm", _at_least("summary_rpm", int(v), 0))

    @property
    def summary_tpm(self) -> int:
        """Summary Tokens Per Minute.

        `0` uses the summary model's catalog value × `quota_tpm_factor`. Default is 0.
        """
        return int(self._get("summary_tpm", 0))

    @summary_tpm.setter
    def summary_tpm(self, v: int) -> None:
        self._set("summary_tpm", _at_least("summary_tpm", int(v), 0))

    @property
    def summary_rpd(self) -> int:
        """Summary Requests Per Day.

        `0` uses the summary model's catalog value × `quota_rpd_factor`. Default is 0.
        """
        return int(self._get("summary_rpd", 0))

    @summary_rpd.setter
    def summary_rpd(self, v: int) -> None:
        self._set("summary_rpd", _at_least("summary_rpd", int(v), 0))

    @property
    def quota_rpm_factor(self) -> float:
        """Safe RPM Fraction.

        Fraction of the model's published RPM the pool may use. Gemini starts rejecting at
        the raw limit, so the default is 0.75 (15 → 11, 5 → 3). Applied per project.
        """
        return float(self._get("quota_rpm_factor", 0.75))

    @quota_rpm_factor.setter
    def quota_rpm_factor(self, v: float) -> None:
        self._set("quota_rpm_factor", min(1.0, _at_least("quota_rpm_factor", float(v), 0.1)))

    @property
    def quota_tpm_factor(self) -> float:
        """Safe TPM Fraction.

        Fraction of the model's per-project TPM the pool may reserve. Default is 0.9
        (250k → 225k). This is per project: TPM is never pooled across projects.
        """
        return float(self._get("quota_tpm_factor", 0.9))

    @quota_tpm_factor.setter
    def quota_tpm_factor(self, v: float) -> None:
        self._set("quota_tpm_factor", min(1.0, _at_least("quota_tpm_factor", float(v), 0.1)))

    @property
    def quota_rpd_factor(self) -> float:
        """Safe RPD Fraction.

        Fraction of the model's daily request cap the pool may use. Default is 1.0; lower
        it to keep headroom for retries.
        """
        return float(self._get("quota_rpd_factor", 1.0))

    @quota_rpd_factor.setter
    def quota_rpd_factor(self, v: float) -> None:
        self._set("quota_rpd_factor", min(1.0, _at_least("quota_rpd_factor", float(v), 0.1)))

    @property
    def max_output_tokens(self) -> int:
        """Translation Output Tokens.

        Cap per request for translation. Default is 16000, like the notebook.
        """
        return int(self._get("max_output_tokens", 16000))

    @max_output_tokens.setter
    def max_output_tokens(self, v: int) -> None:
        self._set("max_output_tokens", _at_least("max_output_tokens", int(v), 256))

    @property
    def summary_max_output_tokens(self) -> int:
        """Summary Output Tokens.

        Cap per summary request. A request can hold several chapters, so this is large.
        Default is 32000, from the summarizer notebook.
        """
        return int(self._get("summary_max_output_tokens", 32000))

    @summary_max_output_tokens.setter
    def summary_max_output_tokens(self, v: int) -> None:
        self._set("summary_max_output_tokens", _at_least("summary_max_output_tokens", int(v), 256))

    @property
    def temperature(self) -> float:
        """Temperature.

        Sampling temperature for translation and summaries. Default is 0.3.
        """
        return float(self._get("temperature", 0.3))

    @temperature.setter
    def temperature(self, v: float) -> None:
        self._set("temperature", float(v))

    @property
    def request_token_budget(self) -> int:
        """Request Token Budget.

        Reserved tokens one model request may book. Summary groups are packed to it; a
        chapter that alone exceeds it fails as `chapter_too_large` unless its job opts into
        `allow_oversize_split`. Default is 60000.
        """
        return int(self._get("request_token_budget", 60000))

    @request_token_budget.setter
    def request_token_budget(self, v: int) -> None:
        self._set("request_token_budget", _at_least("request_token_budget", int(v), 1000))

    @property
    def target_language(self) -> Annotated[str, Hidden]:
        """Target Language.

        Language summaries and narration read and produce. It is independent of the
        novel's own language: a Chinese novel without an English translation is refused
        with `not_translated` instead of being summarized in Chinese. Default is `en`.
        """
        return str(self._get("target_language", "en")).strip().lower() or "en"

    @target_language.setter
    def target_language(self, v: str) -> None:
        value = str(v).strip().lower()
        if not value:
            raise ValueError("target_language cannot be empty")
        self._set("target_language", value)

    @property
    def chunk_chars(self) -> Annotated[int, Hidden]:
        """Translation Chunk Size (deprecated).

        Translation no longer chunks by characters: one chapter is one request. This value
        is kept only so older config files keep loading.
        """
        return int(self._get("chunk_chars", 6000))

    @chunk_chars.setter
    def chunk_chars(self, v: int) -> None:
        self._set("chunk_chars", _at_least("chunk_chars", int(v), 800))

    @property
    def min_len_ratio(self) -> float:
        """Minimum Output Ratio.

        A translation shorter than this many English characters per source CJK character is
        treated as truncated and retried. Default is 1.2, like the notebook.
        """
        return float(self._get("min_len_ratio", 1.2))

    @min_len_ratio.setter
    def min_len_ratio(self, v: float) -> None:
        self._set("min_len_ratio", _at_least("min_len_ratio", float(v), 0.1))

    @property
    def summary_chapters_per_request(self) -> int:
        """Summary Chapters Per Request.

        Default group size for a summary request. Lower it when the model drops chapters or
        the output gets truncated. Default is 25, like the notebook.
        """
        return int(self._get("summary_chapters_per_request", 25))

    @summary_chapters_per_request.setter
    def summary_chapters_per_request(self, v: int) -> None:
        self._set(
            "summary_chapters_per_request", _at_least("summary_chapters_per_request", int(v), 1)
        )

    @property
    def summary_max_chars_per_request(self) -> Annotated[int, Hidden]:
        """Summary Request Size Cap (deprecated).

        Replaced by `request_token_budget`: summary groups are packed by reserved tokens, not
        characters. Kept only so older config files keep loading.
        """
        return int(self._get("summary_max_chars_per_request", 350000))

    @summary_max_chars_per_request.setter
    def summary_max_chars_per_request(self, v: int) -> None:
        self._set(
            "summary_max_chars_per_request",
            _at_least("summary_max_chars_per_request", int(v), 1000),
        )

    @property
    def summary_profiles(self) -> Annotated[List[dict], Hidden]:
        """Summary Profiles.

        Named length bands, as a percent of the source chapter's word count. Each profile gets
        its own summary row and its own audio. Edited from the translator dashboard.
        """
        return self._get("summary_profiles", lambda: list(_DEFAULT_SUMMARY_PROFILES))

    @summary_profiles.setter
    def summary_profiles(self, v: Any) -> None:
        profiles = []
        for item in v or []:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            profiles.append(
                {
                    "name": name,
                    "min_pct": int(item.get("min_pct", 40)),
                    "max_pct": int(item.get("max_pct", 45)),
                    "min_words": int(item.get("min_words", 120)),
                    "max_words": int(item.get("max_words", 4000)),
                }
            )
        self._set("summary_profiles", profiles or list(_DEFAULT_SUMMARY_PROFILES))

    @property
    def narration_voice(self) -> str:
        """Narrator Voice.

        Edge TTS voice for narration. Default is `en-US-AndrewNeural`.
        """
        return str(self._get("narration_voice", "en-US-AndrewNeural"))

    @narration_voice.setter
    def narration_voice(self, v: str) -> None:
        self._set("narration_voice", str(v).strip())

    @property
    def narration_system_voice(self) -> str:
        """System Message Voice.

        Voice for [bracketed] system messages; empty means the narrator reads them too.
        Default is `en-US-JennyNeural`.
        """
        return str(self._get("narration_system_voice", "en-US-JennyNeural"))

    @narration_system_voice.setter
    def narration_system_voice(self, v: str) -> None:
        self._set("narration_system_voice", str(v).strip())

    @property
    def narration_rate(self) -> str:
        """Narration Rate.

        Edge TTS rate adjustment for the narrator. Default is `+0%`.
        """
        return str(self._get("narration_rate", "+0%"))

    @narration_rate.setter
    def narration_rate(self, v: str) -> None:
        self._set("narration_rate", str(v).strip() or "+0%")

    @property
    def narration_pitch(self) -> str:
        """Narration Pitch.

        Edge TTS pitch adjustment. Default is `+0Hz`.
        """
        return str(self._get("narration_pitch", "+0Hz"))

    @narration_pitch.setter
    def narration_pitch(self, v: str) -> None:
        self._set("narration_pitch", str(v).strip() or "+0Hz")

    @property
    def narration_chunk_chars(self) -> int:
        """Narration Chunk Size.

        Characters per TTS request, roughly 45–50 seconds of speech. Default is 700.
        """
        return int(self._get("narration_chunk_chars", 700))

    @narration_chunk_chars.setter
    def narration_chunk_chars(self, v: int) -> None:
        self._set("narration_chunk_chars", _at_least("narration_chunk_chars", int(v), 150))

    @property
    def narration_concurrency(self) -> int:
        """Narration Concurrency.

        Parallel TTS requests per chapter. Lower it when the service starts refusing.
        Default is 10.
        """
        return int(self._get("narration_concurrency", 10))

    @narration_concurrency.setter
    def narration_concurrency(self, v: int) -> None:
        self._set("narration_concurrency", _at_least("narration_concurrency", int(v), 1))

    @property
    def srt_max_chars(self) -> int:
        """Subtitle Characters.

        Maximum characters per subtitle cue. Default is 80 (use ~40 for vertical video).
        """
        return int(self._get("srt_max_chars", 80))

    @srt_max_chars.setter
    def srt_max_chars(self, v: int) -> None:
        self._set("srt_max_chars", _at_least("srt_max_chars", int(v), 20))

    @property
    def srt_line_chars(self) -> int:
        """Subtitle Line Width.

        Wrap each cue into lines of this width (at most two lines). Default is 42.
        """
        return int(self._get("srt_line_chars", 42))

    @srt_line_chars.setter
    def srt_line_chars(self, v: int) -> None:
        self._set("srt_line_chars", int(v))

    @property
    def srt_max_seconds(self) -> float:
        """Subtitle Duration.

        Longest a single cue may stay on screen. Default is 7 seconds.
        """
        return float(self._get("srt_max_seconds", 7.0))

    @srt_max_seconds.setter
    def srt_max_seconds(self, v: float) -> None:
        self._set("srt_max_seconds", _at_least("srt_max_seconds", float(v), 1.0))

    @property
    def srt_fill_gaps(self) -> bool:
        """Fill Subtitle Gaps.

        Stretch a cue to the next one when the gap is tiny, so subtitles do not flicker.
        Enabled by default.
        """
        return bool(self._get("srt_fill_gaps", True))

    @srt_fill_gaps.setter
    def srt_fill_gaps(self, v: bool) -> None:
        self._set("srt_fill_gaps", bool(v))

    @property
    def srt_brackets_on_system(self) -> bool:
        """Bracket System Messages.

        Show [bracketed] system messages with their brackets in the subtitles. Enabled by
        default.
        """
        return bool(self._get("srt_brackets_on_system", True))

    @srt_brackets_on_system.setter
    def srt_brackets_on_system(self, v: bool) -> None:
        self._set("srt_brackets_on_system", bool(v))


# ------------------------------------------------------------------ #
#                          Database Section                          #
# ------------------------------------------------------------------ #
class DatabaseConfig(_Section):
    section = "database"

    def __sqlite_url(self) -> str:
        return f"sqlite:///{(APP_DIR / 'sqlite.db').resolve().as_posix()}"

    def __url(self) -> str:
        return os.getenv("DATABASE_URL") or self.__sqlite_url()

    @property
    def url(self) -> Annotated[str, Sensitive]:
        """Database URL.

        Where the app stores its data. If you omit this, it looks for a standard database
        environment variable first, then uses a small file-based database in your app data folder.

        Examples:
        - `sqlite:////full/path/to/sqlite.db`
        - `postgresql+psycopg://pguser:pgpass@postgres:5432/lncrawl`
        - `mysql+pymysql://user:password@mysql:3306/lncrawl`
        """
        configured = cast(str, self._get("url", self.__url))
        # A copied data folder must not write back to the database it was copied
        # from. When LNCRAWL_DATA_PATH is set, a SQLite setting always resolves to
        # the file inside that folder; a server database URL is left alone.
        if os.getenv("LNCRAWL_DATA_PATH") and configured.lower().startswith("sqlite"):
            return self.__sqlite_url()
        return configured

    @url.setter
    def url(self, v: str) -> None:
        self._set("url", v)

    @property
    def pool_size(self) -> int:
        """Connection Pool Size.

        How many database connections the app keeps ready at once. Higher can help under load.
        Default is `10`.
        """
        return self._get("pool_size", 10)

    @pool_size.setter
    def pool_size(self, v: int) -> None:
        self._set("pool_size", v)

    @property
    def pool_timeout(self) -> int:
        """Pool Connection Timeout.

        How many seconds to wait for a free database connection before giving up.
        Default is `30`.
        """
        return self._get("pool_timeout", 30)

    @pool_timeout.setter
    def pool_timeout(self, v: int) -> None:
        self._set("pool_timeout", v)

    @property
    def pool_recycle(self) -> int:
        """Pool Recycle Interval.

        After this many seconds, an old connection is replaced with a fresh one so dropped or idle
        links do not cause errors. Default is one hour (`3600`).
        """
        return self._get("pool_recycle", 3600)

    @pool_recycle.setter
    def pool_recycle(self, v: int) -> None:
        self._set("pool_recycle", v)

    @property
    def connect_timeout(self) -> int:
        """Database Connect Timeout.

        How long to wait when first connecting to the database, in seconds. Default is `10`.
        """
        return self._get("connect_timeout", 10)

    @connect_timeout.setter
    def connect_timeout(self, v: int) -> None:
        self._set("connect_timeout", v)


# ------------------------------------------------------------------ #
#                           Crawler Section                          #
# ------------------------------------------------------------------ #
class CrawlerConfig(_Section):
    section = "crawler"

    @property
    def source_rate_limits(self) -> Annotated[Dict[str, float], Hidden]:
        """Per-source request limits, in requests per second.

        Only overrides live here. A source without an entry uses the pace declared in
        its crawler. Keys are normalised to a bare lower-case domain.
        """
        raw = self._get("source_rate_limits", {})
        if not isinstance(raw, dict):
            logger.warning("Ignoring crawler.source_rate_limits: expected an object")
            return {}
        limits: Dict[str, float] = {}
        for domain, rps in raw.items():
            try:
                limits[_source_domain(domain)] = _rate_limit(domain, rps)
            except ValueError as error:
                # A hand-edited value must not break every crawler at startup.
                logger.warning("Ignoring rate limit for %r: %s", domain, error)
        return limits

    @source_rate_limits.setter
    def source_rate_limits(self, v: Dict[str, float]) -> None:
        if not isinstance(v, dict):
            raise ValueError("source_rate_limits must be an object")
        limits: Dict[str, float] = {}
        for domain, rps in v.items():
            key = _source_domain(domain)
            limits[key] = _rate_limit(key, rps)
        self._set("source_rate_limits", limits)

    @cached_property
    def local_sources(self) -> Path:
        for dir in [ROOT_DIR, ROOT_DIR.parent]:
            folder = dir / "sources"
            if folder.is_dir():
                return folder
        raise ValueError("No local sources")

    @cached_property
    def local_index_file(self) -> Path:
        return self.local_sources / "_index.json"

    @cached_property
    def user_sources(self) -> Path:
        return APP_DIR / "sources"

    @cached_property
    def user_index_file(self) -> Path:
        return self.user_sources / "_index.json"

    @cached_property
    def spec_sources(self) -> Optional[Path]:
        """The definitions repository holding declarative specs, or None.

        Synced into the app directory like the Python sources are. A sibling checkout is
        preferred when present, which is what a contributor working on both has.

        A candidate must hold both `specs/` and `base/`. This repository has a `sources/`
        directory of its own holding the Python tier, so testing for one subdirectory would let
        an unrelated folder answer for the definitions repository.
        """
        configured = os.getenv("LNCRAWL_SPECS_PATH")
        candidates = [Path(configured)] if configured else []
        candidates.append(APP_DIR / "sources-v2")
        candidates.append(ROOT_DIR.parent.parent / "sources")
        for candidate in candidates:
            if (candidate / "specs").is_dir() and (candidate / "base").is_dir():
                return candidate
        return None

    @property
    def can_use_browser(self) -> bool:
        """Browser Crawling.

        Allow crawlers to drive a real browser for sites that need JavaScript. Turn off if you want
        to avoid browser automation entirely. On by default.
        """
        return self._get("can_use_browser", True)

    @can_use_browser.setter
    def can_use_browser(self, v: bool) -> None:
        self._set("can_use_browser", v)

    @property
    def generic_fallback(self) -> bool:
        """Guess Unsupported Sites.

        When a link belongs to a site with no crawler, try to read it anyway by guessing the
        page structure. Off by default.

        A guess is not a source. It reads the chapter text reliably, but the chapter *list* is
        inferred, and a site that hides part of its list behind a button or spreads it over
        several pages will produce a book that is quietly missing chapters. Results say how
        much confidence to place in them and what could not be accounted for — read that
        before trusting the download.
        """
        return self._get("generic_fallback", False)

    @generic_fallback.setter
    def generic_fallback(self, v: bool) -> None:
        self._set("generic_fallback", v)

    @property
    def browser_mode(self) -> str:
        """Challenge Solver Window.

        Whether the browser shows a window while it answers a challenge: `auto`, `headless`,
        or `headed`. Default is `auto`.

        `auto` starts hidden and opens a window only if that fails, so a challenge nothing can
        answer on its own arrives in front of you instead of failing quietly — and it waits
        longer once it is visible, because somebody is there to finish it. Hiding costs
        nothing on its own: measured across 46 challenged sites, a hidden browser gets past
        every one a visible browser gets past, just as fast. `auto` also stays hidden wherever
        no window could be seen, such as a server or a container, so it is safe to leave set.

        `headless` never opens a window, and a challenge that needs one simply fails. `headed`
        opens one every time, including for the challenges that would have cleared hidden.
        """
        return self._get("browser_mode", "auto")

    @browser_mode.setter
    def browser_mode(self, v: str) -> None:
        self._set("browser_mode", _one_of("browser_mode", v, ("auto", "headed", "headless")))

    @property
    def browser_driver(self) -> str:
        """Challenge Solver Browser.

        Which browser answers a challenge: `firefox`, `chrome`, or `auto` to use whichever one
        is installed, preferring Firefox. Default is `auto`.

        Firefox is preferred because whichever browser solves also decides what every later
        request has to look like — a clearance is only valid for the fingerprint it was earned
        under — and Firefox is the fingerprint that gets through the most sites. The two clear
        about equally well but disagree on which sites, so if one particular site refuses you,
        naming the other browser here is worth trying.
        """
        return self._get("browser_driver", "auto")

    @browser_driver.setter
    def browser_driver(self, v: str) -> None:
        self._set("browser_driver", _one_of("browser_driver", v, ("auto", "firefox", "chrome")))

    @property
    def impersonate(self) -> str:
        """Browser Fingerprint.

        Which browser every request should present itself as, for example `chrome` or `firefox`.
        Leave blank to let the scraper choose. Enabling browser crawling pins this to whichever
        browser solves challenges, because a challenge solved in one is only valid for requests
        that still look like it. Set this if you would rather keep a different fingerprint
        everywhere.
        """
        return self._get("impersonate", "")

    @impersonate.setter
    def impersonate(self, name: str) -> None:
        self._set("impersonate", name)

    @property
    def max_sessions_per_exit(self) -> int:
        """Concurrent Requests Per Site.

        How many requests may be in flight to one site from one address at a time. Raising this
        makes a crawl faster and also makes it look less like a person, which is what the sites
        that block us are measuring. Default is `2`.
        """
        return self._get("max_sessions_per_exit", 2)

    @max_sessions_per_exit.setter
    def max_sessions_per_exit(self, v: int) -> None:
        self._set("max_sessions_per_exit", _at_least("max_sessions_per_exit", v, 1))

    @property
    def max_attempts(self) -> int:
        """Attempts Per Request.

        How many times one page is tried before the crawl gives up on it, counted across every
        method available. Default is `5`.
        """
        return self._get("max_attempts", 5)

    @max_attempts.setter
    def max_attempts(self, v: int) -> None:
        self._set("max_attempts", _at_least("max_attempts", v, 1))

    @property
    def max_rotations(self) -> int:
        """Addresses Per Request.

        How many different proxy addresses one page may be retried from. Kept small on purpose:
        when a site is refusing a page for a reason other than the address, changing address
        repeatedly just spends the whole proxy pool on one page. Default is `2`.
        """
        return self._get("max_rotations", 2)

    @max_rotations.setter
    def max_rotations(self, v: int) -> None:
        self._set("max_rotations", _at_least("max_rotations", v, 0))

    @property
    def solve_timeout(self) -> float:
        """Challenge Solve Timeout.

        How long, in seconds, the browser may spend clearing a single site's challenge before it
        is treated as a failure. Default is `90`.
        """
        return self._get("solve_timeout", 90.0)

    @solve_timeout.setter
    def solve_timeout(self, v: float) -> None:
        self._set("solve_timeout", _at_least("solve_timeout", v, 1.0))

    @property
    def use_archive(self) -> bool:
        """Read From The Web Archive.

        Allow pages to be served from the Wayback Machine when the site itself will not give them
        up. This is what can rescue a novel from a site that has gone down for good, and it trades
        freshness for reach: with this on, the *first* visit to every site goes to a snapshot
        rather than to the site. Off by default.
        """
        return self._get("use_archive", False)

    @use_archive.setter
    def use_archive(self, v: bool) -> None:
        self._set("use_archive", v)

    @property
    def archive_max_age(self) -> float:
        """Web Archive Maximum Age.

        How old, in seconds, an archived snapshot may be and still be used. `0` accepts a snapshot
        of any age, which is the right answer for a site that no longer exists. Only has an effect
        when reading from the web archive is on. Default is `0`.
        """
        return self._get("archive_max_age", 0.0)

    @archive_max_age.setter
    def archive_max_age(self, v: float) -> None:
        self._set("archive_max_age", _at_least("archive_max_age", v, 0.0))

    @property
    def runner_concurrency(self) -> int:
        """Runner Concurrency.

        How many crawl jobs may run at the same time. Default is `5`.
        """
        return self._get("runner_concurrency", 5)

    @runner_concurrency.setter
    def runner_concurrency(self, v: int) -> None:
        self._set("runner_concurrency", v)

    @property
    def translation_jobs(self) -> int:
        """Translation Jobs.

        Most chapter translation jobs that may run at once. A type may go over this number
        when a worker is free and no other type is waiting. Default is `8`.
        """
        return self._get("translation_jobs", 8)

    @translation_jobs.setter
    def translation_jobs(self, v: int) -> None:
        self._set("translation_jobs", _at_least("translation_jobs", v, 0))

    @property
    def summary_jobs(self) -> int:
        """Summary Jobs.

        Most summary jobs that may run at once. Elastic, like every job limit. Default is `2`.
        """
        return self._get("summary_jobs", 2)

    @summary_jobs.setter
    def summary_jobs(self, v: int) -> None:
        self._set("summary_jobs", _at_least("summary_jobs", v, 0))

    @property
    def glossary_jobs(self) -> int:
        """Glossary Jobs.

        Most glossary builds that may run at once. Elastic, like every job limit. Default is
        `2`.
        """
        return self._get("glossary_jobs", 2)

    @glossary_jobs.setter
    def glossary_jobs(self, v: int) -> None:
        self._set("glossary_jobs", _at_least("glossary_jobs", v, 0))

    @property
    def narration_jobs(self) -> int:
        """Narration Jobs.

        Most narration jobs that may run at once. Elastic, like every job limit. Default is `2`.
        """
        return self._get("narration_jobs", 2)

    @narration_jobs.setter
    def narration_jobs(self, v: int) -> None:
        self._set("narration_jobs", _at_least("narration_jobs", v, 0))

    @property
    def crawl_jobs(self) -> int:
        """Crawl Jobs.

        Most source reading jobs that may run at once: novel, chapter, fetch and search. The
        per-domain limit stays hard, so this is a soft ceiling. Default is `4`.
        """
        return self._get("crawl_jobs", 4)

    @crawl_jobs.setter
    def crawl_jobs(self, v: int) -> None:
        self._set("crawl_jobs", _at_least("crawl_jobs", v, 0))

    @property
    def artifact_jobs(self) -> int:
        """Artifact Jobs.

        Most export and artifact jobs that may run at once. This one is a hard limit: one
        writer, no exception. Default is `1`.
        """
        return self._get("artifact_jobs", 1)

    @artifact_jobs.setter
    def artifact_jobs(self, v: int) -> None:
        self._set("artifact_jobs", _at_least("artifact_jobs", v, 1))

    @property
    def runner_cooldown(self) -> int:
        """Runner Cooldown.

        Short pause in seconds between scheduler checks so the system is not constantly busy.
        Default is `1`.
        """
        return self._get("runner_cooldown", 1)

    @runner_cooldown.setter
    def runner_cooldown(self, v: int) -> None:
        self._set("runner_cooldown", v)

    @property
    def disk_size_limit(self) -> int:
        """Disk Size Limit.

        Cap on how much disk space downloaded novels may use, measured in bytes. Zero means no limit.
        Default is `0`.
        """
        mb = self._get("disk_size_limit_mb", 0)
        return mb * 1024 * 1024

    @disk_size_limit.setter
    def disk_size_limit(self, bytes_val: int) -> None:
        mb = None if bytes_val is None else bytes_val // (1024 * 1024)
        self._set("disk_size_limit_mb", mb)

    @property
    def scrubber_cooldown(self) -> int:
        """Scrubber Cooldown.

        Minimum time in seconds between background cleanup passes. Default is half an hour
        (`1800` seconds).
        """
        return self._get("cleaner_cooldown", 30 * 60)

    @scrubber_cooldown.setter
    def scrubber_cooldown(self, v: int) -> None:
        self._set("cleaner_cooldown", v)

    @property
    def runner_reset_interval(self) -> int:
        """Runner Reset Interval.

        How often the scheduler checks for stuck jobs, in seconds. Jobs whose claim has been held
        longer than this interval are cancelled so they can be retried. Default is four hours
        (`14400`).
        """
        return self._get("runner_reset_interval", 4 * 3600)

    @runner_reset_interval.setter
    def runner_reset_interval(self, v: int) -> None:
        self._set("runner_reset_interval", v)

    @property
    def proxies(self) -> Annotated[List[ProxyExit], Hidden]:
        """The addresses crawler requests may leave from.

        Edited on its own screen rather than in this list, because each entry is a
        record. Falls back to the legacy `proxy_urls` string, or `PROXY_URLS` in the
        environment, when nothing structured has been saved yet.
        """
        legacy = self._get("proxy_urls", "") or os.getenv("PROXY_URLS") or ""
        # An empty stored list reads as "nothing saved here yet", so the legacy string
        # still imports: every property is round-tripped through its setter at startup,
        # which would otherwise write `[]` before the import ever ran.
        return proxy_tools.load(self._get("proxies", []) or None, legacy)

    @proxies.setter
    def proxies(self, v: Any) -> None:
        self._set("proxies", proxy_tools.dump(v))
        self._set("proxy_urls", "")

    @property
    def enable_proxy(self) -> bool:
        """Enable Proxy.

        When enabled, crawler requests leave through the addresses on the Proxies
        screen. Disable to send everything direct without having to remove them.
        Enabled by default.
        """
        return self._get("enable_proxy", True)

    @enable_proxy.setter
    def enable_proxy(self, v: bool) -> None:
        self._set("enable_proxy", v)

    @property
    def allow_fallback_on_proxy_miss(self) -> bool:
        """Use a Direct Connection Alongside the Proxies.

        Adds this machine's own address to the list of ways out, so a crawl still
        works when a proxy will not carry it. It is not kept back for emergencies,
        despite the name it used to have: the scraper leaves by the best kind of
        address it has, and a direct connection outranks Tor and datacenter proxies.
        With only those configured, requests leave from this machine until something
        refuses one, and the proxy is what the retry moves to. Residential, ISP and
        mobile exits outrank a direct connection and are used ahead of it.

        Turn this off to keep every request on the proxies.
        """
        return self._get("allow_fallback_on_proxy_miss", True)

    @allow_fallback_on_proxy_miss.setter
    def allow_fallback_on_proxy_miss(self, v: bool) -> None:
        self._set("allow_fallback_on_proxy_miss", v)


# ------------------------------------------------------------------ #
#                           Server Section                           #
# ------------------------------------------------------------------ #
class ServerConfig(_Section):
    section = "server"

    @property
    def base_url(self) -> str:
        """Server Base URL.

        The address users and other services should use to reach the app (no trailing slash).
        Important for correct links and sign-in redirects. Local default is
        `http://localhost:8181`.
        """
        return self._get("base_url", "http://localhost:8181").strip("/")

    @base_url.setter
    def base_url(self, v: str) -> None:
        self._set("base_url", v)

    @property
    def token_secret(self) -> Annotated[str, Sensitive]:
        """JWT Token Secret.

        Private value used to sign login sessions. If you do not set one, the app generates and
        remembers a random value for you; set it yourself if several servers must agree on the
        same secret.
        """
        return self._get("token_secret", lambda: str(uuid.uuid4()))

    @token_secret.setter
    def token_secret(self, v: str) -> None:
        self._set("token_secret", v)

    @property
    def token_algo(self) -> Annotated[str, Hidden]:
        """JWT Signing Algorithm.

        Cryptographic method used to sign session tokens. The usual default `HS256` is fine for
        most deployments.
        """
        return self._get("token_algorithm", "HS256")

    @token_algo.setter
    def token_algo(self, v: str) -> None:
        self._set("token_algorithm", v)

    @property
    def token_expiry(self) -> int:
        """JWT Token Expiry.

        How long a sign-in stays valid, in minutes. Default is one week (`10080` minutes).
        """
        return self._get("token_expiry_minutes", lambda: 7 * 24 * 60)

    @token_expiry.setter
    def token_expiry(self, v: int) -> None:
        self._set("token_expiry_minutes", v)

    @property
    def session_max_lifetime(self) -> int:
        """Maximum Session Lifetime.

        Absolute cap on how long a single sign-in can be kept alive by refreshing,
        in minutes, regardless of activity. Once passed the client must sign in again.
        Set to `0` to disable the cap. Default is 30 days (`43200` minutes).
        """
        return self._get("session_max_lifetime_minutes", lambda: 30 * 24 * 60)

    @session_max_lifetime.setter
    def session_max_lifetime(self, v: int) -> None:
        self._set("session_max_lifetime_minutes", v)


# ------------------------------------------------------------------ #
#                            Mail Section                            #
# ------------------------------------------------------------------ #
class MailConfig(_Section):
    section = "mail"

    @property
    def smtp_enabled(self) -> bool:
        """Enable SMTP Sending.

        Set to true to allow the server to send outbound emails (OTP, password reset,
        invitations, job notifications). When false all outbound mail is silently skipped —
        useful for local development or when only the IMAP inbox listener is needed.
        """
        return self._get("smtp_enabled", False)

    @smtp_enabled.setter
    def smtp_enabled(self, v: bool) -> None:
        self._set("smtp_enabled", v)

    @property
    def smtp_server(self) -> str:
        """SMTP Server.

        Host name or IP of the machine that sends your email. `localhost` is common when testing
        with a local mail catcher.
        """
        return self._get("smtp_server", "localhost")

    @smtp_server.setter
    def smtp_server(self, v: str) -> None:
        self._set("smtp_server", v)

    @property
    def smtp_port(self) -> int:
        """SMTP Port.

        Network port for mail submission. `1025` matches many simple local test setups; production
        often uses `587` or `465`.
        """
        return self._get("smtp_port", 1025)

    @smtp_port.setter
    def smtp_port(self, v: int) -> None:
        self._set("smtp_port", v)

    @property
    def smtp_username(self) -> str:
        """SMTP Username.

        Login name for your mail provider, if it requires authentication. Leave empty when the
        server does not ask for a user.
        """
        return self._get("smtp_username", "")

    @smtp_username.setter
    def smtp_username(self, v: str) -> None:
        self._set("smtp_username", v)

    @property
    def smtp_password(self) -> Annotated[str, Sensitive]:
        """SMTP Password.

        Password that goes with the mail login, when your provider needs one. Leave empty if not
        required.
        """
        return self._get("smtp_password", "")

    @smtp_password.setter
    def smtp_password(self, v: str) -> None:
        self._set("smtp_password", v)

    @property
    def smtp_sender(self) -> str:
        """SMTP Sender Address.

        The From address recipients see, for example `no-reply@example.com`. Some providers
        require this to match an allowed sender.
        """
        return self._get("smtp_sender", "")

    @smtp_sender.setter
    def smtp_sender(self, v: str) -> None:
        self._set("smtp_sender", v)

    @property
    def smtp_starttls(self) -> bool:
        """SMTP Use TLS.

        Set to true to upgrade a plain connection to TLS via the STARTTLS command after
        the initial server greeting.
        """
        return self._get("smtp_starttls", True)

    @smtp_starttls.setter
    def smtp_starttls(self, v: bool) -> None:
        self._set("smtp_starttls", v)

    @property
    def imap_enabled(self) -> bool:
        """Enable IMAP Inbox Listener.

        When true the server listens for incoming emails via IMAP IDLE and automatically
        sends an invitation to any sender who is not yet a registered user. Requires
        `imap_username` and `imap_password` to be set.

        If both `smtp_enabled` and `imap_enabled` are true, SMTP handles outbound mail
        and IMAP handles inbound mail — the recommended full-service setup.
        """
        return self._get("imap_enabled", False)

    @imap_enabled.setter
    def imap_enabled(self, v: bool) -> None:
        self._set("imap_enabled", v)

    @property
    def imap_server(self) -> str:
        """IMAP Server.

        Host name or IP of the IMAP server. `localhost` is the default for a local
        ProtonMail Bridge or similar proxy.
        """
        return self._get("imap_server", "localhost")

    @imap_server.setter
    def imap_server(self, v: str) -> None:
        self._set("imap_server", v)

    @property
    def imap_port(self) -> int:
        """IMAP Port.

        Network port for the IMAP server. `1143` is the default port used by the local
        ProtonMail Bridge.
        """
        return self._get("imap_port", 1143)

    @imap_port.setter
    def imap_port(self, v: int) -> None:
        self._set("imap_port", v)

    @property
    def imap_username(self) -> str:
        """IMAP Username.

        Login name for the IMAP server. When using ProtonMail Bridge this is usually
        the same credential used for SMTP.
        """
        return self._get("imap_username", "")

    @imap_username.setter
    def imap_username(self, v: str) -> None:
        self._set("imap_username", v)

    @property
    def imap_password(self) -> Annotated[str, Sensitive]:
        """IMAP Password.

        Password for the IMAP login. Treated as sensitive and redacted in the admin API.
        """
        return self._get("imap_password", "")

    @imap_password.setter
    def imap_password(self, v: str) -> None:
        self._set("imap_password", v)

    @property
    def imap_folder(self) -> str:
        """IMAP Folder.

        Mailbox folder to monitor for new messages.
        """
        return self._get("imap_folder", "INBOX")

    @imap_folder.setter
    def imap_folder(self, v: str) -> None:
        self._set("imap_folder", v)

    @property
    def imap_starttls(self) -> bool:
        """IMAP Use TLS.

        Set to true to upgrade a plain connection to TLS via the STARTTLS command after
        the initial server greeting.
        """
        return self._get("imap_starttls", True)

    @imap_starttls.setter
    def imap_starttls(self, v: bool) -> None:
        self._set("imap_starttls", v)
