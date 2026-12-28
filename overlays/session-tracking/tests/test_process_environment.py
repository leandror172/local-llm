"""Every process the engine starts runs with ``gitenv.git_environment()`` (T-177; the guard of T-200).

Structural one-offs, imperative on purpose, as the two source scans of ``tests/test_fileio.py`` are: they read the
package's own source and start no process. What they protect is a rule nothing else shows — a call without the clean
environment works in every ordinary shell, and its command prints the same answer when it does not.

The rule, read off the source: a process is started by ``subprocess.run`` (or another of ``TAKE_AN_ENVIRONMENT``) with
``env=git_environment()`` spelled as that CALL. Anything else that starts one is an offence: ``env=`` left out or given
something else, a starter that takes no environment, or a starter imported by its bare name or under an alias, which this
scan could not follow. It does NOT say what ``git_environment`` removes, nor that a command then answers for the right
repository: those tests are still owed (T-200).
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "sessiontracking"

#: What starts a process and takes ``env=``, as ``subprocess.<name>``.
TAKE_AN_ENVIRONMENT = {"run", "Popen", "call", "check_call", "check_output"}
#: What starts a process and has no ``env=`` to give, or is not how this package starts one.
NEVER = {"getoutput", "getstatusoutput", "system", "popen", "posix_spawn", "posix_spawnp", "startfile",
         "create_subprocess_exec", "create_subprocess_shell"}
#: ``os.execv``, ``os.spawnlp``, …: every one of both families.
NEVER_PREFIXES = ("exec", "spawn")
MODULES = {"subprocess", "os", "asyncio"}


def _starts_a_process(name: str) -> bool:
    return name in TAKE_AN_ENVIRONMENT | NEVER or name.startswith(NEVER_PREFIXES)


def _passes_the_clean_environment(call: ast.Call) -> bool:
    """Whether ``call`` has ``env=git_environment()`` — the call itself, with no argument."""
    env = next((keyword.value for keyword in call.keywords if keyword.arg == "env"), None)
    return (isinstance(env, ast.Call) and isinstance(env.func, ast.Name) and env.func.id == "git_environment"
            and not env.args and not env.keywords)


def _hides_a_starter(node: ast.AST) -> bool:
    """``from subprocess import run``, ``import subprocess as sp``: a starter under a name the scan does not follow."""
    if isinstance(node, ast.ImportFrom):
        return node.module in MODULES and any(_starts_a_process(alias.name) for alias in node.names)
    return isinstance(node, ast.Import) and any(alias.name in MODULES and alias.asname for alias in node.names)


def process_starts(source: str) -> list:
    """The line of every ``<module>.<starter>(…)`` call in ``source``, good or bad, each with the call."""
    return [(node.lineno, node) for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id in MODULES
            and _starts_a_process(node.func.attr)]


def offending_lines(source: str) -> list:
    """The lines of ``source`` that start a process without the clean environment, or hide a starter."""
    calls = [line for line, call in process_starts(source)
             if call.func.attr not in TAKE_AN_ENVIRONMENT or not _passes_the_clean_environment(call)]
    hidden = [node.lineno for node in ast.walk(ast.parse(source)) if _hides_a_starter(node)]
    return sorted(calls + hidden)


def _sources() -> dict:
    return {path.relative_to(SRC).as_posix(): path.read_text(encoding="utf-8") for path in sorted(SRC.rglob("*.py"))}


def test_every_process_the_engine_starts_gets_the_clean_environment():
    offenders = {name: lines for name, source in _sources().items() if (lines := offending_lines(source))}
    assert offenders == {}, ("pass env=git_environment() (sessiontracking.gitenv): without it, git follows variables "
                             f"that name ANOTHER repository, and the command still reports success — {offenders}")


def test_the_scan_sees_the_processes_the_engine_starts():
    """The premise of the test above: a scan that found no start at all would pass it too. These files are the
    project's adapter, ``st-arc``'s steps, the root resolver and the one shell step."""
    starting = {name for name, source in _sources().items() if process_starts(source)}
    assert {"handoff/gitio.py", "arcs/gitops.py", "roots.py", "resume/steps.py"} <= starting


@pytest.mark.parametrize("source", [
    "subprocess.run(['git'])",
    "subprocess.run(['git'], env=os.environ)",
    "subprocess.run(['git'], env=git_environment)",
    "subprocess.run(['git'], env=git_environment(os.environ))",
    "subprocess.run(['git'], env={**git_environment(), 'X': '1'})",
    "subprocess.run(['git'], **options)",
    "subprocess.Popen(['git'])",
    "subprocess.check_output(['git'])",
    "subprocess.getoutput('git status')",
    "os.system('git status')",
    "os.popen('git status')",
    "os.execvp('git', ['git'])",
    "os.spawnlp(os.P_WAIT, 'git', 'git')",
    "asyncio.create_subprocess_exec('git')",
    "from subprocess import run",
    "from os import system as shell",
    "import subprocess as sp",
])
def test_the_scan_fires_on(source):
    assert offending_lines(source) == [1]


@pytest.mark.parametrize("source", [
    "subprocess.run(['git'], cwd=root, env=git_environment())",
    "subprocess.Popen(['git'], env=git_environment())",
    "import subprocess",
    "from subprocess import CompletedProcess",
    "os.environ.get('HOME')",
    "context.run_shell('git status')",
])
def test_the_scan_leaves_alone(source):
    assert offending_lines(source) == []
