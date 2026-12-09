"""Run the repository's source checks and offline synthetic regression suite."""

from pathlib import Path
import subprocess
import sys
import tabnanny
import tokenize

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("scripts", "tests", "tools")
OFFLINE_PROBE = """
import sys

for event in ("socket.connect", "socket.getaddrinfo"):
    try:
        sys.audit(event)
    except RuntimeError as error:
        if "Network access is disabled during verification" not in str(error):
            raise
    else:
        raise SystemExit(f"Offline verification guard did not reject {event}")
"""


def check_source():
    """Compile source in memory and check indentation and whitespace."""

    for directory in SOURCE_DIRS:
        for path in sorted((ROOT / directory).rglob("*.py")):
            with tokenize.open(path) as stream:
                source = stream.read()
            compile(source, str(path), "exec", dont_inherit=True)
            with tokenize.open(path) as stream:
                tabnanny.process_tokens(tokenize.generate_tokens(stream.readline))
            if not source.endswith("\n") or any(line.rstrip() != line for line in source.splitlines()):
                raise ValueError(f"Invalid whitespace in {path.relative_to(ROOT)}")


def run_offline(*args):
    # Construct the environment instead of forwarding credentials, proxy settings, or user imports.
    environment = {
        "PYTHONPATH": str(ROOT / "tools" / "offline"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
    }
    subprocess.run([sys.executable, *args], cwd=ROOT, env=environment, check=True)


def main():
    check_source()
    print("Python syntax, indentation, and whitespace checks passed.", flush=True)
    run_offline("-c", OFFLINE_PROBE)
    print("Offline guard verified. Running synthetic tests.", flush=True)
    run_offline("-m", "unittest", "discover", "-s", "tests", "-v")


if __name__ == "__main__":
    main()
