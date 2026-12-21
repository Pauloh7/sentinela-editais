"""Opens, updates and closes the GitHub issues about the failures of a run (rules in ``sentinela/alerts.py``).

Usage, in the workflow: ``python scripts/failure_issues.py data/runs/<timestamp>/result.json --link <run address>
--assignee <user> --step "Collect=success"``. A file that does not exist is a run that did not get to write its result.

It talks to GitHub with the ``gh`` command, which needs ``GH_TOKEN`` with write access to the issues. With
``--dry-run`` it still reads the open issues, but only prints what it would do.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinela.alerts import RUN, Action, plan

LABEL = "collection-failure"
"""Label of these issues, which is how the next run finds them."""


def gh(*arguments: str, text: str | None = None) -> str:
    """Runs the ``gh`` command.

    Args:
        arguments: Arguments of the command.
        text: Standard input, which is how a body goes in (``--body-file -``).

    Returns:
        The standard output.

    Raises:
        subprocess.CalledProcessError: If the command fails; its error output is already on the log.
    """
    done = subprocess.run(["gh", *arguments], input=text, stdout=subprocess.PIPE, encoding="utf-8", check=True)
    return done.stdout


def title(subject: str) -> str:
    """Title of the issue.

    Args:
        subject: City, or ``RUN``.

    Returns:
        The title.
    """
    return "The daily collection did not finish" if subject == RUN else f"{subject}: collection needs attention"


def apply(action: Action, assignee: str) -> None:
    """Applies one decision on GitHub.

    Args:
        action: The decision.
        assignee: Who is assigned to a new issue, and so is notified.
    """
    if action.kind == "open":
        heading = ("--title", title(action.subject), "--label", LABEL, "--assignee", assignee)
        gh("issue", "create", *heading, "--body-file", "-", text=action.text)
    elif action.kind == "update":
        gh("issue", "edit", str(action.issue), "--body-file", "-", text=action.text)
    else:
        gh("issue", "comment", str(action.issue), "--body-file", "-", text=action.text)
        if action.kind == "close":
            gh("issue", "close", str(action.issue))


def main(arguments: list[str] | None = None) -> None:
    """Reads the result and the open issues, and applies the decisions.

    Args:
        arguments: Command-line arguments; those of the process if not given.
    """
    parser = argparse.ArgumentParser(description="Keeps one GitHub issue per failure of the collection.")
    parser.add_argument("result", type=Path, help="result.json of the run")
    parser.add_argument("--link", required=True, help="address of the run")
    parser.add_argument("--assignee", required=True, help="who is notified of a new issue")
    parser.add_argument("--step", action="append", default=[], metavar="NAME=OUTCOME", help="outcome of a step")
    parser.add_argument("--dry-run", action="store_true", help="only print what would be done")
    options = parser.parse_args(arguments)
    steps = dict(step.rsplit("=", 1) for step in options.step)
    run: dict[str, Any] | None = None
    if options.result.is_file():
        run = json.loads(options.result.read_text(encoding="utf-8"))
    if not options.dry_run:
        # On every run, and not only on a failure: a missing permission shows up now, not on the day it is needed.
        gh("label", "create", LABEL, "--force", "--color", "d9480f", "--description", "Opened and closed by the run")
    listed = gh("issue", "list", "--label", LABEL, "--state", "open", "--limit", "1000", "--json", "number,body")
    actions = plan(run, steps, json.loads(listed), options.link)
    for action in actions:
        print(f"{action.kind} {f'#{action.issue}' if action.issue else 'new issue'}: {action.subject}")
        if options.dry_run:
            print(action.text)
        else:
            apply(action, options.assignee)
    print(f"{len(actions)} change(s) to the issues")


if __name__ == "__main__":
    main()
