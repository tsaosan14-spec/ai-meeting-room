"""只收录允许公开的源文件，校验后生成独立项目包。"""
import hashlib
import io
from pathlib import Path
import re
import zipfile

ROOT=Path(__file__).resolve().parent
FILES=(".gitignore",".github/workflows/checks.yml","weizhuo.svg","app.css","app.js","benchmark.py",
       "CONTRIBUTING.md","engine.py","index.html","launch.py","members.py","README.md","README.en.md",
       "SECURITY.md","server.py","test_budget.py","test_council.py","package_release.py",
       "启动智囊团.cmd","providers.py","test_live.py","research.py","test_research.py",
       "test_ui.js","EXAMPLE.md","LICENSE","CHANGELOG.md","review.py","test_review.py",
       ".gitattributes","model_client.py","tiers.py","scheduler.py","brainstorm.py","secretary.py","storage.py","test_release.py","test_state.py","adapters.py","test_adapters.py","test_anti_anchor.py","member_directory.py","test_directory.py","acp_client.py","test_acp.py","antigravity_client.py","test_antigravity.py","test_trio.py","codex_client.py","test_codex.py")


def check(path):
    if path.is_symlink() or path.resolve() != path or not path.is_file():
        raise ValueError(path.name)
    raw=path.read_bytes()
    if not raw:
        raise ValueError(path.name)
    text=raw.decode("utf-8")
    if re.search(r"(?:sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9_]{24,}|github_pat_[A-Za-z0-9_]{30,}|[A-Za-z]:[\\/]Users[\\/]|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})",text):
        raise ValueError("请人工检查可能包含隐私的文件 "+path.name)
    raw=raw.replace(b"\r\n", b"\n")
    return raw.replace(b"\n", b"\r\n") if path.suffix==".cmd" else raw


def build():
    # 固定顺序、行尾和时间，避免打包机的本地元数据进入发布物。
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w") as z:
        for name in sorted(FILES):
            entry=zipfile.ZipInfo("weizhuo/"+name)
            entry.create_system=3
            entry.external_attr=0o100644 << 16
            z.writestr(entry,check(ROOT/name))
    return stream.getvalue()


if __name__=="__main__":
    data=build()
    digest=hashlib.sha256(data).hexdigest()
    out=ROOT/("weizhuo-v1.1.0-"+digest[:12]+".zip")
    if not out.exists():
        with out.open("xb") as stream:
            stream.write(data)
    if out.is_symlink() or out.read_bytes()!=data:
        raise ValueError("现有发布包与期望内容不一致")
    print(out.name)
