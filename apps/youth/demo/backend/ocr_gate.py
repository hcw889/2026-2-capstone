"""문서 자동 판독(OCR) 실행 게이트 (11-28): 판독 차례를 관리하는 전용 스레드 + 격리된 판독 프로세스 + 동시 실행·대기 상한.

전에는 업로드 처리(async)가 판독을 이벤트 루프에서 직접 돌렸다. 한 건을 읽는 동안(30쪽 잡음 스캔 약 1분) 그 서버
프로세스의 다른 요청이 모두 멈췄고(`/api/health` 포함), 멈춘 동안 DB 쓰기 대기 시한이 지나 503이 났다.

지금은 판독을 전용 작업 스레드 하나에서 돌린다. 이 파일은 두배적금·youth 백엔드에서 같은 내용이다.

- **동시 판독은 프로세스당 1건**(`MAX_CONCURRENT_READS`). 환경변수로 늘릴 수 없다. 근거: 문서 한 건이 이미 쪽 단위로
  최대 4개 작업 × ONNX 스레드 2개로 코어를 채우고, 판독 중인 쪽 세션마다 메모리를 따로 쓴다. 문서 두 건을 함께 읽으면
  스레드가 코어의 두 배가 되고 메모리도 겹친다. PyMuPDF도 여러 스레드에서 쓰는 것을 지원하지 않는다.
  **처리량은 늘지 않는다** — 판독은 지금처럼 한 건씩이고, 다른 요청이 기다리지 않게 될 뿐이다.
- **대기 상한**(`OCR_MAX_WAITING_READS`, 기본 8건): 판독 중인 1건 말고 차례를 기다리는 업로드 수. 넘으면 파일을
  저장하기 **전에** 503(Retry-After)으로 거절한다.
- **대기 시한**(`OCR_MAX_QUEUE_WAIT_SECONDS`, 기본 90초): 차례가 오지 않은 업로드는 시작하지 않고 503으로 돌려보낸다.
  신청 화면은 업로드 응답을 120초까지만 기다리므로, 90초 넘게 기다린 요청은 여러 쪽 문서를 그 안에 끝내기 어렵다.
  시한 안에 시작한 판독은 끝까지 읽고 저장한다(화면이 먼저 포기했어도 결과는 남는다 — 신청 화면은 응답 대기 시한 뒤
  서버의 처리 결과를 다시 확인하도록 만들어져 있다. `unless_disconnected` 참고).
- **실행 격리**(11-28, `start_isolation`): 서버가 켜면 파일을 여는 판독 함수(`run_isolated`로 부르는 것)는 이 프로세스가
  아니라 전용 작업 프로세스(`ocr_worker.py`, spawn, 서버 프로세스당 판독용 1개 — 담당자 원본 미리보기용 `run_isolated_aside`를
  쓰면 별도 작업 프로세스 1개가 더 뜬다: youth api/generic_officer.py)에서 돈다. 판독 스레드는 그 결과를 기다리기만 한다.
  PyMuPDF가 GIL을 쥐고 도는 동안(복잡한 쪽 하나 렌더링 26초)에도 이 프로세스의 이벤트 루프는 멈추지 않는다.
  켜지 않은 프로세스(시험, 명령줄 도구, `OCR_READ_ISOLATION=thread`)에서는 `run_isolated`가 함수를 그 자리에서 부른다.
- **취소**: 요청(핸들러)이 취소되면 아직 시작하지 않은 판독은 실행하지 않는다. 격리가 켜져 있으면 **실행 중인 판독도 작업
  프로세스를 종료해 실제로 멈춘다**(새 작업 프로세스를 바로 띄운다). 격리가 꺼져 있으면 시작한 판독은 멈출 수 없어(파이썬
  스레드는 밖에서 중단되지 않는다) 끝날 때까지 자리를 차지한 것으로 세고 결과는 버린다.
  요청이 취소되는 경우: 서버 종료가 요청을 취소할 때, 그리고 요청을 보낸 쪽이 연결을 끊었을 때(`unless_disconnected` —
  기본은 아직 시작하지 않은 판독만 취소하고, 시작한 판독은 끝까지 읽어 저장한다).
- **시한**: 판독은 쪽 사이에서 스스로 시간 한도(`engine_v2.pipeline.limits.MAX_OCR_SECONDS`, 쪽 판독 한 번마다)를 확인한다.
  격리가 켜져 있으면 그와 별개로 `run_isolated(seconds=...)`의 시한을 넘긴 작업 프로세스를 종료한다(`ReadStopped`).
- 대기 상한은 **프로세스별**이다. 서버 프로세스(uvicorn worker)를 여러 개 띄우면 프로세스마다 대기열과 작업 프로세스를
  따로 둔다. 격리가 켜져 있으면 **같은 호스트·같은 OS 사용자의 모든 서버 프로세스를 합쳐 동시에 읽는 문서 수**를
  `OCR_HOST_MAX_READS`(기본 1)로 묶는다(파일 잠금, 프로세스가 죽으면 OS가 푼다). 여러 호스트에 걸친 상한은 없다.

판독 함수는 요청의 contextvars(신청 쓰기 잠금 표시 등)를 복사한 문맥에서 돈다. DB 쓰기 예약(BEGIN IMMEDIATE) 안에서
부르지 않는다 — 판독은 지금처럼 예약 밖에서 끝내고 저장만 예약 안에서 한다.

예외는 서버가 아닌 **단일 스레드 명령줄 도구**뿐이다(`inline_reads()`): 여러 업로드를 쓰기 예약 하나로 묶는 합성 시드
도구는 예약 연결이 그 스레드의 것이라 판독을 다른 스레드로 넘길 수 없으므로, 전처럼 호출한 스레드에서 바로 읽는다.

근거: .trellis/spec/backend/ocr-execution.md. 회귀 시험(두 저장소 같은 파일, CI 필수): demo/backend/tests/test_ocr_gate.py
(차례·대기 상한·503·취소, 격리 끔), test_ocr_isolation.py(작업 프로세스·강제 시한·비정상 종료·연결 끊김·호스트 상한).
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException

from . import application_writes as locks

_log = logging.getLogger(__name__)

#: 이 프로세스가 동시에 판독하는 문서 수. 설정값이 아니다(위 설명).
MAX_CONCURRENT_READS = 1


def _env_number(name: str, default: int) -> int:
    """환경변수의 0 이상 정수. 없거나 형식이 다르면 기본값(값은 로그에 남기지 않는다)."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    if re.fullmatch("[0-9]{1,6}", raw):
        return int(raw)
    _log.warning("%s is not a non-negative integer; using default %d", name, default)
    return default


#: 판독 차례를 기다릴 수 있는 업로드 수(판독 중인 건 제외). 0이면 판독 중일 때 온 업로드를 바로 거절한다.
MAX_WAITING_READS = _env_number("OCR_MAX_WAITING_READS", 8)
#: 차례를 기다리는 최대 시간(초). 0이면 시한 없음.
MAX_QUEUE_WAIT_SECONDS = _env_number("OCR_MAX_QUEUE_WAIT_SECONDS", 90)
#: 503 응답의 Retry-After(초).
RETRY_AFTER_SECONDS = 10

BUSY_MESSAGE = "지금 서류 자동 확인 요청이 많습니다. 잠시 후 다시 올려 주세요."

#: 판독 실행 방식을 고르는 환경변수. ``process``(기본): 서버가 전용 작업 프로세스에서 읽는다. ``thread``: 전처럼 판독
#: 스레드에서 읽는다(실행 중 취소·강제 시한·호스트 상한 없음, GIL 구간 동안 서버가 멈춘다 — 시험과 비상용).
ISOLATION_ENV = "OCR_READ_ISOLATION"
#: 같은 호스트(같은 OS 사용자)의 서버 프로세스를 모두 합쳐 동시에 읽는 문서 수. 격리가 켜진 프로세스에만 적용한다.
#: 근거는 MAX_CONCURRENT_READS와 같다(문서 한 건이 코어를 채운다). 모든 서버 프로세스에 같은 값을 준다.
MAX_HOST_READS = max(1, _env_number("OCR_HOST_MAX_READS", 1))
#: 작업 프로세스가 기동해 모델을 불러올 때까지 기다리는 시간(초). 넘으면 그 판독은 읽지 못한 것으로 돌려준다.
WORKER_START_SECONDS = 180
#: 취소·시한·작업 프로세스 종료를 확인하는 간격(초).
_POLL_SECONDS = .05
#: 작업 프로세스에 물려주지 않는 환경변수(담당자 인증: officer_auth).
_NOT_FOR_WORKER = frozenset({"OFFICER_PASSWORD", "OFFICER_SESSION_SECRET"})
#: 작업 시한 뒤 서버가 종료시키기를 기다리는 여유(초). 그 뒤에는 작업 프로세스가 스스로 끝난다(서버가 죽은 경우의 안전망).
WORKER_SELF_STOP_GRACE_SECONDS = 15
#: 취소한 요청이, 실행 중이던 격리된 판독이 실제로 멈추고 정리될 때까지 기다리는 최대 시간(초).
_STOP_WAIT_SECONDS = 10
#: 요청을 보낸 쪽이 연결을 끊었을 때 **이미 시작한** 판독도 중단할지. 기본은 끝까지 읽고 저장한다(`unless_disconnected`).
STOP_STARTED_READ_ON_DISCONNECT = os.environ.get("OCR_DISCONNECT_STOPS_READ", "").strip() == "1"


class ReadStopped(Exception):
    """격리된 판독이 결과 없이 끝났다. ``code``: READ_TIMEOUT(시한을 넘겨 종료시킴) | READ_FAILED(작업 프로세스가 죽음·기동 실패)
    | READ_BUSY(`run_isolated_aside`만: 앞 작업이 시한 안에 끝나지 않음).

    요청 취소가 아니다(그것은 `ReadCancelled`). 판독 호출자(`isolated_reader`)는 그 문서를 '읽지 못함 → 담당자 확인'으로,
    미리보기 호출자(`run_isolated_aside`, youth `api/generic_officer.py`)는 표시 실패로 처리한다.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ReadCancelled(Exception):
    """요청이 취소되어 격리된 판독을 중단했다(작업 프로세스 종료). 결과는 없고 아무것도 저장하지 않는다."""


class ReadError(RuntimeError):
    """격리된 판독 함수가 예외를 냈다. 예외 클래스 이름만 전한다(예외 문장에는 파일 경로·서류 내용이 섞일 수 있다)."""


class _Abandoned(Exception):
    """차례(호스트 자리)를 기다리던 판독을 시작하지 않고 그만둔다(대기 시한·취소)."""


def _reply_classes() -> frozenset:
    """작업 프로세스가 돌려주는 값에 들어갈 수 있는 클래스(모듈, 이름). 그 밖의 것은 받지 않는다(`ocr_worker.receive`).

    작업 프로세스는 신청자가 올린 파일을 여는 곳이다. 그 프로세스가 보낸 바이트를 제한 없이 pickle로 풀면, 비정상 파일로
    그 프로세스가 장악됐을 때 서버 프로세스에서 임의 코드가 돌 수 있다. 판독 결과에 필요한 자료형만 허용한다.
    """
    return frozenset({
        (f"{__package__}.ocr.base", "OcrResult"), (f"{__package__}.ocr.base", "BBox"),
        (f"{__package__}.rules.doc_types", "DocType"), ("datetime", "date"),
        ("builtins", "set"), ("builtins", "frozenset"), ("builtins", "bytearray"),
    })


class OcrBusy(HTTPException):
    """판독 대기열이 가득 찼거나 차례가 시한 안에 오지 않았다. 이 업로드는 저장되지 않았다."""

    def __init__(self) -> None:
        super().__init__(503, BUSY_MESSAGE, headers={"Retry-After": str(RETRY_AFTER_SECONDS)})


class _Gate:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._admitted = 0  # 자리를 받은 업로드(대기 + 판독 중 + 취소됐지만 아직 도는 판독)
        #: 프로세스가 사는 동안 하나만 둔다. 다시 만들지 않는다 — 새로 만들면 앞 스레드의 판독이 끝나기 전에 다음 판독이
        #: 시작돼 '동시 1건'이 깨진다.
        self._executor: ThreadPoolExecutor | None = None
        self._pending: set[Future] = set()  # 맡긴 판독(대기 + 실행 중)
        self._reading_since: float | None = None

    def admit(self) -> "OcrTicket":
        with self._lock:
            if self._admitted >= MAX_CONCURRENT_READS + MAX_WAITING_READS:
                age = -1 if self._reading_since is None else int(time.monotonic() - self._reading_since)
                _log.warning("OCR 대기열 가득: 업로드 거절 (자리 %d, 진행 중인 판독 %d초째)", self._admitted, age)
                raise OcrBusy()
            self._admitted += 1
        return OcrTicket(self)

    def release(self) -> None:
        with self._lock:
            self._admitted -= 1

    def submit(self, job: Callable[[], Any], ticket: "OcrTicket | None" = None) -> Future:
        def tracked() -> Any:
            # 격리가 켜진 프로세스: 호스트 전체 판독 자리를 먼저 잡는다(다른 서버 프로세스가 읽는 중이면 기다린다).
            slot = _host.acquire(ticket) if _process.enabled else None
            try:
                if ticket is not None and not ticket._begin():
                    raise _Abandoned()  # 자리를 기다리는 사이 대기 시한이 지났거나 요청이 취소됐다: 읽지 않는다
                with self._lock:
                    self._reading_since = time.monotonic()
                try:
                    return job()
                finally:
                    with self._lock:
                        self._reading_since = None
            finally:
                _host.release(slot)

        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(MAX_CONCURRENT_READS, thread_name_prefix="ocr-read")
            future = self._executor.submit(tracked)
            self._pending.add(future)
        future.add_done_callback(self._forget)
        return future

    def _forget(self, future: Future) -> None:
        with self._lock:
            self._pending.discard(future)

    def shutdown(self) -> None:
        with self._lock:
            pending = list(self._pending)
        for future in pending:
            future.cancel()  # 대기 중인 판독만 취소된다. 실행 중인 판독은 끝까지 돈다(멈출 수 없다).

    def admitted(self) -> int:
        with self._lock:
            return self._admitted

    def reading_seconds(self) -> float | None:
        with self._lock:
            return None if self._reading_since is None else time.monotonic() - self._reading_since


class _HostSlots:
    """호스트 전체 동시 판독 상한: 임시 폴더의 잠금 파일 MAX_HOST_READS개 중 하나를 잡은 프로세스만 읽는다.

    신청 쓰기 잠금(`application_writes`)과 같은 OS 파일 잠금이다. 잠금은 그 파일을 연 프로세스가 끝나면(강제 종료 포함)
    OS가 푼다. 잠금 파일은 지우지 않는다. 같은 호스트·같은 OS 사용자의 두배적금·youth 서버가 함께 쓴다.

    다음 판독 자리를 기다리는 동안에만 turn.lock을 잡는다. 자리가 나면 먼저 대기하던 프로세스가
    그 자리를 확보한 뒤 차례 잠금을 놓는다. 실제 판독 동안에는 다른 빈 자리도 사용할 수 있다.
    """

    #: 잠금 파일 폴더. None이면 임시 폴더의 ``jeonbuk-ocr-reads-<사용자>``(호스트의 모든 서버 프로세스가 함께 쓴다).
    #: 시험은 자기 폴더로 바꿔, 같은 기기에서 돌고 있는 서버의 판독 차례와 서로 막지 않게 한다.
    directory: Path | None = None

    def _root(self) -> Path:
        root = self.directory or Path(tempfile.gettempdir()) / f"jeonbuk-ocr-reads-{locks._user_tag()}"
        root.mkdir(mode=0o700, exist_ok=True)
        return root

    def _open(self, index: int) -> int:
        return os.open(self._root() / f"read-{index}.lock", os.O_CREAT | os.O_RDWR, 0o600)

    def acquire(self, ticket: "OcrTicket | None") -> int:
        turn = os.open(self._root() / "turn.lock", os.O_CREAT | os.O_RDWR, 0o600)
        has_turn = False
        handles: list[int] = []
        try:
            while True:
                if ticket is not None and ticket._stop_waiting():
                    raise _Abandoned()
                if not has_turn and locks._try_lock(turn):
                    has_turn = True
                    for index in range(MAX_HOST_READS):
                        handles.append(self._open(index))
                for position, handle in enumerate(handles):
                    if locks._try_lock(handle):
                        return handles.pop(position)
                time.sleep(_POLL_SECONDS)
        finally:
            if has_turn:
                locks._unlock(turn)
            os.close(turn)
            for handle in handles:
                os.close(handle)

    def release(self, handle: int | None) -> None:
        if handle is not None:
            locks._unlock(handle)
            os.close(handle)


class _ReadProcess:
    """이 서버 프로세스의 판독 작업 프로세스 하나(`ocr_worker.py`)를 띄우고, 작업을 맡기고, 필요하면 종료시킨다.

    작업은 한 번에 하나다(`_calling`). 취소·시한 초과·비정상 종료 때는 작업 프로세스를 종료하고 새로 띄운다 — 새
    프로세스는 다음 작업을 기다리는 동안 모델을 불러온다. 작업 프로세스는 새 인터프리터로 시작한다(fork 복제 아님).
    """

    _CLOSED = object()  # 작업 프로세스의 출력이 닫혔다(끝났다)

    def __init__(self) -> None:
        self.enabled = False
        self._preload = True
        self._state = threading.RLock()        # 아래 프로세스·통로·통계
        self._calling = threading.Lock()       # 작업 하나씩
        self._process: Any = None
        self._replies: Any = None              # 작업 프로세스가 보낸 메시지(읽기 스레드가 채운다)
        self._ready = False
        self._job = 0
        self._busy_since: float | None = None
        self._restarts = 0
        self._stops: dict[str, int] = {}
        self._last_stop: tuple[str, float] | None = None
        self._spawns: "queue.SimpleQueue[Future]" = queue.SimpleQueue()
        self._spawner: threading.Thread | None = None

    # ---- 기동·종료

    def _launch(self) -> tuple[Any, Any]:
        root = str(Path(__file__).resolve().parents[2])
        # 올린 파일을 여는 프로세스에는 담당자 로그인 비밀값을 넘기지 않는다(판독에 쓰이지 않는다).
        environment = {name: value for name, value in os.environ.items() if name not in _NOT_FOR_WORKER}
        environment["PYTHONPATH"] = os.pathsep.join(filter(None, [root, environment.get("PYTHONPATH", "")]))
        command = [sys.executable, *(["-B"] if sys.dont_write_bytecode else []), "-m", f"{__package__}.ocr_worker",
                   str(os.getpid()), "1" if self._preload else "0"]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=environment)
        replies: "queue.SimpleQueue[Any]" = queue.SimpleQueue()

        def read() -> None:
            from . import ocr_worker

            allowed = _reply_classes()
            try:
                while True:
                    replies.put(ocr_worker.receive(process.stdout, allowed))
            except Exception:  # noqa: BLE001 - 닫힘·깨진 메시지·허용하지 않는 자료형: 이 작업 프로세스는 더 쓰지 않는다
                replies.put(self._CLOSED)

        threading.Thread(target=read, name="ocr-worker-replies", daemon=True).start()
        return process, replies

    def _spawn_forever(self) -> None:
        """작업 프로세스를 만드는 전용 스레드. 프로세스가 사는 동안 끝나지 않는다(ocr_worker의 부모 종료 신호 참고)."""
        while True:
            request = self._spawns.get()
            try:
                request.set_result(self._launch())
            except BaseException as exc:  # noqa: BLE001 - 요청한 쪽에 그대로 알린다
                request.set_exception(exc)

    def ensure(self) -> None:
        """작업 프로세스가 없거나 죽었으면 새로 띄운다(모델 로딩은 기다리지 않는다)."""
        with self._state:
            if self._process is not None and self._process.poll() is None:
                return
            self._drop()
            if self._spawner is None:
                self._spawner = threading.Thread(target=self._spawn_forever, name="ocr-worker-spawner", daemon=True)
                self._spawner.start()
            request: Future = Future()
            self._spawns.put(request)
            try:
                self._process, self._replies = request.result(60)
            except BaseException:
                # 늦게라도 만들어지면 주인 없는 프로세스가 된다: 만들어지는 대로 끝낸다.
                request.add_done_callback(lambda done: done.exception() is None and done.result()[0].kill())
                raise
            self._ready = False

    def _drop(self) -> None:
        """지금 작업 프로세스를 종료하고 통로를 닫는다(이미 죽었어도 된다)."""
        process, self._process, self._replies, self._ready = self._process, None, None, False
        if process is None:
            return
        try:
            if process.poll() is None:
                process.kill()
            process.wait(5)
        except Exception as exc:  # noqa: BLE001
            _log.warning("판독 작업 프로세스 종료 확인 실패: %s", type(exc).__name__)
        for stream in (process.stdin, process.stdout):
            try:
                stream.close()
            except (OSError, ValueError):
                pass

    def _restart(self, code: str) -> None:
        with self._state:
            self._drop()
            self._restarts += 1
            self._stops[code] = self._stops.get(code, 0) + 1
            self._last_stop = (code, time.monotonic())
            if not self.enabled:
                return
            try:
                self.ensure()
            except Exception as exc:  # noqa: BLE001 - 다음 작업이 다시 시도한다
                _log.error("판독 작업 프로세스를 다시 띄우지 못함: %s", type(exc).__name__)

    def start(self, preload: bool) -> None:
        with self._state:
            self._preload = preload
            self._restarts, self._stops, self._last_stop = 0, {}, None  # 통계는 기동할 때부터 센다
            self.enabled = True
            self.ensure()

    def stop(self) -> None:
        with self._state:
            self.enabled = False
            process = self._process
            if process is not None and self._busy_since is None:
                try:
                    from . import ocr_worker

                    ocr_worker.send(process.stdin, None)  # 쉬고 있으면 스스로 끝나게 한다
                    process.wait(2)
                except Exception:  # noqa: BLE001
                    pass
            self._drop()

    # ---- 작업

    def _next(self, replies: Any) -> Any:
        """작업 프로세스의 다음 메시지. 아직 없으면 None, 출력이 닫혔으면 _CLOSED."""
        try:
            return replies.get(timeout=_POLL_SECONDS)
        except queue.Empty:
            return None

    def _wait_ready(self, ticket: "OcrTicket | None") -> None:
        deadline = time.monotonic() + WORKER_START_SECONDS
        attempts = 0
        while True:
            with self._state:
                if not self.enabled:
                    raise ReadStopped("READ_FAILED")
                try:
                    self.ensure()
                except Exception as exc:  # noqa: BLE001 - 프로세스를 만들지 못했다(자원 부족 등): 읽지 못한 것으로 돌려준다
                    _log.error("판독 작업 프로세스를 띄우지 못함: %s", type(exc).__name__)
                    raise ReadStopped("READ_FAILED") from None
                if self._ready:
                    return
                process, replies = self._process, self._replies
            message = self._next(replies)
            if message is not None and message is not self._CLOSED and message[0] == "ready":
                with self._state:
                    self._ready = self._replies is replies
                continue
            if ticket is not None and ticket.cancelled():
                raise ReadCancelled()
            if message is self._CLOSED or process.poll() is not None:
                attempts += 1
                self._restart("READ_FAILED")
                if attempts >= 2:
                    raise ReadStopped("READ_FAILED")
            elif time.monotonic() > deadline:
                self._restart("READ_FAILED")
                raise ReadStopped("READ_FAILED")

    def call(self, target: str, args: tuple, kwargs: dict, seconds: float | None, ticket: "OcrTicket | None",
             wait: float | None = None) -> Any:
        """작업 프로세스에서 ``target(*args, **kwargs)``를 돌리고 결과를 돌려준다(부르는 스레드는 기다린다).

        요청이 취소되면 작업 프로세스를 종료하고 `ReadCancelled`. ``seconds``를 넘기면 종료하고 `ReadStopped("READ_TIMEOUT")`.
        작업 프로세스가 죽으면 `ReadStopped("READ_FAILED")`. 함수가 낸 예외는 클래스 이름만 담은 `ReadError`.
        ``wait``: 앞 작업이 끝나기를 기다리는 최대 시간(초, None이면 끝까지). 넘기면 `ReadStopped("READ_BUSY")`.
        """
        import pickle

        from . import ocr_worker

        if not self._calling.acquire(timeout=-1 if wait is None else wait):
            raise ReadStopped("READ_BUSY")
        try:
            self._wait_ready(ticket)
            if ticket is not None and ticket.cancelled():
                raise ReadCancelled()  # 아직 맡기지 않았다: 쉬고 있는 작업 프로세스는 그대로 둔다
            with self._state:
                self._job += 1
                job, process, replies = self._job, self._process, self._replies
            try:
                message = pickle.dumps((job, target, args, kwargs, None if not seconds else seconds + WORKER_SELF_STOP_GRACE_SECONDS),
                                       protocol=pickle.HIGHEST_PROTOCOL)
            except Exception as exc:  # noqa: BLE001 - 넘길 수 없는 인자: 호출한 코드의 오류다(작업 프로세스는 멀쩡하다)
                raise TypeError(f"isolated read arguments cannot be sent: {type(exc).__name__}") from None
            try:
                ocr_worker.send_bytes(process.stdin, message)
            except Exception as exc:  # noqa: BLE001 - 닫힌 통로
                _log.warning("판독 작업을 맡기지 못함: %s", type(exc).__name__)
                self._restart("READ_FAILED")
                raise ReadStopped("READ_FAILED") from None
            started = self._busy_since = time.monotonic()
            try:
                while True:
                    reply = self._next(replies)
                    if ticket is not None and ticket.cancelled():
                        if reply is not None and reply is not self._CLOSED and reply[1] == job:
                            raise ReadCancelled()  # 막 끝났다: 결과만 버린다(작업 프로세스는 멀쩡하다)
                        _log.warning("요청 취소: 실행 중인 판독을 중단함 (%d초째)", int(time.monotonic() - started))
                        self._restart("CANCELLED")
                        raise ReadCancelled()
                    if reply is self._CLOSED:
                        _log.warning("판독 작업 프로세스가 결과 없이 끝남 (%d초째)", int(time.monotonic() - started))
                        self._restart("READ_FAILED")
                        raise ReadStopped("READ_FAILED")
                    if reply is not None:
                        if reply[1] != job:
                            continue
                        if reply[0] == "ok":
                            return reply[2]
                        raise ReadError(str(reply[2]))
                    if seconds and time.monotonic() - started > seconds:
                        _log.warning("판독 시한 초과: 작업 프로세스를 종료함 (%d초)", int(seconds))
                        self._restart("READ_TIMEOUT")
                        raise ReadStopped("READ_TIMEOUT")
            finally:
                self._busy_since = None
        finally:
            self._calling.release()

    def status(self) -> dict[str, Any]:
        with self._state:
            if not self.enabled:
                return {"mode": "thread", "worker": "none"}
            alive = self._process is not None and self._process.poll() is None
            if alive and not self._ready and self._calling.acquire(blocking=False):
                try:  # 맡긴 작업이 없을 때만 기동 완료 알림을 여기서 받아 둔다
                    message = self._replies.get_nowait()
                    self._ready = message is not self._CLOSED and message[0] == "ready"
                except queue.Empty:
                    pass
                finally:
                    self._calling.release()
            busy = self._busy_since
            last = self._last_stop
            return {
                "mode": "process",
                "worker": "down" if not alive else "reading" if busy is not None else "idle" if self._ready else "starting",
                "worker_restarts": self._restarts,
                "worker_stops": dict(self._stops),
                "last_stop": None if last is None else {"code": last[0], "seconds_ago": int(time.monotonic() - last[1])},
            }


_gate = _Gate()
_host = _HostSlots()
_process = _ReadProcess()
#: 문서 판독이 아닌 가벼운 파일 작업(담당자 화면의 원본 쪽 미리보기 렌더링 등)을 위한 두 번째 작업 프로세스.
#: 판독 차례와 무관하게 돌고(판독이 길어도 기다리지 않는다), 모델을 불러오지 않으며, 처음 쓸 때 띄운다. 한 번에 한 건.
_aside = _ReadProcess()

#: 이 문맥에서 맡긴 판독을 작업 스레드로 보내지 않고 호출한 스레드에서 바로 돈다(`inline_reads`).
_inline = contextvars.ContextVar("ocr_gate_inline_reads", default=False)
#: 판독 스레드에서 지금 도는 작업의 자리(`run_isolated`가 취소 여부를 여기서 본다).
_active: "contextvars.ContextVar[OcrTicket | None]" = contextvars.ContextVar("ocr_gate_active_ticket", default=None)


@contextmanager
def inline_reads():
    """서버가 아닌 단일 스레드 명령줄 도구 전용: 이 안에서 맡긴 판독은 호출한 스레드에서 바로 돈다.

    DB 쓰기 예약(BEGIN IMMEDIATE)을 쥔 채 업로드 여러 건을 한 거래로 묶는 도구(합성 시드)가 쓴다. 예약 연결은 그
    스레드의 것이므로 판독(올린 서류 목록 조회 포함)을 다른 스레드로 넘기면 안 된다. 그 도구 프로세스에는 함께 처리할
    다른 요청이 없으므로 멈출 이벤트 루프도 없다. **요청 처리 경로(서버)에서는 쓰지 않는다** — 쓰면 판독 동안 그
    프로세스의 다른 요청이 다시 멈춘다.
    """
    token = _inline.set(True)
    try:
        yield
    finally:
        _inline.reset(token)


def reads_inline() -> bool:
    """지금 문맥이 `inline_reads()` 안인가."""
    return _inline.get()


class OcrTicket:
    """판독 자리 하나. `reserve()`로 받고, `run`으로 판독 한 번을 작업 스레드에서 돌린다."""

    def __init__(self, gate: _Gate) -> None:
        self._gate = gate
        self._lock = threading.Lock()
        self._in_flight = False  # 작업 스레드에 맡긴 판독이 아직 끝나지 않았다(대기 또는 실행 중)
        self._used = False
        self._closed = False
        self._released = False
        self._cleanups: list[Callable[[], None]] = []
        self._started = False   # 판독 스레드가 이 판독을 시작했다(호스트 자리까지 잡았다)
        self._gave_up = False   # 시작하기 전에 대기 시한이 지나 돌려보냈다
        self._cancel = threading.Event()  # 요청이 취소됐다: 격리된 판독이면 작업 프로세스를 종료한다

    def cancelled(self) -> bool:
        """이 자리의 요청이 취소됐는가(격리된 판독을 중단할지 판단하는 데 쓴다)."""
        return self._cancel.is_set()

    def hold_back(self) -> bool:
        """아직 시작하지 않은 판독이면 시작하지 못하게 하고 True. 이미 시작했으면 False(그 판독은 건드리지 않는다)."""
        return self._give_up()

    def _begin(self) -> bool:
        """판독 스레드가 판독을 시작하려 한다. 이미 돌려보냈거나 취소된 요청이면 False(읽지 않는다)."""
        with self._lock:
            if self._gave_up or self._cancel.is_set():
                return False
            self._started = True
            return True

    def _give_up(self) -> bool:
        """대기 시한이 지났다. 아직 시작하지 않았으면 시작하지 못하게 하고 True."""
        with self._lock:
            if self._started:
                return False
            self._gave_up = True
            return True

    def _stop_waiting(self) -> bool:
        """호스트 자리를 기다리는 판독 스레드가 묻는다: 그만 기다려야 하는가."""
        with self._lock:
            return self._gave_up or self._cancel.is_set()

    async def run(self, function: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        """`function(*args, **kwargs)`를 판독 작업 스레드에서 돌리고 결과를 기다린다(자리당 한 번).

        판독은 이벤트 루프 스레드에서 돌지 않는다. 격리가 켜져 있으면 그 안의 `run_isolated` 호출은 작업 프로세스에서
        돌아 GIL을 쥔 C 호출도 이 프로세스를 멈추지 않는다(꺼져 있으면 그 호출 동안의 지연이 남는다).
        차례가 시한 안에 오지 않으면 시작하지 않고 `OcrBusy`. 기다리는 요청이 취소되면 아직 시작하지 않은 판독은
        실행하지 않는다. 이미 시작한 판독은, 격리가 켜져 있으면 작업 프로세스를 종료해 중단하고(`ReadCancelled`가 판독
        스레드에서 난다), 꺼져 있으면 끝까지 돈 뒤 결과를 버린다. 서버 종료가 대기 중인 판독을 버리면 `OcrBusy`.
        """
        with self._lock:
            if self._used or self._closed:
                raise RuntimeError("an OCR ticket runs one read")
            self._used = self._in_flight = True
        if _inline.get():  # 명령줄 도구(inline_reads): 작업 스레드로 넘기지 않고 지금 이 스레드에서 읽는다.
            try:
                return function(*args, **kwargs)
            finally:
                self._done(None)
        context = contextvars.copy_context()

        def job() -> Any:
            token = _active.set(self)
            try:
                return function(*args, **kwargs)
            finally:
                _active.reset(token)

        try:
            future = self._gate.submit(lambda: context.run(job), self)
        except BaseException:
            self._done(None)
            raise
        future.add_done_callback(self._done)
        waiter = asyncio.wrap_future(future)
        try:
            if MAX_QUEUE_WAIT_SECONDS:
                finished, _ = await asyncio.wait({waiter}, timeout=MAX_QUEUE_WAIT_SECONDS)
                # 아직 시작하지 않았다(판독 스레드 차례를 기다리거나 호스트 자리를 기다리는 중): 실행하지 않는다.
                if not finished and (future.cancel() or self._give_up()):
                    _log.warning("OCR 차례 대기 시한 초과: 업로드를 읽지 않고 돌려보냄")
                    raise OcrBusy()
            return await waiter
        except asyncio.CancelledError:
            dropped = future.cancelled()  # 이 요청이 아니라 서버 종료(shutdown)가 대기 중인 판독을 버렸는가
            future.cancel()  # 대기 중이면 실행하지 않는다.
            # 실행 중이면: 격리된 판독은 이 표시를 보고 작업 프로세스를 종료한다. 격리되지 않은 판독은 멈출 수 없어
            # 끝까지 돈다. 어느 쪽이든 판독 스레드가 실제로 끝날 때 _done이 자리를 놓고 파일 정리를 부른다.
            self._cancel.set()
            waiter.cancel()  # 버린 판독의 결과·예외를 아무도 받지 않아도 경고가 남지 않게.
            task = asyncio.current_task()
            if dropped and task is not None and not task.cancelling():
                raise OcrBusy() from None
            if _process.enabled:
                # 격리된 판독은 곧 멈춘다(작업 프로세스 종료). 멈출 때까지 기다렸다가 돌아간다: 호출한 쪽의 정리(업로드 파일
                # 삭제)가 이 요청 안에서, 신청 쓰기 잠금을 쥔 채로 끝난다 — 잠금을 놓은 뒤에 저장소가 바뀌지 않는다.
                deadline = time.monotonic() + _STOP_WAIT_SECONDS
                try:
                    while not future.done() and time.monotonic() < deadline:
                        await asyncio.sleep(_POLL_SECONDS / 5)
                except asyncio.CancelledError:
                    pass  # 다시 취소됐다: 기다리지 않고 돌아간다(정리는 판독이 멈춘 뒤 판독 스레드가 한다)
            raise
        except BaseException:
            future.cancel()
            waiter.cancel()
            raise

    def after_read(self, cleanup: Callable[[], None]) -> None:
        """`cleanup`을 판독이 작업 스레드에서 **실제로 끝난 뒤** 부른다(맡긴 판독이 없거나 이미 끝났으면 지금).

        취소된 요청이 판독 중인 파일을 지우지 않게 한다: 파일 정리는 그 파일을 읽는 스레드가 끝난 다음이다.
        """
        with self._lock:
            if self._in_flight:
                self._cleanups.append(cleanup)
                return
        cleanup()

    def close(self) -> None:
        """요청 처리가 끝났다. 맡긴 판독이 아직 돌고 있으면 자리는 그 판독이 끝날 때 놓는다."""
        with self._lock:
            self._closed = True
            release = not self._in_flight and not self._released
            if release:
                self._released = True
        if release:
            self._gate.release()

    def _done(self, _future: Future | None) -> None:
        """판독이 끝났다(정상·예외·시작 전 취소). 작업 스레드나 취소한 스레드에서 불린다."""
        with self._lock:
            self._in_flight = False
            cleanups, self._cleanups = self._cleanups, []
            release = self._closed and not self._released
            if release:
                self._released = True
        try:
            for cleanup in cleanups:
                try:
                    cleanup()
                except Exception as exc:  # noqa: BLE001 - 버려진 요청의 정리 실패는 기록만 한다(예외 문장 제외).
                    _log.warning("판독 뒤 정리 실패: %s", type(exc).__name__)
        finally:
            if release:
                self._gate.release()


@contextmanager
def reserve():
    """판독 자리를 하나 잡는다. 대기열이 가득하면 `OcrBusy`(503) — 호출하는 쪽은 그 전에 아무것도 저장하지 않는다."""
    ticket = _gate.admit()
    try:
        yield ticket
    finally:
        ticket.close()


def shutdown() -> None:
    """서버 종료: 차례를 기다리는 판독을 버린다(기다리던 요청은 503). 실행 중인 판독은 멈출 수 없어 끝까지 돈다.

    작업 스레드는 프로세스가 끝날 때까지 하나를 그대로 쓴다. 종료 뒤 다시 기동해도(시험) 앞 판독이 끝난 다음에 읽는다.
    """
    _gate.shutdown()


def admitted() -> int:
    """자리를 차지한 업로드 수(대기 + 판독 중 + 취소됐지만 아직 도는 판독). 시험·진단용."""
    return _gate.admitted()


def reading_seconds() -> float | None:
    """지금 판독 중인 문서가 읽기 시작한 뒤 지난 시간(초). 판독 중이 아니면 None. 진단용."""
    return _gate.reading_seconds()


# ================================================================ 실행 격리 (11-28)


def start_isolation(*, preload: bool = True) -> str:
    """서버 기동 때 한 번 부른다. 판독 작업 프로세스를 띄우고 실행 방식을 돌려준다: ``"process"`` | ``"thread"``.

    ``OCR_READ_ISOLATION=thread``이면 띄우지 않는다(전처럼 판독 스레드에서 읽는다). 작업 프로세스는 기동하면서 모델을
    불러오므로(``preload``), 격리를 켠 서버 프로세스는 모델을 직접 불러올 필요가 없다. 부르지 않은 프로세스(시험·도구)는
    격리 없이 돈다.
    """
    mode = os.environ.get(ISOLATION_ENV, "").strip().lower() or "process"
    if mode == "thread":
        _log.warning("%s=thread: 판독을 서버 프로세스의 스레드에서 실행합니다(실행 중 취소·강제 시한·호스트 상한 없음)", ISOLATION_ENV)
        return "thread"
    if mode != "process":
        _log.warning("%s 값을 알 수 없어 process로 실행합니다", ISOLATION_ENV)
    _process.start(preload)
    return "process"


def stop_isolation() -> None:
    """서버 종료: 판독 작업 프로세스를 끝낸다(읽는 중이어도 종료시킨다 — 그 요청은 이미 끝났거나 취소됐다)."""
    _process.stop()
    _aside.stop()


async def close_isolation(seconds: float = 5.0) -> None:
    """서버 종료 훅에서 부른다: `stop_isolation` 뒤, 취소된 요청들이 자기 정리를 마칠 때까지 잠깐 기다린다.

    종료 대기 시한이 있는 서버(`--timeout-graceful-shutdown`)는 시한이 지나면 진행 중인 요청을 취소하고 곧바로 이 훅으로
    온다. 취소된 업로드는 판독이 멈춘 뒤 자기 파일과 저널 항목을 지우는데, 그러려면 이벤트 루프가 조금 더 돌아야 한다
    (훅이 끝나면 uvicorn은 프로세스를 바로 끝낸다). 격리된 판독은 작업 프로세스 종료로 곧 멈추므로 보통 0.1초 안에 끝난다.
    ``seconds`` 안에 끝나지 않은 정리(격리를 끈 서버의 멈출 수 없는 판독 등)는 기다리지 않는다 — 다음 기동의 복구가 한다.
    """
    was_isolated = _process.enabled
    stop_isolation()
    deadline = time.monotonic() + (seconds if was_isolated else 0)
    while _gate.admitted() and time.monotonic() < deadline:
        await asyncio.sleep(_POLL_SECONDS / 5)


def isolated() -> bool:
    """이 프로세스가 판독을 작업 프로세스에서 돌리는가."""
    return _process.enabled


def _target(function: Callable[..., Any]) -> str:
    from . import ocr_worker

    target = f"{function.__module__}:{function.__qualname__}"
    try:
        found = ocr_worker.resolve(target)
    except Exception:  # noqa: BLE001
        found = None
    if found is not function:
        raise TypeError("an isolated read must be a module-level function")
    return target


def run_isolated(function: Callable[..., Any], /, *args: Any, seconds: float | None = None, **kwargs: Any) -> Any:
    """올린 파일을 여는 함수 하나를 부른다. 격리가 켜져 있으면 작업 프로세스에서, 아니면 이 자리에서.

    판독 스레드에서(`OcrTicket.run`으로 맡긴 함수 안에서) 부른다. 이벤트 루프에서 부르면 결과를 기다리는 동안 루프가
    멈춘다. ``function``은 모듈 최상위 함수이고 인자·결과는 다른 프로세스로 넘길 수 있는 값이어야 한다(경로 문자열,
    서류 종류, 판독 결과). ``seconds``: 격리된 실행의 강제 시한(넘기면 작업 프로세스를 종료하고 `ReadStopped`).

    격리된 실행에서 나는 예외: `ReadCancelled`(요청 취소로 중단), `ReadStopped`(시한 초과·작업 프로세스 종료),
    `ReadError`(함수가 낸 예외, 클래스 이름만). 격리가 꺼져 있으면 함수의 예외가 그대로 난다.
    """
    if not _process.enabled:
        return function(*args, **kwargs)
    return _process.call(_target(function), args, kwargs, seconds, _active.get())


def run_isolated_aside(function: Callable[..., Any], /, *args: Any, seconds: float, **kwargs: Any) -> Any:
    """문서 판독이 **아닌** 가벼운 파일 작업을 부른다(예: 담당자 화면의 원본 쪽 미리보기 렌더링). 요청 스레드에서 부른다.

    신청자가 올린 파일을 서버 프로세스에서 렌더링하면 복잡한 쪽 하나가 그 시간만큼 서버를 멈춘다(GIL). 격리가 켜져
    있으면 판독용과 별개인 두 번째 작업 프로세스에서 돌린다: 판독 차례를 기다리지 않고, 판독 자리(대기 상한)도 쓰지
    않는다. 한 번에 한 건이고 ``seconds``를 넘기면 그 프로세스를 종료한다(`ReadStopped`). 모델은 불러오지 않는다.
    격리가 꺼져 있으면 이 자리에서 그대로 부른다. 예외는 `run_isolated`와 같다(요청 취소는 감지하지 않는다).
    앞선 작업이 ``seconds`` 안에 끝나지 않으면 기다리지 않고 `ReadStopped("READ_BUSY")`(요청 스레드를 오래 붙잡지 않는다).
    """
    if not _process.enabled:
        return function(*args, **kwargs)
    target = _target(function)
    with _aside._state:
        if not _aside.enabled:
            _aside.start(False)
    return _aside.call(target, args, kwargs, seconds, None, wait=seconds)


def status() -> dict[str, Any]:
    """판독 실행 상태(개수와 상태 이름만, 문서·경로 정보 없음). `/api/health`가 쓴다."""
    reading = _gate.reading_seconds()
    admitted = _gate.admitted()
    return {
        **_process.status(),
        "aside_worker_restarts": _aside._restarts if _aside.enabled else 0,
        "reading": reading is not None,
        "reading_seconds": None if reading is None else int(reading),
        "admitted": admitted,
        "waiting": max(0, admitted - (1 if reading is not None else 0)),
        "max_waiting": MAX_WAITING_READS,
        "queue_wait_seconds": MAX_QUEUE_WAIT_SECONDS,
        "host_max_reads": MAX_HOST_READS if _process.enabled else None,
    }


class ClientGone(HTTPException):
    """요청을 보낸 쪽이 연결을 끊었다. 응답은 전달되지 않는다(기록용 상태 코드 499)."""

    def __init__(self) -> None:
        super().__init__(499, "요청이 취소되었습니다.")


async def unless_disconnected(request: Any, work: Any, ticket: "OcrTicket | None" = None) -> Any:
    """``work``(코루틴)를 돌리다가 요청을 보낸 쪽이 연결을 끊으면, **아직 판독을 시작하지 않은** 처리를 취소한다.

    uvicorn은 연결이 끊겨도 핸들러를 취소하지 않는다. 그래서 신청자가 창을 닫은 업로드도 차례가 오면 읽고 저장했다.
    이 함수는 요청 본문을 다 받은 뒤의 ASGI 수신 채널에서 연결 종료를 기다린다. ``request``가 None이면 그대로 돌린다.

    - ``ticket``의 판독이 **아직 시작 전**이면(판독 차례·호스트 자리를 기다리는 중, 본문을 저장소에 놓는 중) 처리를 취소한다:
      읽지 않고, 아무것도 저장하지 않는다. `ClientGone`(기록용 499).
    - **이미 시작한 판독은 끝까지 읽고 저장한다**(전과 같다). 신청 화면은 응답을 120초 기다린 뒤 포기하고 '서버의 처리
      결과를 먼저 확인'하도록 만들어져 있어서, 차례를 기다린 문서나 오래 걸리는 문서는 화면이 포기한 뒤에 저장이 끝난다.
      여기서 그 판독을 중단하면 그런 문서는 몇 번을 올려도 저장되지 않는다. 판독이 차지하는 시간은 강제 시한
      (`limits.MAX_READ_WALL_SECONDS`)으로 묶여 있다.
      환경변수 `OCR_DISCONNECT_STOPS_READ=1`이면 시작한 판독도 중단한다(격리된 판독은 실제로 멈추고, 저장하지 않는다).
      그렇게 운영하려면 신청 화면의 응답 대기 시한을 서버의 대기 시한 + 판독 강제 시한보다 길게 맞춰야 한다.
    - 이미 저장(커밋)을 마친 뒤의 연결 종료는 아무것도 바꾸지 않는다.
    앞단 프록시가 연결 종료를 전달하지 않으면 감지하지 못한다(그때는 전처럼 끝까지 처리한다).
    """
    if request is None:
        return await work
    task = asyncio.ensure_future(work)

    async def gone() -> None:
        while (await request.receive()).get("type") != "http.disconnect":
            pass

    watcher = asyncio.ensure_future(gone())
    try:
        await asyncio.wait({task, watcher}, return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            return task.result()
        if not (STOP_STARTED_READ_ON_DISCONNECT or ticket is None or ticket.hold_back()):
            _log.warning("요청을 보낸 쪽이 연결을 끊음: 이미 시작한 판독은 끝까지 읽고 저장함")
            return await task
        _log.warning("요청을 보낸 쪽이 연결을 끊음: 진행 중인 업로드 처리를 취소함")
        task.cancel()
        await asyncio.wait({task})
        if not task.cancelled() and task.exception() is None:
            return task.result()  # 취소가 닿기 전에 이미 끝났다(저장됨)
        raise ClientGone()
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.wait({task})
        raise
    finally:
        watcher.cancel()
