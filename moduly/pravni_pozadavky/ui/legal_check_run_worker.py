"""Vlákno automatické kontroly změn.

Výsledek workeru jde do GUI výhradně přes ``Qt.QueuedConnection``. Widgety sahá
jen dialog v GUI vlákně. Worker se maže ve svém vlákně, vlákno a shutdown
jedním ``deleteLater`` ve vlákně GUI. Python wrapper zůstane, dokud C++ objekt
skutečně nezanikne.

``LongOperationRunner`` se nepoužívá přímo. Kontrola změn má jiné signály průběhu
a stav ``CHECK_RUN_ERROR`` musí zůstat výsledkem ``finished``, ne ``failed``.
"""

from __future__ import annotations

import logging
import threading
from datetime import date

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

from core.services.application_log import ensure_application_file_logging
from moduly.pravni_pozadavky.constants import (
    CHECK_RUN_CANCELLED,
    CHECK_RUN_COMPLETED,
    CHECK_RUN_ERROR,
)
from moduly.pravni_pozadavky.sluzby.legal_check_run_service import legal_check_run_service

logger = logging.getLogger(__name__)

_ACTIVE_RUNNERS: set[LegalCheckRunThreadRunner] = set()
# Wrapper držíme jen přes deleteLater. Sběrač ho nesmí smazat dřív.
_RETAINED: list[QObject] = []
_quit_hook_apps: set[int] = set()
_draining_quit = False


def active_legal_check_runner_count() -> int:
    """Počet runnerů, jejichž vlákno ještě nedokončilo cleanup."""
    return len(_ACTIVE_RUNNERS)


def retained_legal_check_wrapper_count() -> int:
    """Počet wrapperů čekajících na dokončení deleteLater."""
    _reap_invalid_wrappers()
    return len(_RETAINED)


def _retain(obj: QObject) -> None:
    if obj not in _RETAINED:
        _RETAINED.append(obj)


def _release_retained(obj: QObject) -> None:
    try:
        _RETAINED.remove(obj)
    except ValueError:
        return


def _reap_invalid_wrappers() -> None:
    _RETAINED[:] = [obj for obj in _RETAINED if shiboken6.isValid(obj)]


def _hold_until_destroyed(obj: QObject) -> None:
    """Jedno podržení wrapperu. Uvolnění je až po destruktoru, ve vlákně GUI."""
    if not shiboken6.isValid(obj) or obj in _RETAINED:
        return
    _retain(obj)

    def _drop_later(*_args: object, target: QObject = obj) -> None:
        QTimer.singleShot(0, lambda target=target: _release_retained(target))

    obj.destroyed.connect(_drop_later)


def _ensure_quit_hook() -> None:
    application = QCoreApplication.instance()
    if application is None:
        return
    key = id(application)
    if key in _quit_hook_apps:
        return
    application.aboutToQuit.connect(_drain_runners_on_quit)
    _quit_hook_apps.add(key)


def _drain_runners_on_quit() -> None:
    """Zruší běžící kontrolu a počká na úklid. Vlákno se neukončuje násilně."""
    global _draining_quit
    if _draining_quit:
        return
    _draining_quit = True
    try:
        for runner in list(_ACTIVE_RUNNERS):
            if not shiboken6.isValid(runner):
                _ACTIVE_RUNNERS.discard(runner)
                continue
            if not runner._outcome_emitted:
                runner.request_cancel()
        if not _ACTIVE_RUNNERS and not _any_tracked_thread_running():
            return
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(15)

        def _check() -> None:
            if not _ACTIVE_RUNNERS and not _any_tracked_thread_running():
                loop.quit()

        timer.timeout.connect(_check)
        timer.start()
        _check()
        if _ACTIVE_RUNNERS or _any_tracked_thread_running():
            loop.exec()
        timer.stop()
    finally:
        _draining_quit = False


def _any_tracked_thread_running() -> bool:
    running = False
    for runner in list(_ACTIVE_RUNNERS):
        if not shiboken6.isValid(runner):
            _ACTIVE_RUNNERS.discard(runner)
            continue
        if runner.is_thread_running():
            running = True
    return running


class LegalCheckRunWorker(QObject):
    progress = Signal(int, int, str)
    status = Signal(str)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        *,
        period_from: date,
        period_to: date,
        cancel_event: threading.Event,
        request_shutdown,
    ) -> None:
        super().__init__()
        self._period_from = period_from
        self._period_to = period_to
        self._cancel_event = cancel_event
        self._request_shutdown = request_shutdown

    def run(self) -> None:
        emitted = False
        try:
            try:
                result = legal_check_run_service.run_automatic_check(
                    period_from=self._period_from,
                    period_to=self._period_to,
                    on_status=self.status.emit,
                    on_progress=self.progress.emit,
                    is_cancelled=self._is_cancelled,
                )
            except ValueError as exc:
                self._log_failure(exc)
                self.failed.emit(str(exc))
                emitted = True
                return
            except Exception as exc:
                self._log_failure(exc)
                self.failed.emit(str(exc))
                emitted = True
                return

            if result.run.status == CHECK_RUN_CANCELLED:
                self.cancelled.emit()
                emitted = True
                return
            if result.run.status == CHECK_RUN_COMPLETED:
                self.finished.emit(result)
                emitted = True
                return
            if result.run.status == CHECK_RUN_ERROR:
                self.finished.emit(result)
                emitted = True
                return

            self.failed.emit("Kontrola změn skončila v neočekávaném stavu.")
            emitted = True
        finally:
            # BaseException se nesmí spolknout. Úklid se jen zařadí a výjimka jde dál.
            if not emitted:
                self._request_shutdown()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def _is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def _log_failure(self, exc: BaseException) -> None:
        try:
            ensure_application_file_logging()
            logger.error(
                "Kontrola změn právních předpisů selhala.",
                exc_info=exc,
            )
        except Exception:
            return


class _WorkerThreadShutdown(QObject):
    """Ukončí vlákno až poté, co je worker smazán ve svém vlastním vlákně."""

    def __init__(self, worker: LegalCheckRunWorker) -> None:
        super().__init__()
        self._worker: LegalCheckRunWorker | None = worker
        self._started = False

    @Slot()
    def shutdown(self) -> None:
        if self._started:
            return
        self._started = True
        worker = self._worker
        self._worker = None
        if worker is not None and shiboken6.isValid(worker):
            _retain(worker)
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


class LegalCheckRunThreadRunner(QObject):
    """Řídí QThread kontroly změn, doručení výsledku a cleanup.

    Veřejné signály ``status``, ``progress``, ``finished``, ``failed`` a
    ``cancelled`` se emitují v GUI vlákně. ``cleanup_finished`` přijde jednou,
    až vlákno skutečně skončí.
    """

    status = Signal(str)
    progress = Signal(int, int, str)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    cleanup_finished = Signal()
    _deliver_cleanup = Signal()
    _shutdown_requested = Signal()

    def __init__(
        self,
        *,
        period_from: date,
        period_to: date,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        _ensure_quit_hook()
        self._cancel_event = threading.Event()
        self._outcome_emitted = False
        self._deletion_scheduled = False
        self._cleanup_finished = False
        self._ui_released = False
        self._started = False
        self._thread = QThread()
        self._thread.setObjectName("legal-check-run")
        self._worker = LegalCheckRunWorker(
            period_from=period_from,
            period_to=period_to,
            cancel_event=self._cancel_event,
            request_shutdown=self._queue_shutdown,
        )
        self._shutdown = _WorkerThreadShutdown(self._worker)
        self._worker.moveToThread(self._thread)
        self._shutdown.moveToThread(self._thread)
        self._wire(self._thread, self._worker, self._shutdown)
        self.destroyed.connect(self._on_destroyed)

    @property
    def worker(self) -> LegalCheckRunWorker | None:
        return self._worker

    @property
    def deletion_scheduled(self) -> bool:
        return self._deletion_scheduled

    def is_thread_running(self) -> bool:
        thread = self._thread
        return (
            thread is not None
            and shiboken6.isValid(thread)
            and thread.isRunning()
        )

    def _queue_shutdown(self) -> None:
        shutdown = self._shutdown
        if shutdown is not None and shiboken6.isValid(shutdown):
            QMetaObject.invokeMethod(
                shutdown,
                "shutdown",
                Qt.ConnectionType.QueuedConnection,
            )
            return
        self._quit_thread()

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        _ACTIVE_RUNNERS.add(self)
        thread = self._thread
        if thread is not None:
            thread.start()

    def request_cancel(self) -> None:
        """Nastaví cancellation token. Lze volat z GUI vlákna opakovaně."""
        self._cancel_event.set()

    def release_ui(self) -> None:
        """Odpojí dialog. Běžící kontrolu zruší, hotový výsledek už nemění."""
        if self._ui_released:
            return
        self._ui_released = True
        if self._outcome_emitted:
            return
        self.request_cancel()
        for signal in (
            self.status,
            self.progress,
            self.finished,
            self.failed,
            self.cancelled,
        ):
            try:
                signal.disconnect()
            except (RuntimeError, TypeError):
                continue

    def wait(self, msecs: int = -1) -> bool:
        """Počká na vlákno. Z GUI vlákna se nesmí volat: cleanup potřebuje jeho smyčku."""
        thread = self._thread
        if thread is None:
            return True
        if msecs < 0:
            return thread.wait()
        return thread.wait(msecs)

    def _wire(
        self,
        thread: QThread,
        worker: LegalCheckRunWorker,
        shutdown: _WorkerThreadShutdown,
    ) -> None:
        queued = Qt.ConnectionType.QueuedConnection
        thread.started.connect(worker.run, Qt.ConnectionType.DirectConnection)
        worker.status.connect(self._relay_status, queued)
        worker.progress.connect(self._relay_progress, queued)
        worker.finished.connect(self._on_worker_finished, queued)
        worker.failed.connect(self._on_worker_failed, queued)
        worker.cancelled.connect(self._on_worker_cancelled, queued)
        worker.destroyed.connect(self._on_worker_destroyed, queued)
        self._deliver_cleanup.connect(self._schedule_worker_deletion, queued)
        self._shutdown_requested.connect(shutdown.shutdown, queued)
        thread.finished.connect(self._on_thread_finished, queued)
        thread.finished.connect(thread.deleteLater, queued)

    @Slot(str)
    def _relay_status(self, message: str) -> None:
        if self._outcome_emitted:
            return
        self.status.emit(message)

    @Slot(int, int, str)
    def _relay_progress(self, current: int, total: int, label: str) -> None:
        if self._outcome_emitted:
            return
        self.progress.emit(int(current), int(total), str(label))

    @Slot(object)
    def _on_worker_finished(self, result: object) -> None:
        self._emit_outcome("finished", result)

    @Slot(str)
    def _on_worker_failed(self, message: str) -> None:
        self._emit_outcome("failed", message)

    @Slot()
    def _on_worker_cancelled(self) -> None:
        self._emit_outcome("cancelled", None)

    def _emit_outcome(self, kind: str, payload: object) -> None:
        if self._outcome_emitted:
            return
        self._outcome_emitted = True
        if kind == "finished":
            self.finished.emit(payload)
        elif kind == "cancelled":
            self.cancelled.emit()
        else:
            self.failed.emit(str(payload))
        self._deliver_cleanup.emit()

    @Slot()
    def _schedule_worker_deletion(self) -> None:
        if self._deletion_scheduled:
            return
        self._deletion_scheduled = True
        worker = self._worker
        if worker is None:
            self._quit_thread()
            return
        self._shutdown_requested.emit()

    def _quit_thread(self) -> None:
        thread = self._thread
        if thread is not None and thread.isRunning():
            thread.quit()

    def _on_worker_destroyed(self, *_args) -> None:
        self._worker = None

    def _on_thread_finished(self) -> None:
        if self._cleanup_finished:
            return
        sender = self.sender()
        if sender is not None and sender is not self._thread:
            return
        self._cleanup_finished = True
        thread = self._thread
        shutdown = self._shutdown
        self._worker = None
        self._shutdown = None
        self._thread = None
        _ACTIVE_RUNNERS.discard(self)
        _reap_invalid_wrappers()
        if thread is not None and shiboken6.isValid(thread):
            _hold_until_destroyed(thread)
        if shutdown is not None and shiboken6.isValid(shutdown):
            _hold_until_destroyed(shutdown)
            shutdown.deleteLater()
        self.cleanup_finished.emit()

    def _on_destroyed(self, *_args) -> None:
        self._cancel_event.set()
