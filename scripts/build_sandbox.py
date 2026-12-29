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

The construction sandbox (app/seed/sandbox_construction.py) is built and
written the same way, into files of its own names:

    python3 scripts/build_sandbox.py /tmp/construction.db --kind construction \
        --answers docs/sandbox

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
from app.seed import sandbox_answers, sandbox_construction_answers  # noqa: E402
from app.services import company_service, sandbox_company  # noqa: E402

# kind: (its answers, the name its two answer files begin with)
ANSWERS = {
    sandbox_company.DEFAULT_KIND: (sandbox_answers, "expected-answers"),
    "construction": (sandbox_construction_answers, "construction-expected-answers"),
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the developer sandbox and its expected answers."
    )
    parser.add_argument("file", nargs="?", help="the new company file to make")
    parser.add_argument("--answers", help="folder to write the expected answers in")
    parser.add_argument(
        "--kind",
        choices=sorted(ANSWERS),
        default=sandbox_company.DEFAULT_KIND,
        help="which sandbox to build (the first one when left out)",
    )
    args = parser.parse_args(argv)
    kind = sandbox_company.KINDS[args.kind]
    answers_for, stem = ANSWERS[args.kind]

    url = os.environ.get("SANDBOX_DATABASE_URL")
    if args.file:
        path = Path(args.file).resolve()
        if path.exists():
            parser.error(f"{path} is there already; the sandbox needs a new file")
        path.parent.mkdir(parents=True, exist_ok=True)
        url = "sqlite:///" + path.as_posix()
    elif not url:
        parser.error("name a new file, or set SANDBOX_DATABASE_URL")

    company_service._init_company_db(url, company_name=kind.name)
    made = sandbox_company._fill(url, kind.key)
    print("Built: " + ", ".join(f"{n} {what}" for what, n in made.items()))

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            answers = answers_for.check(session)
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
            (f"{stem}.json", answers_for.as_json(answers)),
            (f"{stem}.md", answers_for.as_markdown(answers)),
        ):
            (folder / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote the answers in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
