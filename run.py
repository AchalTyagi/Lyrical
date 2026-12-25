"""Start a Lyrical component: app (default), settings or logs."""

import sys


def main():
    component = sys.argv[1] if len(sys.argv) > 1 else "app"
    sys.argv = sys.argv[:1]
    if component == "app":
        from main import main as start
    elif component == "settings":
        from settings.settings_ui.window import main as start
    elif component == "logs":
        from log_viewer import main as start
    else:
        raise SystemExit("Usage: python run.py [app|settings|logs]")
    return start()


if __name__ == "__main__":
    raise SystemExit(main())
