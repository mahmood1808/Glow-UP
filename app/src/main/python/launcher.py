"""يشغل تطبيق Flask جوه الموبايل على 127.0.0.1."""
import os
import sys
import threading

_port = None


def reminder(app_dir, data_dir):
    """نص التنبيه اليومي (JSON)، أو فاضي لو مفيش داعي."""
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)
    import reminders

    return reminders.message(data_dir)


def start(app_dir, data_dir):
    global _port
    if _port:
        return _port
    os.environ["GLOWUP_DATA"] = data_dir
    os.environ["GLOWUP_ANDROID"] = "1"
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)
    from werkzeug.serving import make_server
    from app import create_app

    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _port = server.server_port
    return _port
