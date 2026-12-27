"""
Build the developer sandbox (docs/sandbox.md) into a new company file, check
SlowBooks Pro's own forms and reports against the expected answers, and write
the answers.

    python3 scripts/build_sandbox.py /tmp/sandbox.db --answers /tmp/answers

The file must not exist yet. To fill a new, empty PostgreSQL database
instead, leave the file out and put its address in SANDBOX_DATABASE_URL, so
no password is on the command line.

After changing the books or the answers, write the copy the docs carry:

    python3 scripts/build_sandbox.py /tmp/sandbox.db --answers docs/sandbox

Companies -> Make a developer sandbox builds the same books in a company of
its own; the data lives in app/seed/sandbox_books.py.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Before the app is imported: whatever company this checkout runs on is not
# opened here.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models  # noqa: E402,F401
from app.seed import sandbox_answers  # noqa: E402
from app.services import company_service, sandbox_company  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the developer sandbox and its expected answers."
    )
    parser.add_argument("file", nargs="?", help="the new company file to make")
    parser.add_argument("--answers", help="folder to write the expected answers in")
    args = parser.parse_args(argv)

    url = os.environ.get("SANDBOX_DATABASE_URL")
    if args.file:
        path = Path(args.file).resolve()
        if path.exists():
            parser.error(f"{path} is there already; the sandbox needs a new file")
        path.parent.mkdir(parents=True, exist_ok=True)
        url = "sqlite:///" + path.as_posix()
    elif not url:
        parser.error("name a new file, or set SANDBOX_DATABASE_URL")

    company_service._init_company_db(url, company_name=sandbox_company.SANDBOX_NAME)
    made = sandbox_company._fill(url)
    print("Built: " + ", ".join(f"{n} {what}" for what, n in made.items()))

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            answers = sandbox_answers.check(session)
    except sandbox_answers.SandboxMismatch as found:
        print(f"SlowBooks Pro and the expected answers differ:\n{found}")
        return 1
    finally:
        engine.dispose()
    print(
        "Every other figure agrees; these are known to differ:"
        if answers["differences"]
        else "Every figure agrees."
    )
    for d in answers["differences"]:
        print(f"  {d['figure']}: {d['expected']} expected, {d['slowbooks_pro']} here")
    if args.answers:
        folder = Path(args.answers)
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in (
            ("expected-answers.json", sandbox_answers.as_json(answers)),
            ("expected-answers.md", sandbox_answers.as_markdown(answers)),
        ):
            (folder / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote the answers in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
