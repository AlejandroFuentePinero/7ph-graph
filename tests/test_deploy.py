"""The deploy script's guards over the artifact bundle (``scripts/deploy_space.sh``).

These run the real script as a deploy would, with ``GRAPH7PH_DB`` pointed at a
bundle, and assert on its exit status and message. The Hub is stubbed out rather
than reached: a fake ``uvx`` early on ``PATH`` fails the Space-exists check, so a
run that gets that far proves it cleared the guards without uploading anything.

``uv`` is stubbed nowhere except over the baseline gate, and there only for the
one test that has to get past it (see ``passing_gate``): the script asks the
package for its database filename and for its judgement on the bundle's
provenance through ``uv run``, so these need ``uv`` on ``PATH`` and this project
importable. A failure in every test here at once usually means that, and not the
deploy path.
"""

import os
import platform
import shutil
import subprocess
import sys
import tomllib
from contextlib import chdir
from pathlib import Path

import pytest

from graph7ph.db import DB_FILENAME
from graph7ph.provenance import provenance_path, stamp

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "deploy_space.sh"


# The commit every deploy here is made from, as the stand-in `git` names HEAD.
COMMIT = "0123456789abcdef0123456789abcdef01234567"

# The commit the Space was running before, as the stand-in Hub names its last deploy.
PREVIOUS = "fedcba9876543210fedcba9876543210fedcba98"

# Where the stand-in Space answers: its own Hub address and a custom domain.
HUB_ADDRESS = "someone-some-space.hf.space"
PUBLISHED = "www.example.org"

# The checkout is a boundary too: what git calls uncommitted is answered from
# FAKE_CHANGES, filtered by the paths asked about as git filters them, so no test
# depends on the state of the tree it happens to run in. That matters here more
# than most places, because several sessions edit this checkout at once and the
# script under test is the real one, run against the real repo. Every other `git`
# call reaches the real one.
FAKE_GIT = '''
import os
import sys

args = sys.argv[1:]
if args[:2] == ["status", "--porcelain"]:
    asked = args[args.index("--") + 1:]
    for path in filter(None, os.environ.get("FAKE_CHANGES", "").split("|")):
        if any(path == spec or path.startswith(spec + "/") for spec in asked):
            print(" M " + path)
elif args == ["rev-parse", "HEAD"]:
    print(os.environ["FAKE_COMMIT"])
else:
    os.execv(os.environ["REAL_GIT"], ["git", *args])
'''

# A Hub that says the Space exists and records an upload instead of making one,
# keeping a copy of what it was handed. Stubbed at the library rather than inside the script, so the script under test
# is the one that ships: it shells out to `uvx --from huggingface_hub python`, and
# this is what that import resolves to.
FAKE_HUB = '''
import os
import shutil


def repo_exists(repo_id, repo_type=None):
    return True


class _Commit:
    # The Space is named for its last upload: this run's, once one has been made.
    def __init__(self):
        made = os.path.isdir(os.environ["FAKE_UPLOADED"])
        self.title = "Deploy " + os.environ["FAKE_COMMIT" if made else "FAKE_PREVIOUS"]


class _Runtime:
    # The Hub's own record of a Space, in the shape `space_info` hands it back:
    # the stage it is at, the commit it runs, and the addresses it answers at.
    raw = {
        "stage": os.environ["FAKE_STAGE"],
        "sha": "the-space-head",
        "domains": [{"domain": name, "stage": "READY"}
                    for name in os.environ["FAKE_DOMAINS"].split("|")],
    }


class _Space:
    sha = "the-space-head"
    runtime = _Runtime()


class HfApi:
    def upload_folder(self, *, folder_path, repo_id, repo_type, delete_patterns,
                      commit_message):
        # Handed files it already holds, the Hub makes no commit and says so.
        if os.environ["FAKE_UNCHANGED"]:
            print("No files have been modified since last commit.")
            return "https://hub.invalid/" + repo_id
        shutil.copytree(folder_path, os.environ["FAKE_UPLOADED"])
        print("UPLOADED", repo_id, commit_message)
        return "https://hub.invalid/" + repo_id

    def list_repo_commits(self, repo_id, *, repo_type):
        return [_Commit()]

    def space_info(self, repo_id):
        return _Space()
'''


def _stand_ins(home: Path, uvx: str) -> Path:
    """A ``PATH`` prefix holding the given ``uvx`` and the stand-in ``git``."""
    bin_dir = home / "bin"
    bin_dir.mkdir(parents=True)
    (home / "fake_git.py").write_text(FAKE_GIT)
    for name, body in [
        ("uvx", uvx),
        ("git", f'exec "{sys.executable}" "{home / "fake_git.py"}" "$@"'),
    ]:
        stub = bin_dir / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    return bin_dir


@pytest.fixture
def no_hub(tmp_path) -> Path:
    """A ``PATH`` prefix whose ``uvx`` refuses, so no run can reach the Hub."""
    return _stand_ins(tmp_path / "no-hub", "exit 1")


@pytest.fixture
def recording_hub(tmp_path) -> Path:
    """A ``PATH`` prefix whose ``uvx`` reaches ``FAKE_HUB`` and nothing else.

    The script calls ``uvx --from huggingface_hub python -c <code>``, so the code
    it wants run is the fifth argument, and the stand-in module is put on the
    import path for that one interpreter.
    """
    home = tmp_path / "recording-hub"
    bin_dir = _stand_ins(home, f'PYTHONPATH="{home}" exec "{sys.executable}" -c "$5"')
    (home / "huggingface_hub.py").write_text(FAKE_HUB)
    return bin_dir


@pytest.fixture
def passing_gate(tmp_path) -> Path:
    """A ``PATH`` prefix whose ``uv`` answers the baseline gate green, and PyPI.

    The one guard no bundle a test can build will ever clear honestly: the gate
    re-runs every case in ``baseline.CASES`` against the checked-in oracle, which
    holds the real graph's answers, so a tmp bundle cannot pass it and the real
    graph cannot be built here. What the deploy script contributes is the wiring, and that is what
    this stubs for: the gate's own verdict is graded in tests/test_cli.py, and
    ``test_a_bundle_whose_graph_the_engine_will_not_open_is_refused`` runs the
    real one.

    PyPI is the other boundary, and it sits past the gate, so it is answered here
    too: the Space's install is resolved before anything is uploaded (issue #298).
    The stand-in records what the resolver was asked, each file as it stood, and
    refuses in the resolver's words when a test says the Space could not install it.

    The browser is the third, and it sits past the upload: the deploy ends by loading
    the published address (issue #315). The stand-in records the addresses it was
    asked to load and reports the page as a test says it was. What the real check
    makes of a page is graded in tests/test_check_live_page.py. The stand-in answers
    only for a script that exists, so a deploy that named the wrong file would reach
    the real ``uv`` and fail there.

    Only those three are answered. Every other ``uv`` the script runs is handed to
    the real one, because the script asks the package for its database filename and
    its provenance judgement through ``uv run python``, and writes the Space's
    requirements with ``uv export``, and those must stay honest.
    """
    real_uv = shutil.which("uv")
    # Named here rather than left to become the string "None" inside the stub,
    # which would fail every `uv` the script runs with a message naming neither
    # `uv` nor this fixture, and so would not read as the missing-`uv` failure the
    # module docstring tells the reader to expect.
    assert real_uv, "these tests need `uv` on PATH; see the module docstring"
    bin_dir = tmp_path / "gate"
    bin_dir.mkdir()
    stub = bin_dir / "uv"
    stub.write_text(
        '#!/bin/sh\n'
        'if [ "$2" = "graph7ph" ] && [ "$3" = "baseline" ]; then exit 0; fi\n'
        'if [ "$1 $2" = "pip compile" ]; then\n'
        '    for arg in "$@"; do printf "%s\\n" "$arg"; [ -f "$arg" ] && cat "$arg"; done'
        ' >> "$FAKE_RESOLVED"\n'
        '    [ -z "$FAKE_UNINSTALLABLE" ] || { echo "$FAKE_UNINSTALLABLE" >&2; exit 1; }\n'
        '    exit 0\n'
        'fi\n'
        'if [ "$1 $2" = "run python" ] && [ -f "$3" ] &&'
        ' [ "$(basename "$3")" = "check_live_page.py" ]; then\n'
        '    shift 3; printf "%s\\n" "$@" >> "$FAKE_CHECKED"\n'
        '    [ -z "$FAKE_BROKEN" ] || { echo "$FAKE_BROKEN"; exit 1; }\n'
        '    exit 0\n'
        'fi\n'
        f'exec "{real_uv}" "$@"\n'
    )
    stub.chmod(0o755)
    return bin_dir


def _deploy(
    artifact: Path, no_hub: Path, *also: Path, changes: str = "", uninstallable: str = "",
    stage: str = "RUNNING", domains: tuple[str, ...] = (HUB_ADDRESS, PUBLISHED),
    broken: str = "", unchanged: bool = False,
) -> subprocess.CompletedProcess:
    """Run the script as a caller standing outside the repo with a relative bundle.

    Both halves of that are load-bearing, and together they are what make the
    probes' absolute artifact path falsifiable. A ``GRAPH7PH_DB`` of ``graph``
    means the caller's ``graph``, and a probe that has cd'd to the repo root is not
    standing where the caller stood, so it resolves that name against the wrong
    directory. Handed an absolute path from the repo root instead, as these tests
    did until issue #71, a probe that resolved it wrongly would still land on the
    right artifact and pass.

    ``no_hub`` stays a required argument, and any further ``PATH`` prefix comes
    after it, so that no call can be written that leaves the Hub unstubbed. The
    order between them does not matter, since each stub holds a different command.
    ``recording_hub`` goes in the same place when a test has to see the upload.

    ``changes`` is what the stand-in ``git`` reports as uncommitted, paths joined
    by ``|``. Empty, the default, is a checkout with nothing outstanding.
    ``uninstallable`` is what the stand-in resolver refuses with; empty, it accepts.
    ``stage`` and ``domains`` are what the stand-in Hub says of the Space once the
    upload is in, and ``broken`` is what the stand-in browser says it saw at the
    address; empty, the page is drawn. ``unchanged`` is a Space that already holds
    every file it is handed, where the Hub makes no commit.
    What the stand-ins record lands beside them: see ``_recorded``.
    """
    return subprocess.run(
        [str(SCRIPT), "someone/some-space"],
        cwd=artifact.parent,
        env={
            **os.environ,
            "GRAPH7PH_DB": artifact.name,
            "PATH": os.pathsep.join([str(no_hub), *map(str, also), os.environ["PATH"]]),
            "FAKE_CHANGES": changes,
            "FAKE_COMMIT": COMMIT,
            "REAL_GIT": shutil.which("git"),
            "FAKE_UNINSTALLABLE": uninstallable,
            "FAKE_UPLOADED": str(_recorded(no_hub) / "uploaded"),
            "FAKE_RESOLVED": str(_recorded(no_hub) / "resolved.txt"),
            "FAKE_PREVIOUS": PREVIOUS,
            "FAKE_STAGE": stage,
            "FAKE_DOMAINS": "|".join(domains),
            "FAKE_BROKEN": broken,
            "FAKE_UNCHANGED": "1" if unchanged else "",
            "FAKE_CHECKED": str(_recorded(no_hub) / "checked.txt"),
        },
        capture_output=True,
        text=True,
    )


def _recorded(hub: Path) -> Path:
    """Where a run's stand-ins leave what they were handed: ``uploaded/`` is the
    folder the Hub was given, ``resolved.txt`` what the resolver was asked, and
    ``checked.txt`` the addresses the browser was sent to."""
    return hub.parent


def _bundle(tmp_path) -> Path:
    """A bundle fit to ship: settled, and stamped with today's sources.

    The database and the build stamp are what the guards look for, so the two
    ingestion reports a real bundle also carries are left out rather than staged
    as scenery. The stamp is written by ``provenance.stamp`` rather than
    hand-authored, so these fixtures cannot drift from the shape the build
    writes and the guard reads. It is a real digest of the working tree, which is
    what makes a bundle here deployable without building one: the database is
    pretend, but the question the staleness guard asks is about the sources, and
    the answer to that is honest.
    """
    artifact = tmp_path / "graph"
    artifact.mkdir()
    (artifact / DB_FILENAME).write_bytes(b"pretend database")
    # Stamped from the repo root, because the digest folds in `curation/pilots.toml`
    # at its relative default and the script's own probe runs from there. Left to
    # inherit pytest's working directory instead, a run started anywhere else would
    # digest the dictionary as absent, and the settled-bundle test below would fail
    # over where pytest was invoked rather than over the guard it is watching.
    with chdir(ROOT):
        stamp(artifact)
    return artifact


@pytest.mark.parametrize("log", [b"", b"unsettled writes"])
def test_a_bundle_carrying_a_write_ahead_log_is_refused(tmp_path, no_hub, log):
    # A clean close folds the log in and removes it, so a `.wal` that is present at
    # all means the build did not close cleanly, whatever its size (issue #50).
    # Emptiness is not proof the writes settled: an interrupted build can leave a
    # log before it has written a byte into it. Note the closing that settles it is
    # the Connection's, not the Database's (tests/test_build.py pins that).
    artifact = _bundle(tmp_path)
    (artifact / f"{DB_FILENAME}.wal").write_bytes(log)

    result = _deploy(artifact, no_hub)

    assert result.returncode != 0
    assert "uncheckpointed write-ahead log" in result.stderr


def test_a_bundle_with_no_database_in_it_is_refused(tmp_path, no_hub):
    # The artifact is a directory now (issue #47), so an existing directory is not
    # proof of a graph: a half-cleared one would stage and ship a Space that dies
    # at startup.
    empty = tmp_path / "graph"
    empty.mkdir()

    result = _deploy(empty, no_hub)

    assert result.returncode != 0
    assert "No graph artifact" in result.stderr


def test_a_bundle_built_from_other_sources_is_refused(tmp_path, no_hub, make_stale):
    # The case this guard exists for (issue #63): an ingest or curation change
    # landed and nobody rebuilt, so the bundle and the package staged beside it
    # are two different builds. The refusal names the artifact's build time,
    # which is what tells the reader which of the two is the stale one.
    artifact = _bundle(tmp_path)
    built_at = make_stale(artifact)

    result = _deploy(artifact, no_hub)

    assert result.returncode != 0
    assert built_at in result.stderr
    assert "graph7ph build" in result.stderr


def test_a_bundle_carrying_no_build_stamp_is_refused(tmp_path, no_hub):
    # Every bundle built before #55, the one in data/graph included. An artifact
    # that cannot say what it was built from cannot be shown to match the code
    # deployed beside it, and the Space would serve a graph nobody can account
    # for.
    artifact = _bundle(tmp_path)
    provenance_path(artifact).unlink()

    result = _deploy(artifact, no_hub)

    assert result.returncode != 0
    assert "no build provenance" in result.stderr


def test_a_bundle_whose_graph_the_engine_will_not_open_is_refused(tmp_path, no_hub):
    # The fourth guard, and the only one that reads the graph rather than stat-ing
    # the bundle around it (issue #71). The fixture's database is a placeholder, so
    # what the gate refuses on here is that it will not open, which is the cheapest
    # bundle the gate can be shown to speak about at all: the regression it exists
    # for needs the real graph and the checked-in oracle, and is graded in
    # tests/test_baseline.py and tests/test_cli.py where both are in reach.
    #
    # The refusal being this particular one is also what says the gate ran where it
    # was meant to, since the two ways of misinvoking it both refuse differently.
    # Run from anywhere but the repo root, it digests `curation/pilots.toml` as
    # absent and refuses on staleness first; pointed at the default artifact rather
    # than at this one, it never sees this database at all. Both were measured
    # against this test, and both fail it.
    artifact = _bundle(tmp_path)

    result = _deploy(artifact, no_hub)

    assert result.returncode != 0
    assert "Cannot open" in result.stderr
    assert str(artifact.resolve()) in result.stderr
    # Refused with the other three, before the staging directory is made, so a
    # bundle that cannot be graded gets no further than one that has no database.
    assert "No Space at" not in result.stderr


def test_a_settled_bundle_is_not_refused(tmp_path, no_hub, passing_gate):
    # The guards have to let a promoted artifact through, or the deploy path is
    # closed. Reaching the Space-exists check is what proves they did: it sits
    # past all four and past the staging block, and the stubbed `uvx` fails it
    # before anything is uploaded, which is why a non-zero status here is the stub
    # and not a refusal. Named messages rather than status alone, so a guard that
    # fired for the wrong reason cannot pass as the stub.
    #
    # The fourth guard is answered green by `passing_gate` rather than cleared,
    # because no bundle assembled here can clear it (see that fixture). So what
    # this still holds is the other three, and everything between the guards and
    # the Hub: the staging block runs for real here and nowhere else.
    #
    # Named for what it can see. It asserts an absence, so deleting the guards
    # outright leaves it green; what it catches is a guard that fires on a good
    # bundle. Deletion is caught by the refusal tests above, which is where that
    # cover belongs.
    result = _deploy(_bundle(tmp_path), no_hub, passing_gate)

    assert "No graph artifact" not in result.stderr
    assert "uncheckpointed write-ahead log" not in result.stderr
    assert "Refusing to deploy" not in result.stderr
    assert "No Space at someone/some-space" in result.stderr


@pytest.mark.parametrize(
    "changed",
    [
        "src/graph7ph/query.py",
        "app.py",
        "pyproject.toml",
        "uv.lock",
        "deploy/README.md",
        "curation/pilots.toml",
    ],
)
def test_changes_no_commit_holds_are_refused_before_anything_is_staged(
    tmp_path, no_hub, changed
):
    # The script stages the working tree, and several sessions edit this checkout
    # at once, so without this guard another session's half-made edit ships with
    # whatever deploy runs next (issue #299). The staleness guard does not catch
    # it: the bundle was built from that same tree, so the two agree.
    #
    # `curation/` is not staged, but the graph is built from it and that guard
    # holds the bundle to the tree's copy, so it has to be committed for the commit
    # the Space names to account for the graph as well as the code.
    result = _deploy(_bundle(tmp_path), no_hub, changes=changed)

    assert result.returncode != 0
    assert "changes no commit holds" in result.stderr
    assert changed in result.stderr
    assert "No Space at" not in result.stderr


def test_changes_to_what_does_not_ship_hold_nothing_back(tmp_path, no_hub, passing_gate):
    # A doc being edited or a test being written is no reason to refuse: neither
    # reaches the Space or the graph. Reaching the Space-exists check is what says
    # the deploy went on, as in the settled-bundle test above.
    result = _deploy(
        _bundle(tmp_path), no_hub, passing_gate,
        changes="docs/deploy.md|tests/test_deploy.py",
    )

    assert "changes no commit holds" not in result.stderr
    assert "No Space at someone/some-space" in result.stderr


def test_the_space_names_the_commit_its_code_came_from(
    tmp_path, recording_hub, passing_gate
):
    # The upload's message is the only record on the Space of which code it runs,
    # so it names the commit rather than describing the deploy (issue #299).
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate)

    assert result.returncode == 0, result.stderr
    assert f"UPLOADED someone/some-space Deploy {COMMIT}" in result.stdout


def _runtime_packages() -> dict[str, str]:
    """Every package the project needs at runtime, at its locked version: its own
    dependencies and theirs, followed through uv.lock with the extras each one is
    asked for. The dev group the suite runs on is not reached, and neither is the
    project itself."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    locked = {package["name"]: package for package in lock["package"]}
    wanted = list(locked["graph7ph"]["dependencies"])
    reached = {}
    followed = set()
    while wanted:
        dependency = wanted.pop()
        package = locked[dependency["name"]]
        reached[package["name"]] = package["version"]
        # The package's own dependencies, then those of each extra asked for here,
        # each followed once.
        for extra in [None, *dependency.get("extra", [])]:
            if (package["name"], extra) not in followed:
                followed.add((package["name"], extra))
                if extra is None:
                    wanted += package.get("dependencies", [])
                else:
                    wanted += package["optional-dependencies"][extra]
    return reached


def test_the_space_installs_every_runtime_package_at_its_locked_version(
    tmp_path, recording_hub, passing_gate
):
    # The Space resolves its requirements fresh from PyPI on every build, so a
    # package left unpinned there is whatever was newest that day rather than what
    # the suite ran on: 37 of 73 differed on 2026-11-15, while the file pinned five
    # by hand (issue #298). Read off what the Hub was handed, because the
    # requirements are written at deploy time rather than kept in the tree.
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate)
    assert result.returncode == 0, result.stderr

    requirements = (_recorded(recording_hub) / "uploaded" / "requirements.txt").read_text()
    lines = [
        line.split(" ;")[0]
        for line in requirements.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    # Pins only. A line naming the project itself fails the Space's build: it
    # installs this file before the repo exists, so `.` is an empty directory there.
    assert all("==" in line for line in lines)
    assert dict(line.split("==") for line in lines) == _runtime_packages()


# The resolver's words for a set the Space cannot install, as arena-insights' Space
# build refused one on 2026-11-12 and mtgo-insights' suite records it.
UNINSTALLABLE = (
    "Because gradio[mcp]==6.22.0 depends on pydantic>=2.11.10,<=2.12.5 and you require"
    " pydantic==2.13.4, we can conclude that your requirements and gradio[mcp]==6.22.0 are"
    " incompatible."
)


def test_packages_the_space_could_not_install_are_refused_before_anything_is_uploaded(
    tmp_path, recording_hub, passing_gate
):
    # The Space installs the requirements beside a line of its own, and its build
    # refuses the lot when the two disagree. That refusal comes after the upload, so
    # it leaves the site down until a build succeeds, which is how arena-insights'
    # went down on 2026-11-12. Resolved here first, the same disagreement stops the
    # deploy with the Space as it was.
    result = _deploy(
        _bundle(tmp_path), recording_hub, passing_gate, uninstallable=UNINSTALLABLE
    )

    assert result.returncode != 0
    assert UNINSTALLABLE in result.stderr
    assert "UPLOADED" not in result.stdout


def test_the_install_is_resolved_as_the_space_runs_it(tmp_path, recording_hub, passing_gate):
    # The requirements the deploy uploads, beside gradio with the Space's extras at
    # the card's version, for the card's Python on the Space's Linux.
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate)
    assert result.returncode == 0, result.stderr

    asked = (_recorded(recording_hub) / "resolved.txt").read_text().splitlines()
    locked = tomllib.loads((ROOT / "uv.lock").read_text())
    version = {package["name"]: package["version"] for package in locked["package"]}
    uploaded = (
        (_recorded(recording_hub) / "uploaded" / "requirements.txt").read_text().splitlines()
    )

    gradio = [line for line in asked if line.startswith("gradio[")]
    assert gradio and gradio[0].endswith(f"]=={version['gradio']}")
    assert platform.python_version() in asked
    assert "x86_64-unknown-linux-gnu" in asked
    assert set(uploaded) <= set(asked)


def test_the_lock_resolves_the_gradio_extras_the_space_installs_beside_it(
    tmp_path, recording_hub, passing_gate
):
    # The Space installs gradio with extras at the card's version on top of the
    # requirements written from the lock, so the lock has to have resolved those
    # extras too, or what they pull in is whatever was newest on the day of the
    # build. The extras are read off the line the deploy resolves, which is its
    # copy of the Space's, the one kept by hand.
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate)
    assert result.returncode == 0, result.stderr

    asked = (_recorded(recording_hub) / "resolved.txt").read_text().splitlines()
    (space_line,) = [line for line in asked if line.startswith("gradio[")]
    space_extras = space_line[len("gradio["):space_line.index("]")].split(",")
    locked = tomllib.loads((ROOT / "uv.lock").read_text())
    project = next(p for p in locked["package"] if p["name"] == "graph7ph")
    gradio = next(d for d in project["dependencies"] if d["name"] == "gradio")

    assert set(space_extras) <= set(gradio.get("extra", []))


def test_a_deploy_ends_by_loading_the_published_address_in_a_browser(
    tmp_path, recording_hub, passing_gate
):
    # The Space answers at two addresses behind different proxies, and on
    # 2026-11-15 the one visitors are given was down while the other worked (#307).
    # So the custom domain is the one loaded, read off the Hub's own record of the
    # Space rather than written into the script.
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate)

    assert result.returncode == 0, result.stderr
    checked = (_recorded(recording_hub) / "checked.txt").read_text().splitlines()
    assert checked == [f"https://{PUBLISHED}/"]


def test_a_deploy_ends_by_naming_the_commit_the_space_now_runs(
    tmp_path, recording_hub, passing_gate
):
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == (
        f"Deployed {COMMIT} to https://huggingface.co/spaces/someone/some-space")


def test_an_upload_the_hub_skips_is_not_called_a_deploy(
    tmp_path, recording_hub, passing_gate
):
    # On 2026-12-29 a commit that changed only a test was deployed: every file
    # that ships was the one the Space held, the Hub made no commit, and the script
    # still ended "Deployed <commit>" over a Space named for the commit before. It
    # says what happened, names both commits, and still checks the page.
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate, unchanged=True)

    assert result.returncode == 0, result.stderr
    assert "Deployed" not in result.stdout and "Uploaded." not in result.stderr
    last = result.stdout.splitlines()[-1]
    assert last.startswith("Nothing to upload")
    assert f"named for {PREVIOUS}" in last and f"this tree is {COMMIT}" in last
    checked = (_recorded(recording_hub) / "checked.txt").read_text().splitlines()
    assert checked == [f"https://{PUBLISHED}/"]


def test_a_space_with_no_domain_of_its_own_is_loaded_at_its_hub_address(
    tmp_path, recording_hub, passing_gate
):
    result = _deploy(
        _bundle(tmp_path), recording_hub, passing_gate, domains=(HUB_ADDRESS,)
    )

    assert result.returncode == 0, result.stderr
    checked = (_recorded(recording_hub) / "checked.txt").read_text().splitlines()
    assert checked == [f"https://{HUB_ADDRESS}/"]


def test_a_space_that_does_not_come_up_fails_the_deploy_and_says_how_to_go_back(
    tmp_path, recording_hub, passing_gate
):
    result = _deploy(
        _bundle(tmp_path), recording_hub, passing_gate, stage="BUILD_ERROR"
    )

    assert result.returncode != 0
    assert "UPLOADED" in result.stdout  # it is the upload that cannot be undone
    assert "BUILD_ERROR" in result.stderr
    # The way back: the commit the Space ran before, and this script again.
    assert PREVIOUS in result.stderr
    assert "scripts/deploy_space.sh someone/some-space" in result.stderr
    # Nothing was loaded: there is no page to look at until the Space runs.
    assert not (_recorded(recording_hub) / "checked.txt").exists()


def test_an_address_that_does_not_draw_fails_the_deploy_and_says_how_to_go_back(
    tmp_path, recording_hub, passing_gate
):
    seen = f"BROKEN: https://{PUBLISHED}/\n  no tabs were drawn. The page shows: Login"
    result = _deploy(_bundle(tmp_path), recording_hub, passing_gate, broken=seen)

    assert result.returncode != 0
    assert seen in result.stderr
    assert PREVIOUS in result.stderr
    assert "scripts/deploy_space.sh someone/some-space" in result.stderr
    assert "Deployed" not in result.stdout


def test_the_space_card_declares_the_gradio_this_tree_was_tested_against():
    # The deploy writes the Space's requirements from the lock, but the Space card
    # pins gradio a second time, as its SDK, and that copy is typed by hand. A card
    # left behind a lock upgrade runs a gradio the tests never saw, so the agreement
    # is held here rather than in a comment asking the next person to remember.
    locked = tomllib.loads((ROOT / "uv.lock").read_text())
    version = {package["name"]: package["version"] for package in locked["package"]}

    assert f"sdk_version: {version['gradio']}" in (ROOT / "deploy" / "README.md").read_text()


def test_the_suite_runs_on_the_interpreter_the_space_runs():
    # The Space card pins its Python exactly, and `.python-version` names the same
    # one for uv, which is what picks the interpreter for CI and for a local run.
    # Before that file the version was written a second time in the workflow, and a
    # local run took whatever the venv had been built on, so nothing held the three
    # together: a card bumped alone would leave a green run saying nothing about
    # the Space.
    card = (ROOT / "deploy" / "README.md").read_text()

    assert f'python_version: "{platform.python_version()}"' in card
