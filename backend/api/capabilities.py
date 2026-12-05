from fastapi import APIRouter

from backend.api.openapi import errors
from backend.config import get_settings
from backend.engines.capabilities import effective_capabilities
from backend.schemas import CapabilitiesOut, LanguageOption
from backend.security import CurrentPrincipal

router = APIRouter(prefix="/v1/capabilities", tags=["capabilities"])


@router.get("", summary="Accepted formats, languages and limits", responses=errors(401))
def get_capabilities(_: CurrentPrincipal) -> CapabilitiesOut:
    """What the configured speech model accepts: formats, languages and limits.

    Clients (including the web app) build their file and language pickers from this, and the
    upload endpoint enforces exactly the same lists.

    Roles: any authenticated caller.
    """
    settings = get_settings()
    caps = effective_capabilities(settings)
    return CapabilitiesOut(
        engine=caps.engine,
        model=caps.model,
        formats=sorted(caps.formats),
        languages=[
            LanguageOption(code=code, name=name)
            for code, name in sorted(caps.languages.items(), key=lambda item: item[1])
        ],
        auto_detect=caps.auto_detect,
        max_upload_mb=caps.max_upload_mb,
        max_duration_s=caps.max_duration_s,
        chunk_threshold_s=settings.job_chunk_s + settings.job_chunk_search_s,
    )
