"""Transient System76 rehearsal. Uses only synthetic state and a dummy credential."""

from pathlib import Path
import os
import pwd
import socket
import stat
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.prospective.clock import host_clock
from scripts.prospective.contracts import Rejected
from scripts.prospective.isolation import authenticate_peer, seal_role
from scripts.prospective.transport import credential

DUMMY = "synthetic-workstation-rehearsal-only"


def unused_uid(start):
    for uid in range(start, start + 25):
        try:
            pwd.getpwuid(uid)
        except KeyError:
            return uid
    raise RuntimeError("No unused disposable identities in the rehearsal range.")


def run_as(uid, action):
    pid = os.fork()
    if pid:
        return pid
    try:
        os.setgroups([])
        os.setgid(uid)
        os.setuid(uid)
        action()
    except BaseException:
        os._exit(1)
    os._exit(0)


def test_denials(root, own, peer):
    assert (own / "sentinel").read_text() == "synthetic"
    for path in (root / "protected", peer / "sentinel", own / "alias"):
        try:
            path.open("rb").close()
        except PermissionError:
            pass
        else:
            raise AssertionError("Cross-role path was readable.")
    try:
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    except PermissionError:
        pass
    else:
        raise AssertionError("Network-enabled socket was created.")


def run_probe():
    if os.geteuid() != 0 or not os.environ.get("INVOCATION_ID"):
        raise RuntimeError("Run only in the owner-authorized transient systemd service.")
    if credential(os.environ["CREDENTIALS_DIRECTORY"]) != DUMMY:
        raise RuntimeError("The transient service requires the explicit dummy credential.")
    planner_uid = unused_uid(61100)
    broker_uid = unused_uid(61130)
    with tempfile.TemporaryDirectory(prefix="bb-prospective-rehearsal-") as temporary:
        root = Path(temporary)
        root.chmod(0o711)
        broker_root, planner_root, exchange = (root / name for name in ("broker", "planner", "exchange"))
        for directory, uid in ((broker_root, broker_uid), (planner_root, planner_uid), (exchange, broker_uid)):
            directory.mkdir(mode=0o700)
            if directory != exchange:
                (directory / "sentinel").write_text("synthetic")
                os.chown(directory / "sentinel", uid, uid)
                (directory / "alias").symlink_to(root / "protected")
            else:
                directory.chmod(0o755)
            os.chown(directory, uid, uid)
        protected = root / "protected"
        protected.write_text("synthetic protected sentinel")
        protected.chmod(stat.S_IRUSR | stat.S_IWUSR)
        address = str(exchange / "socket")
        ready_in, ready_out = os.pipe()

        def server():
            os.close(ready_in)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                listener.settimeout(10)
                listener.bind(address)
                os.chmod(address, 0o666)
                listener.listen(1)
                os.write(ready_out, b"1")
                os.close(ready_out)
                stream, _ = listener.accept()
                listener.close()
                with stream:
                    stream.settimeout(5)
                    try:
                        authenticate_peer(stream, broker_uid)
                    except Rejected:
                        pass
                    else:
                        raise AssertionError("Peer was accepted as the wrong identity.")
                    authenticate_peer(stream, planner_uid)
                    seal_role(writable=(broker_root,), stream=stream)
                    test_denials(root, broker_root, planner_root)
                    assert stream.recv(1) == b"T"
                    stream.sendall(b"K")

        def planner():
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
                stream.settimeout(5)
                stream.connect(address)
                authenticate_peer(stream, broker_uid)
                seal_role(writable=(planner_root,), stream=stream)
                test_denials(root, planner_root, broker_root)
                stream.sendall(b"T")
                assert stream.recv(1) == b"K"

        server_pid = run_as(broker_uid, server)
        os.close(ready_out)
        try:
            if os.read(ready_in, 1) != b"1":
                os.waitpid(server_pid, 0)
                raise RuntimeError("The disposable broker failed before listening.")
        finally:
            os.close(ready_in)
        planner_pid = run_as(planner_uid, planner)
        results = [os.waitpid(pid, 0)[1] for pid in (planner_pid, server_pid)]
        if any(results):
            raise RuntimeError("Cross-UID synthetic rehearsal failed.")
    print("Synthetic credential, cross-UID authentication and kernel denials passed.")
    reading = host_clock()
    if not reading.trusted:
        raise RuntimeError("Host clock did not establish the approved uncertainty bound.")
    print("Host clock reported synchronization within the approved uncertainty bound.")


if __name__ == "__main__":
    run_probe()
