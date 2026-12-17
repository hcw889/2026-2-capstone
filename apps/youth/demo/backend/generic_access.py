"""Cookie ownership guard shared by every application version."""
from __future__ import annotations

import asyncio
from typing import Any
from weakref import WeakKeyDictionary, WeakValueDictionary

from pydantic import TypeAdapter, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .models import CANCELLED_OFFICER_MESSAGE, STATUS_CANCELLED, Application, Document, get_session
from .application_writes import async_application_write
from .generic_programs import is_generic
from .api.files import AUTHORIZED_APPLICATION
from .officer_auth import is_officer
from .owner_cookie import is_owner, legacy_owner, set_owner, LEGACY

_INTEGER = TypeAdapter(int)


def _route_id(segment: str) -> int | None:
    # Match the same integer coercion as the endpoint, including +1 and 1.0.
    # Checking only a digit-shaped URL would leave alternate spellings unguarded.
    try:
        value = _INTEGER.validate_python(segment)
    except (ValidationError, ValueError, TypeError):
        return None
    return value if 0 < value < 2**63 else None


def _application_for_path(path: str) -> Application | None:
    parts = path.split('/')
    if len(parts) < 4 or parts[1] != 'api' or parts[2] not in {'applications', 'files'}:
        return None
    identifier = _route_id(parts[3])
    if identifier is None:
        return None
    with get_session() as session:
        if parts[2] == 'files':
            document = session.get(Document, identifier)
            if document is None:
                return None
            identifier = document.application_id
        application = session.get(Application, identifier)
        return application


def _public_asset(parts: list[str], request: Request) -> bool:
    if request.method != 'GET' or parts[2] != 'applications':
        return False
    tail = parts[4:]
    if tail == ['program']:
        return True
    if len(tail) == 3 and tail[:2] in (['forms', 'layouts'], ['forms', 'templates']):
        return True
    if len(tail) == 4 and tail[0] == 'forms' and tail[2] == 'pages':
        # Pydantic accepts several false spellings. Everything else stays guarded
        # (including malformed values); a handler's future default cannot expose data.
        return request.query_params.get('preview', 'false').lower() in {'false', '0', 'off', 'no'}
    if tail in (['forms', 'files', 'original-hwp'], ['forms', 'files', 'original-hwp', 'options']):
        return True
    return len(tail) == 4 and tail[:2] == ['forms', 'files'] and tail[3] in {'blank.pdf', 'source.hwp', 'options'}


class GenericApplicantAccess:
    """Protect application data and originals; public blank assets stay public."""

    def __init__(self, app: Any):
        self.app = app
        # Local demo: one uvicorn worker. Weak loop/lock references keep idle
        # application entries from accumulating after requests finish.
        self._write_locks: WeakKeyDictionary[Any, WeakValueDictionary[int, asyncio.Lock]] = WeakKeyDictionary()

    def _write_lock(self, application_id: int) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        locks = self._write_locks.get(loop)
        if locks is None:
            locks = WeakValueDictionary()
            self._write_locks[loop] = locks
        lock = locks.get(application_id)
        if lock is None:
            lock = asyncio.Lock()
            locks[application_id] = lock
        return lock

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope['type'] != 'http' or scope.get('method') == 'OPTIONS':
            await self.app(scope, receive, send)
            return
        path = scope.get('path', '')
        parts = path.split('/')
        # Creation has no application identifier. All routes beneath an identifier
        # are private unless explicitly classified as blank public assets below.
        protected = len(parts) >= 4 and parts[1] == 'api' and parts[2] in {'applications', 'files'}
        if not protected:
            await self.app(scope, receive, send)
            return
        application = _application_for_path(path)
        request = Request(scope)
        if application is not None and not is_generic(getattr(application, 'program_code', 'posting_unknown')) and _public_asset(parts, request):
            # Browsers from before the ownership rollout send the existing token
            # only beneath forms/files. A public blank-asset request can widen
            # that same credential's scope after proving it matches the stored
            # hash. No credential is created or recovered for a missing token.
            name = f"{LEGACY}{application.id}"
            token = legacy_owner(application, request)
            if parts[4:6] == ['forms', 'files'] and token:
                cookies = Response()
                set_owner(cookies, request, application.id, token)
                # 이 경로 아래에만 남은 옛 쿠키를 지운다. /api의 타 사업 쿠키는 건드리지 않는다.
                cookies.delete_cookie(name, path=f'/api/applications/{application.id}/forms/files',
                                      httponly=True, secure=request.url.scheme == 'https', samesite='lax')
                cookie_headers = [(key, value) for key, value in cookies.raw_headers if key == b'set-cookie']
                async def migration_send(message: dict[str, Any]) -> None:
                    if message['type'] == 'http.response.start' and 200 <= message['status'] < 300:
                        message = dict(message)
                        message['headers'] = [(key, value) for key, value in message.get('headers', [])
                                              if key.lower() != b'cache-control'] + cookie_headers + [
                                                  (b'cache-control', b'private, no-store')]
                    await send(message)
                await self.app(scope, receive, migration_send)
            else:
                await self.app(scope, receive, send)
            return
        # Officer sessions may view originals inline. They never authorize PATCH,
        # applicant state changes, or general applicant data endpoints.
        officer_view = scope.get('method') == 'GET' and (parts[2] == 'files' or (len(parts) >= 5 and (parts[4] == 'forms' or parts[4].startswith('identity-pledge.'))))
        if officer_view and is_officer(request):
            if getattr(application, 'status', None) == STATUS_CANCELLED and not is_owner(application, request):
                # 신청자가 취소한 신청의 원본·서식은 담당자에게서 숨긴다. 같은 브라우저의 신청자 본인은 계속 본다.
                response = JSONResponse({'detail': CANCELLED_OFFICER_MESSAGE}, status_code=404,
                                        headers={'Cache-Control': 'private, no-store'})
                await response(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return
        if not is_owner(application, request):
            response = JSONResponse({'detail': '신청자 본인만 접근할 수 있습니다.'}, status_code=403,
                                    headers={'Cache-Control': 'private, no-store'})
            await response(scope, receive, send)
            return
        if parts[2] == 'files':
            # 11-29: 처리기가 같은 문서 번호로 서류를 다시 찾을 때 이 신청의 것인지 확인하게 한다(api/files.py).
            scope.setdefault('state', {})[AUTHORIZED_APPLICATION] = application.id
        if scope.get('method') in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            # 11-29: 신청 쓰기 잠금(여러 서버 프로세스에 걸친 도착 순서 줄)에 먼저 선다. 이 프로세스의 asyncio 잠금을 먼저
            # 기다리면 그동안은 줄에 표시가 없어, 다른 프로세스에 나중에 도착한 요청이 먼저 저장된다.
            async with async_application_write(application.id), self._write_lock(application.id):
                await self.app(scope, receive, send)
            return
        await self.app(scope, receive, send)
