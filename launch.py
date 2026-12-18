import http.client
from pathlib import Path
import subprocess
import sys
import time
import webbrowser


def ready():
    c=http.client.HTTPConnection("127.0.0.1",18772,timeout=2)
    try:
        c.request("GET","/")
        r=c.getresponse()
        return r.getheader("X-Council-Version")=="1.0" and b'name="council"' in r.read()
    except OSError:
        return False
    finally:
        c.close()


if not ready():
    entry="local_session.py" if "--local-project" in sys.argv else "server.py"
    p=subprocess.Popen([sys.executable,"-B","-X","utf8",entry],
        cwd=Path(__file__).resolve().parent,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    for _ in range(40):
        time.sleep(.15)
        if ready() or p.poll() is not None:
            break
if not ready():
    raise SystemExit("启动失败，请检查 18772 端口")
if "--serve" not in sys.argv:
    webbrowser.open("http://127.0.0.1:18772/")
