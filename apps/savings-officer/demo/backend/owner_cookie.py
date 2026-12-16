"""신청별 소유자 쿠키. 같은 호스트의 다른 사업과 이름을 공유하지 않는다."""
from hashlib import sha256
import hmac
import re

from starlette.requests import Request
from starlette.responses import Response

from .models import Application

PREFIX = "savings_access_"
LEGACY = "applicant_access_"
COOKIE_PATTERN = re.compile(rf"(?:{PREFIX}|{LEGACY})([1-9][0-9]{{0,18}})")
MAX_AGE = 5 * 365 * 24 * 60 * 60


def _matches(token: str | None, expected: str | None) -> bool:
    if not token or not expected:
        return False
    return hmac.compare_digest(sha256(token.encode("utf-8")).hexdigest(), expected)


def legacy_owner(application: Application, request: Request) -> str | None:
    token = request.cookies.get(f"{LEGACY}{application.id}")
    return token if _matches(token, application.applicant_access_hash) else None


def is_owner(application: Application | None, request: Request) -> bool:
    return application is not None and any(
        _matches(request.cookies.get(f"{prefix}{application.id}"), application.applicant_access_hash)
        for prefix in (PREFIX, LEGACY)
    )


def set_owner(response: Response, request: Request, aid: int, token: str) -> None:
    response.set_cookie(f"{PREFIX}{aid}", token, path="/api", max_age=MAX_AGE,
                        httponly=True, secure=request.url.scheme == "https", samesite="lax")


def migrate_owner(response: Response, request: Request, application: Application) -> bool:
    """기존 소유 정보가 확인됐을 때만 같은 토큰을 전용 이름으로 옮긴다."""
    aid = application.id
    old = legacy_owner(application, request)
    if not old:
        return False
    set_owner(response, request, aid, old)
    response.delete_cookie(f"{LEGACY}{aid}", path="/api", httponly=True,
                           secure=request.url.scheme == "https", samesite="lax")
    response.headers["Cache-Control"] = "private, no-store"
    return True
