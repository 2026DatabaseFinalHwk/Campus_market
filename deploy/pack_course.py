"""本地打包，不包含 .env、用户上传、数据导出或测试密码。"""
from pathlib import Path
import ast
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def pack(target, *, email=False, sysu=False):
    if email and sysu:
        raise ValueError("不能同时打包邮箱与统一认证入口")
    # 975b58c 是安装器检查的云端原站版本。本地从当前仓库的受控文件打包。
    files = set(subprocess.check_output(["git", "ls-files", "-z", "backend", "frontend", "database"],
                                        cwd=ROOT).decode().split("\0"))
    if not {"backend/course_server.py", "backend/sysu_sso.py", "frontend/shared/account.js"} <= files:
        raise RuntimeError("请从包含课程部署模块的 Git 版本打包")
    # 独立校内测试工具仅随统一认证包分发。
    files.discard("backend/sysu_check.py")
    files.add("database/reconcile_wallets.sql")
    if sysu:
        files.add("backend/sysu_check.py")
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            file = ROOT/name
            if not name or file.name.startswith("."):
                continue
            if name.startswith("backend/") and file.suffix != ".py":
                continue
            if name.startswith("database/") and file.name not in {"check_marketplace.sql", "reconcile_wallets.sql"}:
                continue
            if name.startswith("frontend/") and file.suffix not in (".html", ".css", ".js", ".jpg", ".json", ".svg", ".md"):
                raise RuntimeError(name)
            if file.suffix == ".py":
                ast.parse(file.read_text(encoding="utf-8-sig"), feature_version=(3, 10))
            z.write(file, "release/"+name)
        if sysu:
            z.write(ROOT/"backend/requirements.txt", "requirements.txt")
            z.write(ROOT/"deploy/sysu_install.py", "__main__.py")
            z.write(ROOT/"deploy/course_install.py", "course_install.py")
            z.write(ROOT/"deploy/SYSU.md", "README.md")
            z.write(ROOT/"tests/sysu_flow.py", "tests/sysu_flow.py")
            z.write(ROOT/"tests/test_sysu_sso.py", "tests/test_sysu_sso.py")
        elif email:
            z.write(ROOT/"deploy/email_install.py", "__main__.py")
            z.write(ROOT/"deploy/course_install.py", "course_install.py")
            z.write(ROOT/"deploy/EMAIL.md", "README.md")
            z.write(ROOT/"tests/email_flow.py", "tests/email_flow.py")
            z.write(ROOT/"tests/test_student_mail.py", "tests/test_student_mail.py")
        else:
            z.write(ROOT/"deploy/course_install.py", "__main__.py")
            z.write(ROOT/"deploy/COURSE.md", "README.md")
        z.write(ROOT/"tests/course_flow.py", "tests/course_flow.py")
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None and len([k for k in z.namelist() if k.endswith(".jpg")]) == 111
        print("ZIP OK", len(z.namelist()), target)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--email", action="store_true", help="打包校园邮箱升级版")
    modes.add_argument("--sysu", action="store_true", help="打包中大统一认证版")
    args = parser.parse_args()
    pack(args.target.resolve(), email=args.email, sysu=args.sysu)
