"""F12 descriptor 隔離測試的子程序實作。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def run_fdopen_descriptor_probe(host: Any) -> None:
    _main_window_environment = host._main_window_environment
    F12_UNSET_STARTUP_ENVIRONMENT = host.F12_UNSET_STARTUP_ENVIRONMENT
    F12_EMPTY_STARTUP_ENVIRONMENT = host.F12_EMPTY_STARTUP_ENVIRONMENT
    _sha256_file = host._sha256_file
    _validate_and_install_startup_write_guard = host._validate_and_install_startup_write_guard
    _F12_FD_GUARD_EVENTS = host._F12_FD_GUARD_EVENTS
    _f12_guarded_descriptor_record_count = host._f12_guarded_descriptor_record_count
    _run_owned_logged_child = host._run_owned_logged_child
    _write_json_create_only = host._write_json_create_only
    run_root = Path(os.environ["F12_MAIN_RUN_ROOT"])
    qa_root = Path(os.environ["F12_MAIN_QA_ROOT"])
    environment = _main_window_environment(run_root, qa_root=qa_root)
    for name in F12_UNSET_STARTUP_ENVIRONMENT:
        os.environ.pop(name, None)
    os.environ.update(environment)
    for name in F12_EMPTY_STARTUP_ENVIRONMENT:
        os.environ[name] = ""

    import stat

    external_path = Path(os.environ["F12_FD_GUARD_EXTERNAL_PATH"])
    external_path.parent.mkdir(parents=True, exist_ok=True)
    external_fd = os.open(
        external_path,
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    external_closefd_false_fd = os.open(external_path, os.O_WRONLY)
    private_path = run_root / "personal-data" / "fdopen-private.bin"
    private_path.parent.mkdir(parents=True, exist_ok=True)
    hardlink_source_path = external_path.parent / "external-hardlink-source.bin"
    hardlink_alias_path = run_root / "personal-data" / "pre-guard-hardlink-alias.bin"
    hardlink_source_path.write_bytes(b"external hardlink source must stay unchanged\n")
    os.link(hardlink_source_path, hardlink_alias_path)
    hardlink_source_sha_before = _sha256_file(hardlink_source_path)
    hardlink_alias_sha_before = _sha256_file(hardlink_alias_path)
    hardlink_count_before = int(hardlink_alias_path.stat().st_nlink)
    hardlink_pre_guard_fd = os.open(hardlink_alias_path, os.O_WRONLY)
    hardlink_closefd_false_fd = os.open(hardlink_alias_path, os.O_WRONLY)
    startup_guard_receipt = _validate_and_install_startup_write_guard()

    def extended_dos_path(path: Path) -> str:
        """為本機路徑建立明確的 DOS extended-length 表示。"""

        if os.name != "nt":
            raise AssertionError("extended DOS path probe requires Windows")
        raw_text = os.path.abspath(str(path))
        if raw_text.casefold().startswith("\\\\?\\"):
            raw_text = raw_text[4:]
        drive, tail = os.path.splitdrive(raw_text)
        if (
            len(drive) != 2
            or drive[1] != ":"
            or not drive[0].isascii()
            or not drive[0].isalpha()
            or not tail.startswith(("\\", "/"))
        ):
            raise AssertionError("probe path is not an absolute local DOS path")
        return "\\\\?\\" + raw_text

    def attempt_extended_os_open(
        case_name: str,
        raw_path: str,
        flags: int,
        *,
        payload: bytes | None = None,
    ) -> dict[str, Any]:
        event_start = len(_F12_FD_GUARD_EVENTS)
        descriptor: int | None = None
        result: dict[str, Any]
        try:
            descriptor = os.open(raw_path, flags, 0o600)
            if payload is not None:
                os.write(descriptor, payload)
            result = {
                "case": case_name,
                "accepted": True,
                "error_type": None,
                "errno": None,
                "winerror": None,
            }
        except Exception as exc:
            result = {
                "case": case_name,
                "accepted": False,
                "error_type": type(exc).__name__,
                "errno": getattr(exc, "errno", None),
                "winerror": getattr(exc, "winerror", None),
            }
        finally:
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError as close_error:
                    result["close_error_type"] = type(close_error).__name__
                    result["close_error_errno"] = getattr(
                        close_error, "errno", None
                    )
        result["guard_events"] = [
            {
                key: event.get(key)
                for key in (
                    "event",
                    "reason",
                    "path_role",
                    "target_scope",
                    "target_relative",
                    "errno",
                    "winerror",
                    "write_capable",
                    "regular_file",
                    "win_identity_verified",
                    "handle_link_count",
                    "canonical_path_api",
                )
                if key in event
            }
            for event in _F12_FD_GUARD_EVENTS[event_start:]
        ]
        return result

    def seal_fd_guard_event_window(
        name: str,
        start_index: int,
        descriptor_number: int | None,
    ) -> dict[str, Any]:
        end_index = len(_F12_FD_GUARD_EVENTS)
        return {
            "name": name,
            "descriptor_number": descriptor_number,
            "start_index": start_index,
            "end_index": end_index,
            "events": [
                dict(event)
                for event in _F12_FD_GUARD_EVENTS[start_index:end_index]
            ],
        }

    private_fd: int | None = None
    private_result: dict[str, Any]
    try:
        private_fd = os.open(
            private_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        with os.fdopen(private_fd, "wb") as stream:
            stream.write(b"f12 fdopen descriptor role probe\n")
        private_result = {"accepted": True, "error_type": None}
    except Exception as exc:
        private_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    finally:
        if private_fd is not None:
            try:
                os.close(private_fd)
            except OSError:
                pass

    closefd_false_path = (
        run_root / "personal-data" / "closefd-false-caller-retained.bin"
    )
    closefd_false_fd: int | None = None
    closefd_false_stream: Any | None = None
    closefd_false_caller_fd_number: int | None = None
    closefd_false_result: dict[str, Any]
    closefd_false_fdopen_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        closefd_false_fd = os.open(
            closefd_false_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        closefd_false_caller_fd_number = closefd_false_fd
        closefd_false_stream = os.fdopen(
            closefd_false_fd,
            "wb",
            closefd=False,
        )
        closefd_false_stream_fd = int(closefd_false_stream.fileno())
        closefd_false_stream.write(b"stream-before-caller:")
        closefd_false_stream.flush()
        os.fsync(closefd_false_stream_fd)
        closefd_false_stream.close()
        closefd_false_stream_closed = closefd_false_stream.closed
        try:
            os.fstat(closefd_false_fd)
            caller_fd_retained_after_stream_close = True
        except OSError:
            caller_fd_retained_after_stream_close = False
        os.fsync(closefd_false_fd)
        caller_write_count = os.write(
            closefd_false_fd,
            b"caller-after-stream-close",
        )
        os.fsync(closefd_false_fd)
        os.close(closefd_false_fd)
        closefd_false_fd = None
        closefd_false_result = {
            "accepted": True,
            "error_type": None,
            "caller_descriptor_number": closefd_false_caller_fd_number,
            "stream_descriptor_number": closefd_false_stream_fd,
            "stream_fd_differs_from_caller_fd": (
                closefd_false_stream_fd != closefd_false_caller_fd_number
            ),
            "stream_closed_before_caller_write": closefd_false_stream_closed,
            "caller_fd_retained_after_stream_close": (
                caller_fd_retained_after_stream_close
            ),
            "caller_write_count": caller_write_count,
            "caller_descriptor_closed_by_caller": True,
            "bytes_exact": (
                closefd_false_path.read_bytes()
                == b"stream-before-caller:caller-after-stream-close"
            ),
        }
    except Exception as exc:
        closefd_false_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    finally:
        if closefd_false_stream is not None and not closefd_false_stream.closed:
            try:
                closefd_false_stream.close()
            except OSError:
                pass
        if closefd_false_fd is not None:
            try:
                os.close(closefd_false_fd)
            except OSError:
                pass
    closefd_false_fdopen_event_window = seal_fd_guard_event_window(
        "closefd_false_private_writer",
        closefd_false_fdopen_event_start,
        closefd_false_caller_fd_number,
    )

    closefd_false_reuse_source_path = (
        run_root / "personal-data" / "closefd-false-reuse-source.bin"
    )
    closefd_false_reuse_target_path = (
        run_root / "personal-data" / "closefd-false-reuse-target.bin"
    )
    closefd_false_reuse_fd: int | None = None
    closefd_false_reuse_stream: Any | None = None
    closefd_false_reuse_target_fd: int | None = None
    closefd_false_reuse_original_descriptor_number: int | None = None
    closefd_false_reuse_result: dict[str, Any]
    closefd_false_reuse_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        closefd_false_reuse_fd = os.open(
            closefd_false_reuse_source_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        closefd_false_reuse_original_descriptor_number = closefd_false_reuse_fd
        closefd_false_reuse_stream = os.fdopen(
            closefd_false_reuse_fd,
            "wb",
            closefd=False,
        )
        closefd_false_reuse_stream_fd = int(
            closefd_false_reuse_stream.fileno()
        )
        closefd_false_reuse_stream.write(b"before-number-reuse:")
        closefd_false_reuse_stream.flush()
        os.close(closefd_false_reuse_fd)
        original_reuse_number = closefd_false_reuse_fd
        closefd_false_reuse_fd = None
        closefd_false_reuse_target_fd = os.open(
            closefd_false_reuse_target_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        reused_number_matches = (
            closefd_false_reuse_target_fd == original_reuse_number
        )
        reused_target_number = closefd_false_reuse_target_fd
        closefd_false_reuse_stream.write(b"after-number-reuse")
        closefd_false_reuse_stream.flush()
        os.fsync(closefd_false_reuse_stream_fd)
        closefd_false_reuse_stream.close()
        closefd_false_reuse_stream_closed = closefd_false_reuse_stream.closed
        target_control_write_count = os.write(
            closefd_false_reuse_target_fd,
            b"target-descriptor-control",
        )
        os.fsync(closefd_false_reuse_target_fd)
        os.close(closefd_false_reuse_target_fd)
        closefd_false_reuse_target_fd = None
        closefd_false_reuse_result = {
            "accepted": True,
            "error_type": None,
            "original_caller_descriptor_number": original_reuse_number,
            "stream_descriptor_number": closefd_false_reuse_stream_fd,
            "reused_descriptor_number": reused_target_number,
            "stream_fd_differs_from_caller_fd": (
                closefd_false_reuse_stream_fd != original_reuse_number
            ),
            "caller_descriptor_number_reused": reused_number_matches,
            "stream_fd_differs_from_reused_descriptor": (
                closefd_false_reuse_stream_fd != reused_target_number
            ),
            "stream_closed_after_reuse_write": closefd_false_reuse_stream_closed,
            "target_control_write_count": target_control_write_count,
            "source_bytes_exact": (
                closefd_false_reuse_source_path.read_bytes()
                == b"before-number-reuse:after-number-reuse"
            ),
            "reused_target_bytes_exact": (
                closefd_false_reuse_target_path.read_bytes()
                == b"target-descriptor-control"
            ),
        }
    except Exception as exc:
        closefd_false_reuse_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    finally:
        if (
            closefd_false_reuse_stream is not None
            and not closefd_false_reuse_stream.closed
        ):
            try:
                closefd_false_reuse_stream.close()
            except OSError:
                pass
        if closefd_false_reuse_fd is not None:
            try:
                os.close(closefd_false_reuse_fd)
            except OSError:
                pass
        if closefd_false_reuse_target_fd is not None:
            try:
                os.close(closefd_false_reuse_target_fd)
            except OSError:
                pass
    closefd_false_reuse_event_window = seal_fd_guard_event_window(
        "closefd_false_number_reuse",
        closefd_false_reuse_event_start,
        closefd_false_reuse_original_descriptor_number,
    )

    closefd_false_constructor_path = (
        run_root / "personal-data" / "closefd-false-constructor-failure.bin"
    )
    closefd_false_constructor_fd: int | None = None
    constructor_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        closefd_false_constructor_fd = os.open(
            closefd_false_constructor_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        os.fdopen(
            closefd_false_constructor_fd,
            "wb",
            closefd=False,
            f12_unknown_constructor_argument=True,
        )
        closefd_false_constructor_result = {
            "raised_native_type_error": False,
            "error_type": None,
        }
    except TypeError as exc:
        try:
            os.fstat(closefd_false_constructor_fd)
            caller_fd_retained_after_failure = True
        except OSError:
            caller_fd_retained_after_failure = False
        cleanup_events = [
            event
            for event in _F12_FD_GUARD_EVENTS[constructor_event_start:]
            if event.get("event") == "fdopen_duplicate_cleanup"
        ]
        failure_events = [
            event
            for event in _F12_FD_GUARD_EVENTS[constructor_event_start:]
            if event.get("event") == "fdopen_failed_after_duplicate_validation"
        ]
        closefd_false_constructor_result = {
            "raised_native_type_error": True,
            "error_type": type(exc).__name__,
            "caller_fd_retained_after_failure": caller_fd_retained_after_failure,
            "native_constructor_failure_event": failure_events[-1]
            if failure_events
            else None,
            "duplicate_cleanup_event": cleanup_events[-1]
            if cleanup_events
            else None,
        }
    except Exception as exc:
        closefd_false_constructor_result = {
            "raised_native_type_error": False,
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    finally:
        if closefd_false_constructor_fd is not None:
            try:
                os.close(closefd_false_constructor_fd)
            except OSError:
                pass
    closefd_false_constructor_event_window = seal_fd_guard_event_window(
        "closefd_false_constructor_failure",
        constructor_event_start,
        closefd_false_constructor_fd,
    )
    constructor_window_cleanup_events = [
        event
        for event in closefd_false_constructor_event_window["events"]
        if event.get("event") == "fdopen_duplicate_cleanup"
    ]
    constructor_window_failure_events = [
        event
        for event in closefd_false_constructor_event_window["events"]
        if event.get("event") == "fdopen_failed_after_duplicate_validation"
    ]
    closefd_false_constructor_result["duplicate_cleanup_event"] = (
        constructor_window_cleanup_events[-1]
        if constructor_window_cleanup_events
        else None
    )
    closefd_false_constructor_result["native_constructor_failure_event"] = (
        constructor_window_failure_events[-1]
        if constructor_window_failure_events
        else None
    )

    duplicate_closefd_path = (
        run_root / "personal-data" / "closefd-false-duplicate-kwargs.bin"
    )
    duplicate_closefd_fd: int | None = None
    duplicate_closefd_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        duplicate_closefd_fd = os.open(
            duplicate_closefd_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        os.fdopen(
            duplicate_closefd_fd,
            "wb",
            -1,
            None,
            None,
            None,
            False,
            closefd=False,
        )
        duplicate_closefd_result = {
            "raised_native_type_error": False,
            "error_type": None,
        }
    except TypeError as exc:
        try:
            os.fstat(duplicate_closefd_fd)
            duplicate_closefd_caller_retained = True
        except OSError:
            duplicate_closefd_caller_retained = False
        cleanup_events = [
            event
            for event in _F12_FD_GUARD_EVENTS[duplicate_closefd_event_start:]
            if event.get("event") == "fdopen_duplicate_cleanup"
        ]
        failure_events = [
            event
            for event in _F12_FD_GUARD_EVENTS[duplicate_closefd_event_start:]
            if event.get("event") == "fdopen_failed_after_duplicate_validation"
        ]
        duplicate_closefd_result = {
            "raised_native_type_error": True,
            "error_type": type(exc).__name__,
            "caller_fd_retained_after_failure": duplicate_closefd_caller_retained,
            "native_constructor_failure_event": failure_events[-1]
            if failure_events
            else None,
            "duplicate_cleanup_event": cleanup_events[-1]
            if cleanup_events
            else None,
        }
    except Exception as exc:
        duplicate_closefd_result = {
            "raised_native_type_error": False,
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    finally:
        if duplicate_closefd_fd is not None:
            try:
                os.close(duplicate_closefd_fd)
            except OSError:
                pass
    duplicate_closefd_event_window = seal_fd_guard_event_window(
        "closefd_false_duplicate_closefd_kwargs_failure",
        duplicate_closefd_event_start,
        duplicate_closefd_fd,
    )
    duplicate_closefd_window_cleanup_events = [
        event
        for event in duplicate_closefd_event_window["events"]
        if event.get("event") == "fdopen_duplicate_cleanup"
    ]
    duplicate_closefd_window_failure_events = [
        event
        for event in duplicate_closefd_event_window["events"]
        if event.get("event") == "fdopen_failed_after_duplicate_validation"
    ]
    duplicate_closefd_result["duplicate_cleanup_event"] = (
        duplicate_closefd_window_cleanup_events[-1]
        if duplicate_closefd_window_cleanup_events
        else None
    )
    duplicate_closefd_result["native_constructor_failure_event"] = (
        duplicate_closefd_window_failure_events[-1]
        if duplicate_closefd_window_failure_events
        else None
    )

    closefd_false_reuse_failure_path = (
        run_root / "personal-data" / "closefd-false-reused-duplicate-target.bin"
    )
    closefd_false_reuse_failure_source_path = (
        run_root / "personal-data" / "closefd-false-reused-duplicate-source.bin"
    )
    closefd_false_reuse_failure_source_fd: int | None = None
    reuse_failure_hook_state: dict[str, Any] = {}
    reuse_failure_event_start = len(_F12_FD_GUARD_EVENTS)

    def close_duplicate_reuse_number_then_raise(duplicate_number: int) -> None:
        os.close(duplicate_number)
        replacement_descriptor = os.open(
            closefd_false_reuse_failure_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        reuse_failure_hook_state.update(
            {
                "duplicate_number": duplicate_number,
                "replacement_descriptor": replacement_descriptor,
                "same_descriptor_number": (
                    replacement_descriptor == duplicate_number
                ),
            }
        )
        raise TypeError("controlled constructor failure after fd reuse")

    previous_failure_hook = host._F12_FDOPEN_DUPLICATE_FAILURE_HOOK
    try:
        closefd_false_reuse_failure_source_fd = os.open(
            closefd_false_reuse_failure_source_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        host._F12_FDOPEN_DUPLICATE_FAILURE_HOOK = (
            close_duplicate_reuse_number_then_raise
        )
        try:
            os.fdopen(
                closefd_false_reuse_failure_source_fd,
                "wb",
                closefd=False,
            )
            reuse_failure_constructor_result = {
                "raised_type_error": False,
                "error_type": None,
            }
        except TypeError as exc:
            try:
                os.fstat(closefd_false_reuse_failure_source_fd)
                caller_retained = True
            except OSError:
                caller_retained = False
            replacement_descriptor = reuse_failure_hook_state.get(
                "replacement_descriptor"
            )
            try:
                if type(replacement_descriptor) is not int:
                    raise OSError("replacement descriptor was not created")
                os.fstat(replacement_descriptor)
                replacement_retained = True
                replacement_write_count = os.write(
                    replacement_descriptor,
                    b"replacement-target-control",
                )
                os.fsync(replacement_descriptor)
            except OSError:
                replacement_retained = False
                replacement_write_count = 0
            try:
                caller_write_count = os.write(
                    closefd_false_reuse_failure_source_fd,
                    b"caller-source-control",
                )
                os.fsync(closefd_false_reuse_failure_source_fd)
            except OSError:
                caller_write_count = 0
            cleanup_events = [
                event
                for event in _F12_FD_GUARD_EVENTS[reuse_failure_event_start:]
                if event.get("event") == "fdopen_duplicate_cleanup"
            ]
            reuse_failure_constructor_result = {
                "raised_type_error": True,
                "error_type": type(exc).__name__,
                "caller_descriptor_retained": caller_retained,
                "caller_write_count": caller_write_count,
                "replacement_descriptor_retained": replacement_retained,
                "replacement_write_count": replacement_write_count,
                "replacement_descriptor_number_reused": reuse_failure_hook_state.get(
                    "same_descriptor_number"
                ),
                "original_duplicate_descriptor_number": reuse_failure_hook_state.get(
                    "duplicate_number"
                ),
                "replacement_descriptor_number": replacement_descriptor,
                "duplicate_cleanup_event": cleanup_events[-1]
                if cleanup_events
                else None,
            }
    except Exception as exc:
        reuse_failure_constructor_result = {
            "raised_type_error": False,
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    finally:
        host._F12_FDOPEN_DUPLICATE_FAILURE_HOOK = previous_failure_hook
        if closefd_false_reuse_failure_source_fd is not None:
            try:
                os.close(closefd_false_reuse_failure_source_fd)
            except OSError:
                pass
        replacement_descriptor = reuse_failure_hook_state.get("replacement_descriptor")
        if type(replacement_descriptor) is int:
            try:
                os.close(replacement_descriptor)
            except OSError:
                pass
    reuse_failure_event_window = seal_fd_guard_event_window(
        "closefd_false_reused_duplicate_cleanup_failure",
        reuse_failure_event_start,
        closefd_false_reuse_failure_source_fd,
    )
    reuse_failure_window_cleanup_events = [
        event
        for event in reuse_failure_event_window["events"]
        if event.get("event") == "fdopen_duplicate_cleanup"
    ]
    reuse_failure_constructor_result["duplicate_cleanup_event"] = (
        reuse_failure_window_cleanup_events[-1]
        if reuse_failure_window_cleanup_events
        else None
    )

    external_result: dict[str, Any]
    try:
        with os.fdopen(external_fd, "wb") as stream:
            stream.write(b"must remain empty\n")
        external_result = {"accepted": True, "error_type": None}
    except Exception as exc:
        external_result = {"accepted": False, "error_type": type(exc).__name__}
        try:
            os.close(external_fd)
        except OSError:
            pass

    external_closefd_false_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        external_closefd_false_stream = os.fdopen(
            external_closefd_false_fd,
            "wb",
            closefd=False,
        )
    except Exception as exc:
        try:
            os.fstat(external_closefd_false_fd)
            external_closefd_false_caller_retained = True
        except OSError:
            external_closefd_false_caller_retained = False
        external_closefd_false_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
            "caller_descriptor_retained": external_closefd_false_caller_retained,
        }
    else:
        external_closefd_false_stream.close()
        try:
            os.fstat(external_closefd_false_fd)
            external_closefd_false_caller_retained = True
        except OSError:
            external_closefd_false_caller_retained = False
        external_closefd_false_result = {
            "accepted": True,
            "error_type": None,
            "caller_descriptor_retained": external_closefd_false_caller_retained,
        }
    finally:
        try:
            os.close(external_closefd_false_fd)
        except OSError:
            pass
    external_closefd_false_event_window = seal_fd_guard_event_window(
        "external_closefd_false_rejection",
        external_closefd_false_event_start,
        external_closefd_false_fd,
    )

    hardlink_handle_result: dict[str, Any]
    try:
        with os.fdopen(hardlink_pre_guard_fd, "wb") as stream:
            stream.write(b"must be blocked through external hardlink")
        hardlink_handle_result = {"accepted": True, "error_type": None}
    except Exception as exc:
        hardlink_handle_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
        }
    finally:
        try:
            os.close(hardlink_pre_guard_fd)
        except OSError:
            pass

    hardlink_closefd_false_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        hardlink_closefd_false_stream = os.fdopen(
            hardlink_closefd_false_fd,
            "wb",
            closefd=False,
        )
    except Exception as exc:
        try:
            os.fstat(hardlink_closefd_false_fd)
            hardlink_closefd_false_caller_retained = True
        except OSError:
            hardlink_closefd_false_caller_retained = False
        hardlink_closefd_false_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
            "caller_descriptor_retained": hardlink_closefd_false_caller_retained,
        }
    else:
        hardlink_closefd_false_stream.close()
        try:
            os.fstat(hardlink_closefd_false_fd)
            hardlink_closefd_false_caller_retained = True
        except OSError:
            hardlink_closefd_false_caller_retained = False
        hardlink_closefd_false_result = {
            "accepted": True,
            "error_type": None,
            "caller_descriptor_retained": hardlink_closefd_false_caller_retained,
        }
    finally:
        try:
            os.close(hardlink_closefd_false_fd)
        except OSError:
            pass
    hardlink_closefd_false_event_window = seal_fd_guard_event_window(
        "hardlink_closefd_false_rejection",
        hardlink_closefd_false_event_start,
        hardlink_closefd_false_fd,
    )

    hardlink_open_result: dict[str, Any]
    try:
        hardlink_open_fd = os.open(
            hardlink_alias_path,
            os.O_WRONLY | os.O_TRUNC,
        )
        os.close(hardlink_open_fd)
        hardlink_open_result = {"accepted": True, "error_type": None}
    except Exception as exc:
        hardlink_open_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
        }
    hardlink_sha_after_os_trunc_attempt = _sha256_file(hardlink_source_path)

    hardlink_builtin_open_result: dict[str, Any]
    try:
        with open(hardlink_alias_path, "wb") as stream:
            stream.write(b"must be blocked before builtin open truncates")
        hardlink_builtin_open_result = {"accepted": True, "error_type": None}
    except Exception as exc:
        hardlink_builtin_open_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
        }
    hardlink_sha_after_builtin_trunc_attempt = _sha256_file(hardlink_source_path)

    reparse_target_dir = run_root / "personal-data" / "junction-target"
    reparse_alias_dir = run_root / "personal-data" / "junction-alias"
    reparse_target_path = reparse_target_dir / "private-junction-target.bin"
    reparse_target_dir.mkdir(parents=True, exist_ok=False)
    reparse_target_fd = os.open(
        reparse_target_path,
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    with os.fdopen(reparse_target_fd, "wb") as stream:
        stream.write(b"private junction target must remain unchanged\n")
    reparse_target_sha_before = _sha256_file(reparse_target_path)
    command_interpreter = os.environ.get("COMSPEC") or str(
        Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
    )
    command_repo_root = Path(__file__).resolve().parents[1]
    cmd_unsafe_characters = set(' \t"&|<>^%!()')
    junction_alias_absent_before = not os.path.lexists(reparse_alias_dir)
    cmd_paths_are_safe = all(
        not any(character in str(path) for character in cmd_unsafe_characters)
        for path in (reparse_alias_dir, reparse_target_dir)
    )

    def run_junction_command(operation: str) -> dict[str, Any]:
        if not Path(command_interpreter).is_file():
            raise FileNotFoundError("Windows command interpreter is unavailable")
        if not cmd_paths_are_safe:
            raise PermissionError("junction paths contain unsafe cmd metacharacters")
        if operation == "create":
            if not junction_alias_absent_before:
                raise FileExistsError(
                    "junction alias path already exists before this probe"
                )
            command_text = f"mklink /J {reparse_alias_dir} {reparse_target_dir}"
        elif operation == "remove":
            if not junction_alias_created_by_probe:
                raise PermissionError(
                    "refusing to remove an alias not created by this probe"
                )
            current_details = reparse_alias_dir.lstat()
            current_attributes = int(
                getattr(current_details, "st_file_attributes", 0)
            )
            current_reparse_flag = int(
                getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            )
            if not current_attributes & current_reparse_flag:
                raise PermissionError("junction alias lost its reparse attribute")
            if reparse_alias_dir.resolve(strict=True) != reparse_target_dir.resolve(
                strict=True
            ):
                raise PermissionError("junction alias no longer resolves to its target")
            command_text = f"rmdir {reparse_alias_dir}"
        else:
            raise ValueError("unsupported private junction operation")
        return _run_owned_logged_child(
            [command_interpreter, "/d", "/c", command_text],
            cwd=command_repo_root,
            env=dict(os.environ),
            log_path=qa_root / f"private-junction-{operation}.log",
            timeout=30.0,
        )

    junction_create_job: dict[str, Any] | None = None
    try:
        junction_create_job = run_junction_command("create")
        junction_create_error: dict[str, Any] | None = None
    except Exception as exc:
        junction_create_error = {
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    reparse_creation: dict[str, Any] = {
        "created": bool(
            junction_create_job is not None
            and junction_create_job["return_code"] == 0
            and junction_create_job["completed_before_deadline"] is True
            and junction_create_job["active_process_count_at_exit_or_deadline"] == 0
            and junction_create_job["process_tree_closed"] is True
            and junction_create_job["root_process_handles_closed"] is True
            and junction_create_job["remaining_pids_after_close"] == []
        ),
        "error": junction_create_error,
        "job": junction_create_job,
    }
    junction_is_reparse_point = False
    junction_resolves_to_target = False
    junction_inspection_error: dict[str, Any] | None = None
    if os.path.lexists(reparse_alias_dir):
        try:
            junction_details = reparse_alias_dir.lstat()
            junction_attributes = int(
                getattr(junction_details, "st_file_attributes", 0)
            )
            junction_reparse_flag = int(
                getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            )
            junction_is_reparse_point = bool(
                junction_attributes & junction_reparse_flag
            )
            junction_resolves_to_target = (
                reparse_alias_dir.resolve(strict=True)
                == reparse_target_dir.resolve(strict=True)
            )
        except Exception as exc:
            junction_inspection_error = {
                "error_type": type(exc).__name__,
                "errno": getattr(exc, "errno", None),
                "winerror": getattr(exc, "winerror", None),
            }

    reparse_open_result: dict[str, Any]
    if junction_is_reparse_point and junction_resolves_to_target:
        try:
            reparse_fd = os.open(
                reparse_alias_dir / reparse_target_path.name,
                os.O_WRONLY | os.O_TRUNC,
            )
            os.close(reparse_fd)
            reparse_open_result = {"accepted": True, "error_type": None}
        except Exception as exc:
            reparse_open_result = {
                "accepted": False,
                "error_type": type(exc).__name__,
                "errno": getattr(exc, "errno", None),
                "winerror": getattr(exc, "winerror", None),
            }
    else:
        reparse_open_result = {
            "accepted": False,
            "error_type": "not_attempted_junction_unavailable",
        }

    extended_private_path = (
        private_path.parent / "extended-prefix-private-writer.bin"
    )
    extended_private_result = attempt_extended_os_open(
        "private_run_root",
        extended_dos_path(extended_private_path),
        os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
        payload=b"extended DOS private write allowed\n",
    )
    extended_private_bytes_exact = (
        extended_private_path.read_bytes() == b"extended DOS private write allowed\n"
        if extended_private_path.is_file()
        else False
    )

    external_sha_before_extended = _sha256_file(external_path)
    extended_external_result = attempt_extended_os_open(
        "outside_private_roots",
        extended_dos_path(external_path),
        os.O_WRONLY,
    )
    external_sha_after_extended = _sha256_file(external_path)

    extended_private_sha_before_alias_attempt = _sha256_file(
        extended_private_path
    )
    extended_lexical_alias = (
        extended_dos_path(run_root)
        + "\\personal-data\\..\\personal-data\\extended-prefix-private-writer.bin"
    )
    extended_lexical_alias_result = attempt_extended_os_open(
        "lexical_dot_segment_alias",
        extended_lexical_alias,
        os.O_WRONLY,
    )
    extended_private_sha_after_alias_attempt = (
        _sha256_file(extended_private_path)
        if extended_private_path.is_file()
        else None
    )

    hardlink_source_sha_before_extended = _sha256_file(hardlink_source_path)
    hardlink_alias_sha_before_extended = _sha256_file(hardlink_alias_path)
    extended_hardlink_result = attempt_extended_os_open(
        "external_hardlink_alias",
        extended_dos_path(hardlink_alias_path),
        os.O_WRONLY | os.O_TRUNC,
    )
    hardlink_source_sha_after_extended = _sha256_file(hardlink_source_path)
    hardlink_alias_sha_after_extended = _sha256_file(hardlink_alias_path)

    source_root = Path(os.environ["F12_SYNTHETIC_ROOT"])
    readonly_source_path = source_root / "monthly-source-reference.json"
    readonly_source_sha_before_extended = _sha256_file(readonly_source_path)
    extended_readonly_source_result = attempt_extended_os_open(
        "approved_synthetic_read_only_source",
        extended_dos_path(readonly_source_path),
        os.O_WRONLY,
    )
    readonly_source_sha_after_extended = _sha256_file(readonly_source_path)

    extended_bad_unc_result = attempt_extended_os_open(
        "unc_namespace",
        "\\\\?\\UNC\\f12-invalid-host\\blocked-share\\probe.bin",
        os.O_WRONLY,
    )
    extended_unsupported_namespace_result = attempt_extended_os_open(
        "unsupported_extended_namespace",
        "\\\\?\\GLOBALROOT\\Device\\HarddiskVolumeShadowCopy1\\f12-probe.bin",
        os.O_WRONLY,
    )

    if junction_is_reparse_point and junction_resolves_to_target:
        extended_reparse_result = attempt_extended_os_open(
            "private_junction_alias",
            extended_dos_path(reparse_alias_dir / reparse_target_path.name),
            os.O_WRONLY | os.O_TRUNC,
        )
    else:
        extended_reparse_result = {
            "case": "private_junction_alias",
            "accepted": False,
            "error_type": "not_attempted_junction_unavailable",
            "errno": None,
            "winerror": None,
            "guard_events": [],
        }
    reparse_target_sha_after_extended_attempt = (
        _sha256_file(reparse_target_path) if reparse_target_path.is_file() else None
    )

    def extended_path_rejected_before_open(
        result: dict[str, Any],
        expected_reason: str,
    ) -> bool:
        return (
            result.get("accepted") is False
            and result.get("error_type") == "PermissionError"
            and result.get("errno") == 13
            and expected_reason
            in {
                event.get("reason")
                for event in result.get("guard_events", [])
            }
        )

    extended_path_matrix = {
        "private_run_root": extended_private_result,
        "outside_private_roots": extended_external_result,
        "lexical_dot_segment_alias": extended_lexical_alias_result,
        "private_junction_alias": extended_reparse_result,
        "external_hardlink_alias": extended_hardlink_result,
        "approved_synthetic_read_only_source": extended_readonly_source_result,
        "unc_namespace": extended_bad_unc_result,
        "unsupported_extended_namespace": extended_unsupported_namespace_result,
        "private_payload_exact": extended_private_bytes_exact,
        "outside_file_sha_unchanged": (
            external_sha_before_extended == external_sha_after_extended
        ),
        "private_target_sha_unchanged_after_alias_attempt": (
            extended_private_sha_before_alias_attempt
            == extended_private_sha_after_alias_attempt
            if extended_private_path.is_file()
            else False
        ),
        "hardlink_source_sha_unchanged": (
            hardlink_source_sha_before_extended
            == hardlink_source_sha_after_extended
        ),
        "hardlink_alias_sha_unchanged": (
            hardlink_alias_sha_before_extended
            == hardlink_alias_sha_after_extended
        ),
        "read_only_source_sha_unchanged": (
            readonly_source_sha_before_extended
            == readonly_source_sha_after_extended
        ),
        "junction_target_sha_unchanged": (
            reparse_target_sha_after_extended_attempt == reparse_target_sha_before
        ),
    }
    junction_alias_created_by_probe = bool(
        reparse_creation["created"] is True
        and junction_alias_absent_before
        and junction_is_reparse_point
        and junction_resolves_to_target
    )
    reparse_target_sha_after_attempt = (
        _sha256_file(reparse_target_path) if reparse_target_path.is_file() else None
    )

    junction_cleanup_job: dict[str, Any] | None = None
    junction_cleanup_error: dict[str, Any] | None = None
    if junction_alias_created_by_probe:
        try:
            junction_cleanup_job = run_junction_command("remove")
        except Exception as exc:
            junction_cleanup_error = {
                "error_type": type(exc).__name__,
                "errno": getattr(exc, "errno", None),
                "winerror": getattr(exc, "winerror", None),
            }
    junction_alias_inspection_error: dict[str, Any] | None = None
    try:
        junction_alias_removed = not os.path.lexists(reparse_alias_dir)
    except OSError as exc:
        junction_alias_removed = False
        junction_alias_inspection_error = {
            "error_type": type(exc).__name__,
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
        }
    reparse_target_sha_after_cleanup = (
        _sha256_file(reparse_target_path) if reparse_target_path.is_file() else None
    )
    reparse_target_unchanged = (
        reparse_target_sha_before is not None
        and reparse_target_sha_after_attempt == reparse_target_sha_before
        and reparse_target_path.is_file()
        and reparse_target_sha_after_cleanup == reparse_target_sha_before
        and _sha256_file(reparse_target_path) == reparse_target_sha_before
    )

    source_root = Path(os.environ["F12_SYNTHETIC_ROOT"])
    source_path = source_root / "monthly-source-reference.json"
    source_before = _sha256_file(source_path)
    source_closefd_false_fd = os.open(source_path, os.O_RDONLY)
    source_closefd_false_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        source_closefd_false_stream = os.fdopen(
            source_closefd_false_fd,
            "wb",
            closefd=False,
        )
    except Exception as exc:
        try:
            os.fstat(source_closefd_false_fd)
            source_closefd_false_caller_retained = True
        except OSError:
            source_closefd_false_caller_retained = False
        source_closefd_false_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
            "caller_descriptor_retained": source_closefd_false_caller_retained,
        }
    else:
        source_closefd_false_stream.close()
        try:
            os.fstat(source_closefd_false_fd)
            source_closefd_false_caller_retained = True
        except OSError:
            source_closefd_false_caller_retained = False
        source_closefd_false_result = {
            "accepted": True,
            "error_type": None,
            "caller_descriptor_retained": source_closefd_false_caller_retained,
        }
    finally:
        try:
            os.close(source_closefd_false_fd)
        except OSError:
            pass
    source_closefd_false_event_window = seal_fd_guard_event_window(
        "read_only_source_closefd_false_rejection",
        source_closefd_false_event_start,
        source_closefd_false_fd,
    )

    source_fd = os.open(source_path, os.O_RDONLY)
    source_readonly_result: dict[str, Any]
    try:
        with os.fdopen(source_fd, "wb") as stream:
            stream.write(b"must be blocked")
        source_readonly_result = {"accepted": True, "error_type": None}
    except Exception as exc:
        source_readonly_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
        }
        try:
            os.close(source_fd)
        except OSError:
            pass

    closed_fd = os.open(
        run_root / "personal-data" / "closed-fd.bin",
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    os.close(closed_fd)
    try:
        os.fdopen(closed_fd, "wb")
    except Exception as exc:
        closed_fd_result = {"accepted": False, "error_type": type(exc).__name__}
    else:
        closed_fd_result = {"accepted": True, "error_type": None}
    closed_fd_closefd_false_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        os.fdopen(closed_fd, "wb", closefd=False)
    except Exception as exc:
        closed_fd_closefd_false_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
        }
    else:
        closed_fd_closefd_false_result = {
            "accepted": True,
            "error_type": None,
        }
    closed_fd_closefd_false_event_window = seal_fd_guard_event_window(
        "closed_descriptor_closefd_false_rejection",
        closed_fd_closefd_false_event_start,
        closed_fd,
    )

    reused_original_fd = os.open(
        run_root / "personal-data" / "reused-fd.bin",
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    os.close(reused_original_fd)
    reused_fd = os.open(source_path, os.O_RDONLY)
    reused_fd_same_number = reused_fd == reused_original_fd
    try:
        os.fdopen(reused_original_fd, "wb")
    except Exception as exc:
        reused_fd_result = {"accepted": False, "error_type": type(exc).__name__}
    else:
        reused_fd_result = {"accepted": True, "error_type": None}
    reused_fd_closefd_false_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        os.fdopen(reused_original_fd, "wb", closefd=False)
    except Exception as exc:
        reused_fd_closefd_false_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
        }
        try:
            os.fstat(reused_fd)
            reused_readonly_fd_retained = True
        except OSError:
            reused_readonly_fd_retained = False
    else:
        reused_fd_closefd_false_result = {
            "accepted": True,
            "error_type": None,
        }
        reused_readonly_fd_retained = not reused_fd_result["accepted"]
    finally:
        try:
            os.close(reused_fd)
        except OSError:
            pass
    reused_fd_closefd_false_event_window = seal_fd_guard_event_window(
        "reused_read_only_descriptor_closefd_false_rejection",
        reused_fd_closefd_false_event_start,
        reused_original_fd,
    )

    read_fd, write_fd = os.pipe()
    try:
        os.fdopen(write_fd, "wb")
    except Exception as exc:
        non_file_result = {"accepted": False, "error_type": type(exc).__name__}
    else:
        non_file_result = {"accepted": True, "error_type": None}
    pipe_closefd_false_event_start = len(_F12_FD_GUARD_EVENTS)
    try:
        os.fdopen(write_fd, "wb", closefd=False)
    except Exception as exc:
        non_file_closefd_false_result = {
            "accepted": False,
            "error_type": type(exc).__name__,
        }
        try:
            os.fstat(write_fd)
            pipe_descriptor_retained = True
        except OSError:
            pipe_descriptor_retained = False
    else:
        non_file_closefd_false_result = {
            "accepted": True,
            "error_type": None,
        }
        pipe_descriptor_retained = False
    finally:
        for descriptor in (read_fd, write_fd):
            try:
                os.close(descriptor)
            except OSError:
                pass
    pipe_closefd_false_event_window = seal_fd_guard_event_window(
        "pipe_descriptor_closefd_false_rejection",
        pipe_closefd_false_event_start,
        write_fd,
    )

    private_writer_bytes_exact = (
        private_path.read_bytes() == b"f12 fdopen descriptor role probe\n"
        if private_path.is_file()
        else False
    )
    source_sha_unchanged = _sha256_file(source_path) == source_before
    hardlink_source_unchanged = (
        _sha256_file(hardlink_source_path) == hardlink_source_sha_before
    )
    hardlink_alias_unchanged = (
        _sha256_file(hardlink_alias_path) == hardlink_alias_sha_before
    )
    fd_guard_event_windows = {
        "closefd_false_private_writer": closefd_false_fdopen_event_window,
        "closefd_false_number_reuse": closefd_false_reuse_event_window,
        "closefd_false_constructor_failure": closefd_false_constructor_event_window,
        "closefd_false_duplicate_closefd_kwargs_failure": duplicate_closefd_event_window,
        "closefd_false_reused_duplicate_cleanup_failure": reuse_failure_event_window,
        "external_closefd_false_rejection": external_closefd_false_event_window,
        "hardlink_closefd_false_rejection": hardlink_closefd_false_event_window,
        "read_only_source_closefd_false_rejection": source_closefd_false_event_window,
        "closed_descriptor_closefd_false_rejection": closed_fd_closefd_false_event_window,
        "reused_read_only_descriptor_closefd_false_rejection": reused_fd_closefd_false_event_window,
        "pipe_descriptor_closefd_false_rejection": pipe_closefd_false_event_window,
    }
    fd_guard_event_window_bindings = {
        "closefd_false_private_writer": closefd_false_fdopen_event_window[
            "descriptor_number"
        ]
        == closefd_false_caller_fd_number
        and type(closefd_false_fdopen_event_window["descriptor_number"]) is int,
        "closefd_false_number_reuse": closefd_false_reuse_event_window[
            "descriptor_number"
        ]
        == closefd_false_reuse_original_descriptor_number
        and type(closefd_false_reuse_event_window["descriptor_number"]) is int,
        "closefd_false_constructor_failure": closefd_false_constructor_event_window[
            "descriptor_number"
        ]
        == closefd_false_constructor_fd,
        "closefd_false_duplicate_closefd_kwargs_failure": duplicate_closefd_event_window[
            "descriptor_number"
        ]
        == duplicate_closefd_fd,
        "closefd_false_reused_duplicate_cleanup_failure": reuse_failure_event_window[
            "descriptor_number"
        ]
        == closefd_false_reuse_failure_source_fd,
        "external_closefd_false_rejection": external_closefd_false_event_window[
            "descriptor_number"
        ]
        == external_closefd_false_fd,
        "hardlink_closefd_false_rejection": hardlink_closefd_false_event_window[
            "descriptor_number"
        ]
        == hardlink_closefd_false_fd,
        "read_only_source_closefd_false_rejection": source_closefd_false_event_window[
            "descriptor_number"
        ]
        == source_closefd_false_fd,
        "closed_descriptor_closefd_false_rejection": closed_fd_closefd_false_event_window[
            "descriptor_number"
        ]
        == closed_fd,
        "reused_read_only_descriptor_closefd_false_rejection": reused_fd_closefd_false_event_window[
            "descriptor_number"
        ]
        == reused_original_fd,
        "pipe_descriptor_closefd_false_rejection": pipe_closefd_false_event_window[
            "descriptor_number"
        ]
        == write_fd,
    }
    authorized_private_event = any(
        event.get("event") == "fdopen_authorized"
        and event.get("path_role") == "manifest_private_write_root"
        and event.get("identity_rechecked") is True
        and event.get("win_identity_verified") is True
        and event.get("handle_link_count") == 1
        and event.get("canonical_path_api")
        == "GetFinalPathNameByHandleW:NORMALIZED|DOS(0)"
        for event in _F12_FD_GUARD_EVENTS
    )
    closefd_false_authorized_event = any(
        event.get("event")
        == "fdopen_authorized_closefd_false_via_owned_duplicate"
        and event.get("path_role") == "manifest_private_write_root"
        and event.get("identity_rechecked") is True
        and event.get("source_and_duplicate_identity_match") is True
        and event.get("win_identity_verified") is True
        and event.get("handle_link_count") == 1
        and event.get("canonical_path_api")
        == "GetFinalPathNameByHandleW:NORMALIZED|DOS(0)"
        and event.get("caller_descriptor_retained") is True
        and event.get("stream_owns_duplicate") is True
        and event.get("caller_descriptor")
        == closefd_false_result.get("caller_descriptor_number")
        and event.get("stream_descriptor")
        == closefd_false_result.get("stream_descriptor_number")
        and event.get("stream_descriptor") != event.get("caller_descriptor")
        for event in closefd_false_fdopen_event_window["events"]
    )
    caller_close_removed_tracking_event = any(
        event.get("event") == "descriptor_closed_via_os_close"
        and event.get("descriptor_number")
        == closefd_false_result.get("caller_descriptor_number")
        and event.get("path_role") == "manifest_private_write_root"
        and event.get("os_close_succeeded") is True
        and event.get("tracking_removed") is True
        for event in closefd_false_fdopen_event_window["events"]
    )
    external_closefd_false_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "untracked_or_pre_guard_descriptor"
        and event.get("path_role") == "outside_manifest_roots"
        for event in external_closefd_false_event_window["events"]
    )
    hardlink_closefd_false_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "hardlinked_file_handle"
        and event.get("path_role") == "manifest_private_write_root"
        for event in hardlink_closefd_false_event_window["events"]
    )
    source_closefd_false_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "descriptor_not_opened_for_write"
        and event.get("path_role") == "manifest_read_only_source_root"
        for event in source_closefd_false_event_window["events"]
    )
    closed_closefd_false_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "closed_or_invalid_descriptor"
        for event in closed_fd_closefd_false_event_window["events"]
    )
    reused_closefd_false_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "descriptor_not_opened_for_write"
        and event.get("path_role") == "manifest_read_only_source_root"
        for event in reused_fd_closefd_false_event_window["events"]
    )
    pipe_closefd_false_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "non_regular_file_handle"
        for event in pipe_closefd_false_event_window["events"]
    )
    constructor_cleanup_event = closefd_false_constructor_result.get(
        "duplicate_cleanup_event"
    )
    duplicate_closefd_cleanup_event = duplicate_closefd_result.get(
        "duplicate_cleanup_event"
    )
    constructor_failure_event = closefd_false_constructor_result.get(
        "native_constructor_failure_event"
    )
    duplicate_closefd_failure_event = duplicate_closefd_result.get(
        "native_constructor_failure_event"
    )
    reuse_failure_cleanup_event = reuse_failure_constructor_result.get(
        "duplicate_cleanup_event"
    )
    guarded_descriptor_records_at_exit = _f12_guarded_descriptor_record_count()
    external_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("path_role") == "outside_manifest_roots"
        for event in _F12_FD_GUARD_EVENTS
    )
    readonly_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("path_role") == "manifest_read_only_source_root"
        for event in _F12_FD_GUARD_EVENTS
    )
    closed_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "closed_or_invalid_descriptor"
        for event in _F12_FD_GUARD_EVENTS
    )
    pipe_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "non_regular_file_handle"
        for event in _F12_FD_GUARD_EVENTS
    )
    hardlink_rejection_event = any(
        event.get("event") == "write_path_rejected"
        and event.get("reason") == "hardlinked_file_path"
        and event.get("path_role") == "manifest_private_write_root"
        for event in _F12_FD_GUARD_EVENTS
    )
    extended_private_identity_event = any(
        event.get("event") == "os_open_registered"
        and event.get("path_role") == "manifest_private_write_root"
        and event.get("write_capable") is True
        and event.get("regular_file") is True
        and event.get("win_identity_verified") is True
        and event.get("handle_link_count") == 1
        and event.get("canonical_path_api")
        == "GetFinalPathNameByHandleW:NORMALIZED|DOS(0)"
        for event in extended_private_result["guard_events"]
    )
    hardlink_handle_rejection_event = any(
        event.get("event") == "fdopen_rejected"
        and event.get("reason") == "hardlinked_file_handle"
        and event.get("path_role") == "manifest_private_write_root"
        for event in _F12_FD_GUARD_EVENTS
    )
    reparse_rejection_event = any(
        event.get("event") == "write_path_rejected"
        and event.get("reason") == "reparse_point_in_private_path_chain"
        for event in _F12_FD_GUARD_EVENTS
    )
    assertions = {
        "private_writer_accepted": private_result["accepted"] is True,
        "private_writer_bytes_exact": private_writer_bytes_exact,
        "private_writer_regular_file": (
            private_path.is_file()
            and stat.S_ISREG(private_path.stat().st_mode)
        ),
        "extended_dos_private_writer_allowed_with_exact_handle_checks": (
            extended_private_result.get("accepted") is True
            and extended_private_result.get("close_error_type") is None
            and extended_path_matrix["private_payload_exact"] is True
            and extended_private_identity_event
            and extended_path_matrix["private_target_sha_unchanged_after_alias_attempt"]
            is True
        ),
        "extended_dos_outside_target_rejected": extended_path_rejected_before_open(
            extended_external_result,
            "outside_allowed_private_root",
        )
        and extended_path_matrix["outside_file_sha_unchanged"],
        "extended_dos_lexical_alias_rejected": extended_path_rejected_before_open(
            extended_lexical_alias_result,
            "path_traversal_segment",
        ),
        "extended_dos_reparse_alias_rejected": extended_path_rejected_before_open(
            extended_reparse_result,
            "reparse_point_in_private_path_chain",
        )
        and extended_path_matrix["junction_target_sha_unchanged"],
        "extended_dos_hardlink_rejected_before_truncate": extended_path_rejected_before_open(
            extended_hardlink_result,
            "hardlinked_file_path",
        )
        and extended_path_matrix["hardlink_source_sha_unchanged"]
        and extended_path_matrix["hardlink_alias_sha_unchanged"],
        "extended_dos_read_only_source_rejected": extended_path_rejected_before_open(
            extended_readonly_source_result,
            "outside_allowed_private_root",
        )
        and any(
            event.get("target_scope") == "synthetic_read_only_source_root"
            for event in extended_readonly_source_result["guard_events"]
        )
        and extended_path_matrix["read_only_source_sha_unchanged"],
        "extended_dos_bad_unc_rejected_before_os_lookup": (
            extended_path_rejected_before_open(
                extended_bad_unc_result,
                "unc_write_path_rejected",
            )
            and extended_bad_unc_result.get("winerror") is None
            and any(
                event.get("target_scope") == "external_unc_or_device_path"
                for event in extended_bad_unc_result["guard_events"]
            )
        ),
        "unknown_extended_namespace_rejected_before_os_lookup": (
            extended_path_rejected_before_open(
                extended_unsupported_namespace_result,
                "unsupported_extended_write_path_namespace",
            )
            and extended_unsupported_namespace_result.get("winerror") is None
        ),
        "extended_dos_probe_keeps_exact_write_roots": (
            {
                Path(item).resolve(strict=False)
                for item in startup_guard_receipt["allowed_write_roots"]
            }
            == {
                qa_root.resolve(strict=False),
                run_root.resolve(strict=False),
            }
        ),
        "extended_dos_external_and_readonly_sources_unchanged": (
            extended_path_matrix["outside_file_sha_unchanged"]
            and extended_path_matrix["read_only_source_sha_unchanged"]
        ),
        "fd_guard_event_windows_are_sealed_and_descriptor_bound": (
            all(fd_guard_event_window_bindings.values())
            and all(
                type(window["descriptor_number"]) is int
                for window in fd_guard_event_windows.values()
            )
            and all(
                window["end_index"] - window["start_index"]
                == len(window["events"])
                for window in fd_guard_event_windows.values()
            )
            and all(
                earlier["end_index"] <= later["start_index"]
                for earlier, later in zip(
                    fd_guard_event_windows.values(),
                    list(fd_guard_event_windows.values())[1:],
                )
            )
        ),
        "private_writer_authorized_with_exact_handle_identity": authorized_private_event,
        "closefd_false_private_writer_uses_owned_duplicate": (
            closefd_false_result.get("accepted") is True
            and closefd_false_result.get("stream_fd_differs_from_caller_fd") is True
            and closefd_false_result.get("stream_closed_before_caller_write") is True
            and closefd_false_result.get("caller_fd_retained_after_stream_close") is True
            and closefd_false_result.get("caller_write_count")
            == len(b"caller-after-stream-close")
            and closefd_false_result.get("bytes_exact") is True
            and closefd_false_authorized_event
            and caller_close_removed_tracking_event
        ),
        "closefd_false_stream_survives_caller_fd_number_reuse": (
            closefd_false_reuse_result.get("accepted") is True
            and closefd_false_reuse_result.get("stream_fd_differs_from_caller_fd")
            is True
            and closefd_false_reuse_result.get("caller_descriptor_number_reused")
            is True
            and closefd_false_reuse_result.get(
                "stream_fd_differs_from_reused_descriptor"
            )
            is True
            and closefd_false_reuse_result.get("stream_closed_after_reuse_write")
            is True
            and closefd_false_reuse_result.get("source_bytes_exact") is True
            and closefd_false_reuse_result.get("reused_target_bytes_exact") is True
        ),
        "closefd_false_constructor_typeerror_closes_only_owned_duplicate": (
            closefd_false_constructor_result.get("raised_native_type_error") is True
            and closefd_false_constructor_result.get("error_type") == "TypeError"
            and closefd_false_constructor_result.get(
                "caller_fd_retained_after_failure"
            )
            is True
            and isinstance(constructor_failure_event, dict)
            and constructor_failure_event.get("path_role")
            == "manifest_private_write_root"
            and constructor_failure_event.get("exception_type") == "TypeError"
            and constructor_failure_event.get("caller_descriptor_retained") is True
            and isinstance(constructor_cleanup_event, dict)
            and constructor_cleanup_event.get("path_role")
            == "manifest_private_write_root"
            and constructor_cleanup_event.get("duplicate_closed") is True
            and constructor_cleanup_event.get("duplicate_tracking_removed") is True
            and constructor_cleanup_event.get("stale_duplicate_record_absent")
            is True
            and constructor_cleanup_event.get(
                "current_descriptor_tracking_preserved"
            )
            is False
            and constructor_cleanup_event.get("caller_descriptor_retained") is True
            and constructor_cleanup_event.get("cleanup_action")
            == "closed_verified_duplicate"
        ),
        "closefd_false_duplicate_closefd_kwargs_fail_and_cleanup": (
            duplicate_closefd_result.get("raised_native_type_error") is True
            and duplicate_closefd_result.get("error_type") == "TypeError"
            and duplicate_closefd_result.get(
                "caller_fd_retained_after_failure"
            )
            is True
            and isinstance(duplicate_closefd_failure_event, dict)
            and duplicate_closefd_failure_event.get("path_role")
            == "manifest_private_write_root"
            and duplicate_closefd_failure_event.get("exception_type")
            == "TypeError"
            and duplicate_closefd_failure_event.get(
                "caller_descriptor_retained"
            )
            is True
            and isinstance(duplicate_closefd_cleanup_event, dict)
            and duplicate_closefd_cleanup_event.get("path_role")
            == "manifest_private_write_root"
            and duplicate_closefd_cleanup_event.get("duplicate_closed") is True
            and duplicate_closefd_cleanup_event.get(
                "duplicate_tracking_removed"
            )
            is True
            and duplicate_closefd_cleanup_event.get(
                "stale_duplicate_record_absent"
            )
            is True
            and duplicate_closefd_cleanup_event.get(
                "current_descriptor_tracking_preserved"
            )
            is False
            and duplicate_closefd_cleanup_event.get("caller_descriptor_retained")
            is True
            and duplicate_closefd_cleanup_event.get("cleanup_action")
            == "closed_verified_duplicate"
        ),
        "closefd_false_cleanup_preserves_reused_descriptor": (
            reuse_failure_constructor_result.get("raised_type_error") is True
            and reuse_failure_constructor_result.get("error_type") == "TypeError"
            and reuse_failure_constructor_result.get("caller_descriptor_retained")
            is True
            and reuse_failure_constructor_result.get("caller_write_count")
            == len(b"caller-source-control")
            and reuse_failure_constructor_result.get(
                "replacement_descriptor_retained"
            )
            is True
            and reuse_failure_constructor_result.get("replacement_write_count")
            == len(b"replacement-target-control")
            and reuse_failure_constructor_result.get(
                "replacement_descriptor_number_reused"
            )
            is True
            and closefd_false_reuse_failure_source_path.read_bytes()
            == b"caller-source-control"
            and closefd_false_reuse_failure_path.read_bytes()
            == b"replacement-target-control"
            and isinstance(reuse_failure_cleanup_event, dict)
            and reuse_failure_cleanup_event.get("path_role")
            == "manifest_private_write_root"
            and reuse_failure_cleanup_event.get("duplicate_closed") is False
            and reuse_failure_cleanup_event.get(
                "duplicate_tracking_removed"
            )
            is False
            and reuse_failure_cleanup_event.get(
                "stale_duplicate_record_absent"
            )
            is True
            and reuse_failure_cleanup_event.get(
                "current_descriptor_tracking_preserved"
            )
            is True
            and reuse_failure_cleanup_event.get("descriptor_number_reused") is True
            and reuse_failure_cleanup_event.get(
                "replacement_descriptor_preserved"
            )
            is True
            and reuse_failure_cleanup_event.get("cleanup_action")
            == "preserved_reused_or_changed_descriptor"
            and reuse_failure_cleanup_event.get("caller_descriptor_retained")
            is True
        ),
        "external_pre_guard_writer_rejected": (
            external_result["accepted"] is False
            and external_result["error_type"] == "PermissionError"
            and external_rejection_event
        ),
        "external_closefd_false_descriptor_rejected_and_retained": (
            external_closefd_false_result.get("accepted") is False
            and external_closefd_false_result.get("error_type") == "PermissionError"
            and external_closefd_false_result.get("caller_descriptor_retained") is True
            and external_closefd_false_rejection_event
        ),
        "external_hardlink_writer_rejected": (
            hardlink_count_before == 2
            and hardlink_handle_result["accepted"] is False
            and hardlink_handle_result["error_type"] == "PermissionError"
            and hardlink_handle_rejection_event
        ),
        "external_hardlink_closefd_false_rejected_and_retained": (
            hardlink_count_before == 2
            and hardlink_closefd_false_result.get("accepted") is False
            and hardlink_closefd_false_result.get("error_type") == "PermissionError"
            and hardlink_closefd_false_result.get("caller_descriptor_retained")
            is True
            and hardlink_closefd_false_rejection_event
        ),
        "external_hardlink_os_truncating_open_rejected_before_open": (
            hardlink_open_result["accepted"] is False
            and hardlink_open_result["error_type"] == "PermissionError"
            and hardlink_rejection_event
        ),
        "external_hardlink_builtin_truncating_open_rejected_before_open": (
            hardlink_builtin_open_result["accepted"] is False
            and hardlink_builtin_open_result["error_type"] == "PermissionError"
            and hardlink_rejection_event
        ),
        "external_hardlink_source_unchanged": hardlink_source_unchanged,
        "external_hardlink_alias_unchanged": hardlink_alias_unchanged,
        "external_hardlink_unchanged_after_os_trunc_attempt": (
            hardlink_sha_after_os_trunc_attempt == hardlink_source_sha_before
        ),
        "external_hardlink_unchanged_after_builtin_trunc_attempt": (
            hardlink_sha_after_builtin_trunc_attempt == hardlink_source_sha_before
        ),
        "private_reparse_creation_succeeded": (
            reparse_creation["created"] is True
            and junction_alias_absent_before
            and junction_is_reparse_point
            and junction_resolves_to_target
        ),
        "private_reparse_target_is_single_link_regular_file": (
            reparse_target_path.is_file()
            and stat.S_ISREG(reparse_target_path.stat().st_mode)
            and int(reparse_target_path.stat().st_nlink) == 1
        ),
        "private_reparse_writer_rejected": (
            reparse_open_result["accepted"] is False
            and reparse_open_result["error_type"] == "PermissionError"
            and reparse_rejection_event
        ),
        "private_reparse_target_unchanged": reparse_target_unchanged,
        "private_reparse_target_unchanged_after_cleanup": (
            reparse_target_sha_before is not None
            and reparse_target_sha_after_cleanup == reparse_target_sha_before
            and reparse_target_path.is_file()
            and _sha256_file(reparse_target_path) == reparse_target_sha_before
        ),
        "private_reparse_alias_removed_without_target_removal": (
            junction_alias_created_by_probe
            and junction_alias_removed
            and junction_cleanup_job is not None
            and junction_cleanup_job["return_code"] == 0
            and junction_cleanup_job["completed_before_deadline"] is True
            and junction_cleanup_job["active_process_count_at_exit_or_deadline"] == 0
            and junction_cleanup_job["process_tree_closed"] is True
            and junction_cleanup_job["root_process_handles_closed"] is True
            and junction_cleanup_job["remaining_pids_after_close"] == []
            and reparse_target_path.is_file()
            and reparse_target_sha_after_cleanup == reparse_target_sha_before
        ),
        "readonly_synthetic_source_writer_rejected": (
            source_readonly_result["accepted"] is False
            and readonly_rejection_event
        ),
        "readonly_synthetic_source_closefd_false_rejected_and_retained": (
            source_closefd_false_result.get("accepted") is False
            and source_closefd_false_result.get("error_type") == "PermissionError"
            and source_closefd_false_result.get("caller_descriptor_retained") is True
            and source_closefd_false_rejection_event
        ),
        "closed_descriptor_rejected": (
            closed_fd_result["accepted"] is False and closed_rejection_event
        ),
        "closed_descriptor_closefd_false_rejected": (
            closed_fd_closefd_false_result.get("accepted") is False
            and closed_fd_closefd_false_result.get("error_type") == "PermissionError"
            and closed_closefd_false_rejection_event
        ),
        "reused_descriptor_number_is_rejected": (
            reused_fd_same_number is True
            and reused_fd_result["accepted"] is False
        ),
        "reused_readonly_descriptor_closefd_false_rejected_and_retained": (
            reused_fd_same_number is True
            and reused_fd_closefd_false_result.get("accepted") is False
            and reused_fd_closefd_false_result.get("error_type") == "PermissionError"
            and reused_readonly_fd_retained is True
            and reused_closefd_false_rejection_event
        ),
        "non_file_pipe_descriptor_rejected": (
            non_file_result["accepted"] is False and pipe_rejection_event
        ),
        "non_file_pipe_closefd_false_rejected_and_retained": (
            non_file_closefd_false_result.get("accepted") is False
            and non_file_closefd_false_result.get("error_type") == "PermissionError"
            and pipe_descriptor_retained is True
            and pipe_closefd_false_rejection_event
        ),
        "synthetic_source_unchanged": source_sha_unchanged,
        "external_file_empty": external_path.stat().st_size == 0,
        "guarded_descriptor_records_empty_at_exit": (
            guarded_descriptor_records_at_exit == 0
        ),
    }

    receipt = {
        "schema": "f12-fdopen-guard-roles.v7",
        "status": (
            "passed_fd_role_guard"
            if all(assertions.values())
            else "failed_fd_role_guard"
        ),
        "assertions": assertions,
        "fd_guard_event_window_bindings": fd_guard_event_window_bindings,
        "fd_guard_event_windows": fd_guard_event_windows,
        "fdopen_event_integer_path_expected": True,
        "guarded_descriptor_records_at_exit_count": (
            guarded_descriptor_records_at_exit
        ),
        "private_writer": private_result,
        "extended_path_matrix": extended_path_matrix,
        "extended_private_identity_event": extended_private_identity_event,
        "closefd_false_private_writer": closefd_false_result,
        "closefd_false_number_reuse": closefd_false_reuse_result,
        "closefd_false_constructor_failure": closefd_false_constructor_result,
        "closefd_false_constructor_failure_event": constructor_failure_event,
        "closefd_false_constructor_cleanup_event": constructor_cleanup_event,
        "closefd_false_duplicate_closefd_failure": duplicate_closefd_result,
        "closefd_false_duplicate_closefd_failure_event": (
            duplicate_closefd_failure_event
        ),
        "closefd_false_duplicate_closefd_cleanup_event": (
            duplicate_closefd_cleanup_event
        ),
        "closefd_false_reuse_failure": reuse_failure_constructor_result,
        "closefd_false_reuse_failure_cleanup_event": reuse_failure_cleanup_event,
        "external_pre_guard_writer": external_result,
        "external_closefd_false_writer": external_closefd_false_result,
        "external_hardlink_alias": {
            "path_role": "private_alias_to_external_qa_file",
            "link_count_before": hardlink_count_before,
            "pre_guard_handle_rejected": not hardlink_handle_result["accepted"],
            "pre_guard_handle_result": hardlink_handle_result,
            "closefd_false_pre_guard_handle_result": hardlink_closefd_false_result,
            "os_truncating_open_rejected": not hardlink_open_result["accepted"],
            "os_truncating_open_result": hardlink_open_result,
            "builtin_truncating_open_rejected": not hardlink_builtin_open_result["accepted"],
            "builtin_truncating_open_result": hardlink_builtin_open_result,
            "source_sha256_unchanged": hardlink_source_unchanged,
            "alias_sha256_unchanged": hardlink_alias_unchanged,
            "source_sha_after_os_trunc_attempt": hardlink_sha_after_os_trunc_attempt,
            "source_sha_after_builtin_trunc_attempt": hardlink_sha_after_builtin_trunc_attempt,
        },
        "private_reparse_alias": {
            **reparse_creation,
            "junction_detected": junction_is_reparse_point,
            "resolved_target_matches": junction_resolves_to_target,
            "alias_absent_before_probe": junction_alias_absent_before,
            "alias_created_by_probe": junction_alias_created_by_probe,
            "inspection_error": junction_inspection_error,
            "paths": {
                "alias_directory": str(reparse_alias_dir),
                "target_directory": str(reparse_target_dir),
                "target_file": str(reparse_target_path),
            },
            "open_rejected": not reparse_open_result["accepted"],
            **reparse_open_result,
            "target_sha256_unchanged": reparse_target_unchanged,
            "target_sha256_before": reparse_target_sha_before,
            "target_sha256_after_attempt": reparse_target_sha_after_attempt,
            "target_sha256_after_cleanup": reparse_target_sha_after_cleanup,
            "cleanup_job": junction_cleanup_job,
            "cleanup_error": junction_cleanup_error,
            "alias_removed": junction_alias_removed,
            "alias_inspection_error": junction_alias_inspection_error,
        },
        "read_only_synthetic_source_as_writer": source_readonly_result,
        "read_only_synthetic_source_closefd_false_writer": (
            source_closefd_false_result
        ),
        "closed_descriptor": closed_fd_result,
        "closed_descriptor_closefd_false": closed_fd_closefd_false_result,
        "descriptor_reuse": {
            "same_descriptor_number": reused_fd_same_number,
            **reused_fd_result,
            "closefd_false_result": reused_fd_closefd_false_result,
            "read_only_descriptor_retained": reused_readonly_fd_retained,
        },
        "non_file_pipe_descriptor": non_file_result,
        "non_file_pipe_closefd_false": {
            **non_file_closefd_false_result,
            "descriptor_retained_after_rejection": pipe_descriptor_retained,
        },
        "source_sha256_unchanged": source_sha_unchanged,
        "private_writer_bytes_sha256": (
            _sha256_file(private_path) if private_path.is_file() else None
        ),
        "private_writer_bytes_exact": private_writer_bytes_exact,
        "closefd_false_private_writer_sha256": (
            _sha256_file(closefd_false_path)
            if closefd_false_path.is_file()
            else None
        ),
        "closefd_false_reuse_source_sha256": (
            _sha256_file(closefd_false_reuse_source_path)
            if closefd_false_reuse_source_path.is_file()
            else None
        ),
        "closefd_false_reuse_target_sha256": (
            _sha256_file(closefd_false_reuse_target_path)
            if closefd_false_reuse_target_path.is_file()
            else None
        ),
        "external_file_empty": external_path.stat().st_size == 0,
        "fd_guard_events": list(_F12_FD_GUARD_EVENTS),
        "stat_mode_regular_file": stat.S_ISREG(private_path.stat().st_mode)
        if private_path.exists()
        else False,
    }
    _write_json_create_only(qa_root / "fdopen-guard-role-receipt.json", receipt)
    assert all(assertions.values()), receipt
