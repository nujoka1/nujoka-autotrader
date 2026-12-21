"""Linux-only, bounded synthetic supervisor challenge channel.

The inherited socketpair proves a fresh reply from the launched child in the
cooperative process model. It is not a security boundary against the same UID,
does not authenticate worker timestamps and can never authorize a trade.
"""
import json
import os
import secrets
import socket
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .supervisor_health import Clock
from .supervisor_runtime import read_clock

NONCE_BYTES = 32
MAX_PACKET = 8192
PROTOCOL = "supervisor_challenge_v1"


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def receive_challenge(channel, interval_ms):
    """Wait at most one monitor interval; distinguish EOF from idle."""
    channel.settimeout(interval_ms / 1000)
    try:
        nonce = channel.recv(NONCE_BYTES + 1)
    except socket.timeout:
        return None
    if not nonce:
        raise EOFError("probe client disconnected")
    if len(nonce) != NONCE_BYTES:
        raise ValueError("invalid challenge size")
    return nonce


def send_publication(channel, nonce, publication):
    packet = _encode({"protocol": PROTOCOL, "nonce": nonce.hex(),
                      "publication": publication})
    if len(packet) > MAX_PACKET or channel.send(packet) != len(packet):
        raise ValueError("invalid supervisor response size")


@dataclass(frozen=True)
class ProbeResult:
    reachable: bool
    healthy: bool
    reason: str

    @property
    def allowed(self):
        return False

    @property
    def trading_authorized(self):
        return False


def _decode_reply(packet, nonce, before, after):
    # Import lazily: the monitor also imports our socket helpers.
    from .supervisor_process import publication_valid
    if not 0 < len(packet) <= MAX_PACKET:
        raise ValueError("invalid reply size")
    reply = json.loads(packet)
    if (_encode(reply) != packet or type(reply) is not dict
            or set(reply) != {"protocol", "nonce", "publication"}
            or reply["protocol"] != PROTOCOL or reply["nonce"] != nonce.hex()):
        raise ValueError("noncanonical or mismatched challenge reply")
    publication = reply["publication"]
    if (type(publication) is not dict
            or set(publication) != {"protocol", "clock", "health", "halted", "trading_authorized"}
            or not publication_valid(publication, after)):
        raise ValueError("invalid supervisor publication")
    stamp = Clock(**publication["clock"])
    if (before.boot != stamp.boot or before.boot != after.boot
            or not before.monotonic_ms <= stamp.monotonic_ms <= after.monotonic_ms
            or not before.utc_ms <= stamp.utc_ms <= after.utc_ms
            or abs((after.utc_ms - before.utc_ms)
                   - (after.monotonic_ms - before.monotonic_ms)) > 1000):
        raise ValueError("reply not sampled in challenge interval")
    health = publication["health"]
    if (type(health) is not dict or set(health) != {"healthy", "reasons", "reconciliation_required"}
            or type(health["healthy"]) is not bool
            or type(health["reconciliation_required"]) is not bool
            or type(health["reasons"]) is not list or len(health["reasons"]) > 16
            or any(type(reason) is not str or not 1 <= len(reason) <= 128
                   for reason in health["reasons"])):
        raise ValueError("invalid supervisor health")
    if health["healthy"] is True and (health["reasons"] or health["reconciliation_required"]):
        raise ValueError("contradictory supervisor health")
    if health["healthy"] is False and not health["reasons"]:
        raise ValueError("unexplained unhealthy state")
    return ProbeResult(True, health["healthy"],
                       "persistent_halt" if health["healthy"] else "supervisor_unhealthy")


class SupervisorChannel:
    """Own one explicitly spawned, finite-lifetime offline monitor process.

    No cached publication is consulted for the challenge. Timeout, malformed
    reply or an exited child retires the channel; no reconnect or rearm occurs.
    Use as a context manager to reap the owned child. No broker hooks exist.
    """
    def __init__(self, process, channel):
        self._process = process
        self._channel = channel
        self._retired = False
        self._guard = threading.Lock()

    @classmethod
    def launch(cls, directory, *, cycles=10000, interval_ms=100):
        # Explicit private fixture directory; never silently create/redirect it.
        directory = Path(directory).absolute()
        if ".." in directory.parts:
            raise ValueError("ambiguous fixture directory")
        for path in (*reversed(directory.parents), directory):
            if not stat.S_ISDIR(path.lstat().st_mode):
                raise ValueError("fixture directory must not be linked")
        info = directory.lstat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("private owned fixture directory required")
        if (type(cycles) is not int or not 1 <= cycles <= 10000
                or type(interval_ms) is not int or not 100 <= interval_ms <= 1000):
            raise ValueError("invalid monitor bounds")
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        try:
            process = subprocess.Popen(
                [sys.executable, "-B", "-m", "autotrader.supervisor_process",
                 str(directory), "--cycles", str(cycles),
                 "--interval-ms", str(interval_ms), "--probe-fd", str(child.fileno())],
                pass_fds=(child.fileno(),), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()
        return cls(process, parent)

    def _retire(self):
        self._retired = True
        self._channel.close()

    def check(self, *, timeout_ms=1000):
        """Request fresh deny-only diagnostics with a bounded round trip."""
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 2000:
            return ProbeResult(False, False, "invalid_probe_timeout")
        if not self._guard.acquire(blocking=False):
            return ProbeResult(False, False, "probe_busy")
        try:
            if self._retired or self._process.poll() is not None:
                self._retire()
                return ProbeResult(False, False, "supervisor_unavailable")
            deadline = time.monotonic_ns() + timeout_ms * 1_000_000

            def remaining():
                delay = (deadline - time.monotonic_ns()) / 1_000_000_000
                if delay <= 0:
                    raise TimeoutError("challenge deadline exceeded")
                return delay

            before = read_clock()
            nonce = secrets.token_bytes(NONCE_BYTES)
            self._channel.settimeout(remaining())
            if self._channel.send(nonce) != len(nonce):
                raise ValueError("partial challenge")
            self._channel.settimeout(remaining())
            packet = self._channel.recv(MAX_PACKET + 1)
            after = read_clock()
            remaining()
            result = _decode_reply(packet, nonce, before, after)
            remaining()
            if self._process.poll() is not None:
                raise EOFError("supervisor exited")
            return result
        except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError, RecursionError):
            self._retire()
            return ProbeResult(False, False, "supervisor_probe_failed")
        finally:
            self._guard.release()

    def close(self):
        # Socket closure wakes a healthy monitor. Escalate only for our child,
        # including a test-injected SIGSTOP, and always reap it.
        with self._guard:
            self._retire()
            try:
                self._process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=5)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
