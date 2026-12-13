from typing import List

from fastapi import APIRouter, Security
from fastapi.responses import JSONResponse

from ...context import ctx
from ..models import SourceItem
from ..security import ensure_user

# The root router
router = APIRouter()


@router.get(
    "/supported-sources",
    summary="Returns a list of supported sources",
    dependencies=[Security(ensure_user)],
    response_model=List[SourceItem],
)
def list_supported_sources():
    result = ctx.sources.list(include_rejected=True)
    return JSONResponse(
        content=[item.model_dump() for item in result],
        headers={
            "ETag": str(ctx.sources.version),
            "Cache-Control": "public, max-age=14400",
        },
    )
