"""Shared error logging for Lyrical."""

import logging
import logging.handlers
import os
import sys
import threading


_LOG_BASE = (
    os.environ.get("LOCALAPPDATA")
    or os.environ.get("XDG_STATE_HOME")
    or os.path.join(os.path.expanduser("~"), ".local", "state")
)
LOG_PATH = os.path.join(_LOG_BASE, "Lyrical", "logs", "lyrical.log")
_LOGGER = logging.getLogger("lyrical")
_CONFIGURED = False


def _handle_uncaught_main_exception(exc_type, exc_value, exc_traceback):
    """Record uncaught main-thread exceptions while preserving normal KeyboardInterrupt output."""
    if issubclass(exc_type, KeyboardInterrupt):
        if sys.__stderr__ is not None:
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    if issubclass(exc_type, SystemExit):
        return
    _LOGGER.critical(
        "Unhandled exception in the main thread",
        exc_info=(exc_type, exc_value, exc_traceback),
    )


def _handle_uncaught_thread_exception(args):
    """Record uncaught worker-thread exceptions so background failures reach the log."""
    if issubclass(args.exc_type, KeyboardInterrupt):
        threading.__excepthook__(args)
        return
    if issubclass(args.exc_type, SystemExit):
        return
    thread_name = args.thread.name if args.thread is not None else "unknown"
    _LOGGER.critical(
        "Unhandled exception in thread %s",
        thread_name,
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )


def configure_logging():
    """Configure the shared rotating error log and Python exception hooks once."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_PATH,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.ERROR)
    file_handler.setFormatter(formatter)
    _LOGGER.addHandler(file_handler)

    if sys.stderr is not None:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(logging.ERROR)
        console_handler.setFormatter(formatter)
        _LOGGER.addHandler(console_handler)

    _LOGGER.setLevel(logging.ERROR)
    _LOGGER.propagate = False
    sys.excepthook = _handle_uncaught_main_exception
    threading.excepthook = _handle_uncaught_thread_exception
    _CONFIGURED = True


def get_logger(name):
    """Return a consistently named project logger after initializing shared handlers."""
    configure_logging()
    if name == "__main__":
        name = "main"
    if not name.startswith("lyrical"):
        name = f"lyrical.{name}"
    return logging.getLogger(name)
