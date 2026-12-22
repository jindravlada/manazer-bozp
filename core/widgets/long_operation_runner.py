"""Společný runner dlouhých operací mimo GUI vlákno.

Worker smí:

- číst čistý vstupní snapshot (běžné Python objekty, cesty, primitiva),
- volat metody ``LongOperationContext`` (fáze, progress, cancel token),
- vracet běžný Python objekt signálem,
- otevřít **vlastní** SQLAlchemy session ve svém vlákně, pokud ji po sobě zavře.

Worker nesmí:

- sahat na Qt widgety, Qt modely patřící GUI ani jiné QObject s afinitou GUI vlákna,
- dostat živou SQLAlchemy session z hlavního vlákna,
- volat ``QThread.terminate()``.

GUI vlákno zůstává odpovědné za widgety, tabulky, stromy a následnou
``ChunkedUiPump``. Runner **nespouští** UI pumpu sám.

Zrušitelná fáze: worker kontroluje ``is_cancel_requested()`` / ``check_cancel()``.
Atomická fáze: token se z workeru jeví jako neaktivní; dialog zakáže Zrušit
a zavření. Po opuštění atomicity platí další nahlášená fáze.

Příklad návaznosti bez doménového kódu::

    runner.start(work, snapshot)
    runner.succeeded.connect(lambda rows: pump.start(rows, fill_batch))
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from enum import Enum
from typing import Any

import shiboken6
from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QMetaObject,
    QObject,
    Qt,
    QThread,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

LongOperationWork = Callable[["LongOperationContext", Any], Any]


class LongOperationState(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    CANCELLING = "cancelling"
    FINISHED = "finished"


class LongOperationCancelled(Exception):
    """Kooperativní zrušení workeru. Runner ho hlásí jako cancelled, ne failed."""


class LongOperationContext:
    """Reportér fází pro worker. Nesmí držet odkaz na dialog ani widgety."""

    def __init__(
        self,
        *,
        worker: "_LongOperationWorker",
        cancel_event: threading.Event,
        generation: int,
    ) -> None:
        self._worker = worker
        self._cancel_event = cancel_event
        self._generation = generation
        self._atomic = False

    def set_phase(
        self,
        text: str,
        *,
        indeterminate: bool = False,
        atomic: bool = False,
    ) -> None:
        """Nastaví text fáze. ``atomic=True`` dočasně skryje zrušení."""
        self._atomic = bool(atomic)
        self._worker.phase_changed.emit(
            self._generation,
            str(text),
            bool(indeterminate),
            bool(atomic),
        )

    def set_progress(self, current: int, total: int) -> None:
        """Určitý průběh ``current / total``. Přepne dialog z neurčitého baru."""
        self._worker.progress_changed.emit(
            self._generation,
            int(current),
            int(total),
        )

    def set_status(self, text: str) -> None:
        """Doplňkový stavový text (obecné, bez doménové logiky)."""
        self._worker.status_changed.emit(self._generation, str(text))

    def is_cancel_requested(self) -> bool:
        """True jen mimo atomickou fázi, pokud uživatel požádal o zrušení."""
        if self._atomic:
            return False
        return self._cancel_event.is_set()

    def check_cancel(self) -> None:
        """Vyvolá ``LongOperationCancelled``, pokud je zrušení právě povoleno."""
        if self.is_cancel_requested():
            raise LongOperationCancelled()


class _LongOperationWorker(QObject):
    phase_changed = Signal(int, str, bool, bool)
    progress_changed = Signal(int, int, int)
    status_changed = Signal(int, str)
    succeeded = Signal(int, object)
    cancelled = Signal(int)
    failed = Signal(int, str)

    def __init__(
        self,
        *,
        work: LongOperationWork,
        snapshot: Any,
        cancel_event: threading.Event,
        generation: int,
        request_shutdown: Callable[[], None],
    ) -> None:
        super().__init__()
        self._work = work
        self._snapshot = snapshot
        self._cancel_event = cancel_event
        self._generation = generation
        self._request_shutdown = request_shutdown

    def run(self) -> None:
        context = LongOperationContext(
            worker=self,
            cancel_event=self._cancel_event,
            generation=self._generation,
        )
        emitted = False
        try:
            try:
                result = self._work(context, self._snapshot)
            except LongOperationCancelled:
                self.cancelled.emit(self._generation)
                emitted = True
                return
            except Exception as exc:
                logger.exception(
                    "Dlouhá operace selhala (generation=%s).",
                    self._generation,
                )
                self.failed.emit(self._generation, _user_message(exc))
                emitted = True
                return
            self.succeeded.emit(self._generation, result)
            emitted = True
        finally:
            # BaseException se nesmí spolknout. Úklid se jen zařadí a výjimka jde dál.
            if not emitted:
                self._request_shutdown()


def _user_message(exc: BaseException) -> str:
    text = str(exc).strip()
    if text:
        return text
    return "Operace selhala."


def _watch_runner_destroyed(runner: "LongOperationRunner") -> None:
    """Callable bez příjemce. Metoda runneru by se v jeho destruktoru nevolala."""

    def _on_destroyed(*_args: object) -> None:
        runner._cancel_event.set()
        if runner._open is not None:
            runner._open.runner = None
        if runner._state in {
            LongOperationState.RUNNING,
            LongOperationState.CANCELLING,
        }:
            runner._schedule_shutdown()
        runner._restore_blocked_widgets()

    runner.destroyed.connect(_on_destroyed)


# Wrapper držíme, dokud C++ objekt nezanikne a GUI neuvolní odkaz.
# Trvalá sada by držela i snímek operace.
_RETIRED: list[QObject] = []


def _retire(obj: QObject) -> None:
    """Drží wrapper jen přes deleteLater. Uvolnění není v destruktoru."""
    _RETIRED.append(obj)


def _reap_retired() -> None:
    _RETIRED[:] = [obj for obj in _RETIRED if shiboken6.isValid(obj)]


def _delete_now(obj: QObject | None) -> None:
    """Jedno deleteLater a jeho okamžité doručení. Ostatní objekty se nemažou."""
    if obj is None or not shiboken6.isValid(obj):
        return
    _retire(obj)
    obj.deleteLater()
    application = QCoreApplication.instance()
    if application is not None:
        application.sendPostedEvents(obj, int(QEvent.Type.DeferredDelete))


def _finalize_operation(operation: _OpenOperation) -> None:
    try:
        _delete_now(operation.shutdown)
        _delete_now(operation.thread)
        _reap_retired()
        runner = operation.runner
        if runner is not None and shiboken6.isValid(runner):
            runner._complete_operation()
    finally:
        _forget_thread(operation.thread)
        operation.done.set()


class _OpenOperation:
    def __init__(
        self,
        runner: "LongOperationRunner",
        thread: QThread,
        shutdown: "_WorkerThreadShutdown",
        cancel_event: threading.Event,
    ) -> None:
        self.runner: LongOperationRunner | None = runner
        self.thread = thread
        self.shutdown = shutdown
        self.cancel_event = cancel_event
        self.atomic = False
        self.done = threading.Event()


_OPEN: list[_OpenOperation] = []
_quit_hook_apps: set[int] = set()
_draining_quit = False


def _forget_thread(thread: QObject | None) -> None:
    if thread is None:
        return
    _OPEN[:] = [item for item in _OPEN if item.thread is not thread]


def _threads_still_running() -> bool:
    running = False
    for item in list(_OPEN):
        thread = item.thread
        if shiboken6.isValid(thread) and thread.isRunning():
            running = True
            continue
        if not shiboken6.isValid(thread):
            _forget_thread(thread)
    return running


def _request_stop_for_quit() -> None:
    for item in list(_OPEN):
        runner = item.runner
        runner_alive = runner is not None and shiboken6.isValid(runner)
        atomic = bool(item.atomic)
        if runner_alive and runner is not None and runner.is_atomic():
            atomic = True
        if not atomic:
            if runner_alive and runner is not None and runner.is_running():
                runner.request_cancel()
            else:
                item.cancel_event.set()
        shutdown = item.shutdown
        if shiboken6.isValid(shutdown):
            QMetaObject.invokeMethod(
                shutdown,
                "shutdown",
                Qt.ConnectionType.QueuedConnection,
            )


def _drain_operations_on_quit() -> None:
    """Počká, až workery doběhnou. Vlákna se neukončují násilně."""
    global _draining_quit
    if _draining_quit:
        return
    _draining_quit = True
    try:
        _request_stop_for_quit()
        if not any(not item.done.is_set() for item in _OPEN) and not _threads_still_running():
            return
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(15)

        def _check() -> None:
            pending = any(not item.done.is_set() for item in _OPEN)
            if not pending and not _threads_still_running():
                loop.quit()

        timer.timeout.connect(_check)
        timer.start()
        _check()
        if any(not item.done.is_set() for item in _OPEN) or _threads_still_running():
            loop.exec()
        timer.stop()
    finally:
        _draining_quit = False


class _ThreadWatcher(QObject):
    """Žije ve vlákně rozhraní a pustí záznam operace, i když runner už neexistuje."""

    @Slot()
    def on_finished(self) -> None:
        thread = self.sender()
        operation = next((item for item in _OPEN if item.thread is thread), None)
        if operation is None or operation.done.is_set():
            return
        QTimer.singleShot(0, self, lambda op=operation: _finalize_operation(op))


_thread_watcher: _ThreadWatcher | None = None


def _ensure_quit_hook() -> _ThreadWatcher:
    global _thread_watcher
    application = QCoreApplication.instance()
    if application is None:
        raise RuntimeError("Dlouhá operace vyžaduje QCoreApplication.")
    key = id(application)
    if key not in _quit_hook_apps:
        application.aboutToQuit.connect(_drain_operations_on_quit)
        _quit_hook_apps.add(key)
    if _thread_watcher is None or not shiboken6.isValid(_thread_watcher):
        _thread_watcher = _ThreadWatcher(application)
    return _thread_watcher


class _WorkerThreadShutdown(QObject):
    """Smaže worker v jeho vlákně a teprve potom toto vlákno ukončí."""

    def __init__(self, worker: _LongOperationWorker) -> None:
        super().__init__()
        self._worker: _LongOperationWorker | None = worker
        self._started = False

    @Slot()
    def shutdown(self) -> None:
        if self._started:
            return
        self._started = True
        worker = self._worker
        self._worker = None
        if worker is not None and shiboken6.isValid(worker):
            _retire(worker)
            worker.deleteLater()
            QCoreApplication.sendPostedEvents(
                worker,
                int(QEvent.Type.DeferredDelete),
            )
        thread = self.thread()
        application = QCoreApplication.instance()
        if application is not None and thread is not None:
            gui_thread = application.thread()
            if gui_thread is not None and gui_thread is not thread:
                self.moveToThread(gui_thread)
        if thread is not None:
            thread.quit()


class LongOperationRunner(QObject):
    """Řídí QThread, výsledek, výjimky, zrušení, reentranci a cleanup.

    Veřejné signály (vzájemně vylučující outcome, poté právě jedno ``finished``):

    - ``started`` — operace přijata a vlákno spuštěno
    - ``phase_changed(text, indeterminate, atomic)``
    - ``progress_changed(current, total)``
    - ``status_changed(text)`` — volitelný doplňkový stav
    - ``succeeded(result)`` — doménové dokončení workeru
    - ``cancelled`` — uživatelské zrušení (není chyba)
    - ``failed(message)`` — uživatelský text bez tracebacku
    - ``finished`` — cleanup QThread dokončen (až po outcome)

    ``succeeded`` / ``cancelled`` / ``failed`` nedorazí současně. ``finished``
    nepřijde vícekrát pro jednu generaci. Runner nepředpokládá UI pumpu.
    """

    started = Signal()
    phase_changed = Signal(str, bool, bool)
    progress_changed = Signal(int, int)
    status_changed = Signal(str)
    succeeded = Signal(object)
    cancelled = Signal()
    failed = Signal(str)
    finished = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = LongOperationState.IDLE
        self._generation = 0
        self._cancel_event = threading.Event()
        self._atomic = False
        self._outcome_emitted = False
        self._thread: QThread | None = None
        self._worker: _LongOperationWorker | None = None
        self._shutdown: _WorkerThreadShutdown | None = None
        self._open: _OpenOperation | None = None
        self._blocked: list[tuple[QWidget, bool]] = []
        _watch_runner_destroyed(self)

    @property
    def state(self) -> LongOperationState:
        return self._state

    def is_running(self) -> bool:
        return self._state in {
            LongOperationState.RUNNING,
            LongOperationState.CANCELLING,
        }

    def is_atomic(self) -> bool:
        return bool(self._atomic) and self.is_running()

    def start(
        self,
        work: LongOperationWork,
        snapshot: Any = None,
        *,
        blocked_widgets: Sequence[QWidget] | None = None,
    ) -> bool:
        """Spustí ``work(context, snapshot)`` ve vlastním vlákně.

        Vrací False, pokud už operace běží (druhý thread nevznikne).
        """
        if self.is_running():
            return False

        self._generation += 1
        self._cancel_event = threading.Event()
        self._atomic = False
        self._outcome_emitted = False
        self._state = LongOperationState.RUNNING
        self._block_widgets(blocked_widgets)

        generation = self._generation
        thread = QThread()
        shutdown_holder: dict[str, _WorkerThreadShutdown | None] = {"obj": None}

        def _request_shutdown() -> None:
            current = shutdown_holder["obj"]
            if current is not None and shiboken6.isValid(current):
                QMetaObject.invokeMethod(
                    current,
                    "shutdown",
                    Qt.ConnectionType.QueuedConnection,
                )

        worker = _LongOperationWorker(
            work=work,
            snapshot=snapshot,
            cancel_event=self._cancel_event,
            generation=generation,
            request_shutdown=_request_shutdown,
        )
        shutdown = _WorkerThreadShutdown(worker)
        shutdown_holder["obj"] = shutdown
        worker.moveToThread(thread)
        shutdown.moveToThread(thread)

        queued = Qt.ConnectionType.QueuedConnection
        watcher = _ensure_quit_hook()
        thread.started.connect(worker.run, Qt.ConnectionType.DirectConnection)
        worker.phase_changed.connect(self._on_worker_phase, queued)
        worker.progress_changed.connect(self._on_worker_progress, queued)
        worker.status_changed.connect(self._on_worker_status, queued)
        worker.succeeded.connect(self._on_worker_succeeded, queued)
        worker.cancelled.connect(self._on_worker_cancelled, queued)
        worker.failed.connect(self._on_worker_failed, queued)
        thread.finished.connect(watcher.on_finished, queued)

        self._thread = thread
        self._worker = worker
        self._shutdown = shutdown
        operation = _OpenOperation(self, thread, shutdown, self._cancel_event)
        self._open = operation
        _OPEN.append(operation)
        thread.start()
        self.started.emit()
        return True

    def request_cancel(self) -> None:
        """Nastaví cancellation token. Během atomické fáze se požadavek ignoruje."""
        if not self.is_running():
            return
        if self._atomic:
            return
        self._cancel_event.set()
        self._state = LongOperationState.CANCELLING

    def _on_worker_phase(
        self,
        generation: int,
        text: str,
        indeterminate: bool,
        atomic: bool,
    ) -> None:
        if generation != self._generation or self._outcome_emitted:
            return
        self._atomic = bool(atomic)
        if self._open is not None:
            self._open.atomic = bool(atomic)
        self.phase_changed.emit(text, bool(indeterminate), bool(atomic))

    def _on_worker_progress(self, generation: int, current: int, total: int) -> None:
        if generation != self._generation or self._outcome_emitted:
            return
        self.progress_changed.emit(int(current), int(total))

    def _on_worker_status(self, generation: int, text: str) -> None:
        if generation != self._generation or self._outcome_emitted:
            return
        self.status_changed.emit(str(text))

    def _on_worker_succeeded(self, generation: int, result: object) -> None:
        self._emit_outcome(generation, "succeeded", result)

    def _on_worker_cancelled(self, generation: int) -> None:
        self._emit_outcome(generation, "cancelled", None)

    def _on_worker_failed(self, generation: int, message: str) -> None:
        self._emit_outcome(generation, "failed", message)

    def _emit_outcome(self, generation: int, kind: str, payload: object) -> None:
        if generation != self._generation or self._outcome_emitted:
            return
        self._outcome_emitted = True
        self._atomic = False
        if kind == "succeeded":
            self.succeeded.emit(payload)
        elif kind == "cancelled":
            self.cancelled.emit()
        else:
            self.failed.emit(str(payload))
        if shiboken6.isValid(self):
            self._schedule_shutdown()

    def _schedule_shutdown(self) -> None:
        """Zařadí jediné smazání workeru do jeho vlákna. Z GUI se na něj nečeká."""
        shutdown = self._shutdown
        if shutdown is None or not shiboken6.isValid(shutdown):
            return
        QMetaObject.invokeMethod(
            shutdown,
            "shutdown",
            Qt.ConnectionType.QueuedConnection,
        )

    def _complete_operation(self) -> None:
        """Doručí ``finished`` až po smazání vlákna. Nezávisí na ``sender()``."""
        if self._state in {LongOperationState.IDLE, LongOperationState.FINISHED}:
            return
        _forget_thread(self._thread)
        self._worker = None
        self._shutdown = None
        self._thread = None
        if self._open is not None:
            self._open.runner = None
            self._open = None
        self._state = LongOperationState.FINISHED
        self._atomic = False
        self._restore_blocked_widgets()
        self.finished.emit()

    def _block_widgets(self, widgets: Sequence[QWidget] | None) -> None:
        self._restore_blocked_widgets()
        stored: list[tuple[QWidget, bool]] = []
        for widget in widgets or ():
            stored.append((widget, widget.isEnabled()))
            widget.setEnabled(False)
        self._blocked = stored

    def _restore_blocked_widgets(self) -> None:
        blocked = self._blocked
        self._blocked = []
        for widget, was_enabled in blocked:
            if shiboken6.isValid(widget):
                widget.setEnabled(was_enabled)
