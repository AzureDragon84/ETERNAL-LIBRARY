from typing import List

from fastapi import APIRouter, Body

from ...context import ctx
from ...services.scheduler.runner import JobRunner
from ...utils.proxy_tools import ProxyExit
from ..models import (
    ConfigSection,
    ConfigUpdateRequest,
    ProxyItem,
    SourceItem,
    SourceRateLimit,
    SourceRateLimitUpdate,
)

# The root router
router = APIRouter()


@router.post("/update-sources", summary="Update sources from the repository")
async def update() -> int:
    return ctx.admin.update_sources()


@router.post("/soft-restart", summary="Reload application context and restart the scheduler")
def soft_restart() -> None:
    ctx.admin.soft_restart()


@router.get("/runner/status", summary="Get runner status")
def status() -> bool:
    return bool(ctx.scheduler.running)


@router.get(
    "/threads",
    summary="Running jobs per type and model requests in flight (read-only)",
)
def threads() -> dict:
    return {
        "workers": {
            "configured": int(ctx.config.crawler.runner_concurrency),
            "active": max(1, ctx.config.crawler.runner_concurrency, ctx.llm.workers()),
        },
        "jobs": JobRunner.snapshot(),
        "requests": ctx.llm.in_flight(),
    }


@router.get("/proxies", summary="List configured proxies and what each is doing")
def list_proxies() -> List[ProxyItem]:
    return [ProxyItem(**item) for item in ctx.scraper.proxies()]


@router.put("/proxies", summary="Replace the configured proxies")
def set_proxies(body: List[ProxyExit] = Body()) -> List[ProxyItem]:
    return [ProxyItem(**item) for item in ctx.scraper.set_proxies(body)]


@router.post("/runner/start", summary="Start the runner")
def start() -> bool:
    ctx.scheduler.start()
    return True


@router.post("/runner/stop", summary="Stops the runner")
def stop() -> bool:
    ctx.scheduler.stop()
    return True


@router.get(
    "/configs",
    summary="List application configs",
)
def list_configs() -> List[ConfigSection]:
    return ctx.admin.config_sections()


@router.patch(
    "/configs",
    summary="Update application configs",
)
def patch_configs(
    body: List[ConfigUpdateRequest] = Body(...),
) -> None:
    ctx.admin.update_config(body)


def _rate_limit_row(source: SourceItem) -> SourceRateLimit:
    override = ctx.config.crawler.source_rate_limits.get(source.domain)
    return SourceRateLimit(
        domain=source.domain,
        url=source.url,
        language=source.language,
        disabled=source.is_disabled,
        default_rps=source.request_rate_limit,
        override_rps=override,
        effective_rps=override if override is not None else source.request_rate_limit,
    )


@router.get(
    "/source-limits",
    summary="List per-source request limits",
)
def list_source_limits() -> List[SourceRateLimit]:
    rows = [_rate_limit_row(source) for source in ctx.sources.list(include_rejected=True)]
    rows.sort(key=lambda row: (row.override_rps is None, row.domain))
    return rows


@router.put(
    "/source-limits/{domain}",
    summary="Set a source's request limit",
)
def set_source_limit(
    domain: str,
    body: SourceRateLimitUpdate = Body(...),
) -> SourceRateLimit:
    ctx.sources.set_rate_limit(domain, body.requests_per_second)
    return _rate_limit_row(ctx.sources.get_source(domain))


@router.delete(
    "/source-limits/{domain}",
    summary="Reset a source's request limit to its declared value",
)
def reset_source_limit(domain: str) -> SourceRateLimit:
    ctx.sources.reset_rate_limit(domain)
    return _rate_limit_row(ctx.sources.get_source(domain))


@router.delete(
    "/source-limits",
    summary="Reset every source request limit to its declared value",
)
def reset_all_source_limits() -> int:
    return ctx.sources.reset_all_rate_limits()
