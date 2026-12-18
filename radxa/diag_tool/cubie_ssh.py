"""SSH helpers — start thunder_server on Cubie when HTTP is down."""
from __future__ import annotations

import concurrent.futures
import ipaddress
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import paramiko

from camera_config import (
    CAMERA_CSI,
    CAMERA_USB,
    CUBIE_HOST_CANDIDATES,
    DEFAULT_CUBIE_HOST,
    build_thunder_args,
    default_device,
)

RADXA_DIR = Path(__file__).resolve().parents[1]

DEFAULT_USER = "radxa"
DEFAULT_PASSWORD = "radxa"
DEFAULT_PORT = 22
HTTP_PORT = 8080
USB_ETHERNET_IP = "192.168.137.64"
CONNECT_LOG = Path.home() / ".axonyx_thunder_diag_connect.log"

STOP_CMD = "pkill -f thunder_server.py || true"

# Inline fallback if fix_usb_ethernet_ip.sh is missing on the board.
# Prefer eth0/end0/end1/usb0 — never assign the bench IP to Quectel ECM enx*.
FIX_USB_IP_CMD = (
    "bash ~/radxa/scripts/fix_usb_ethernet_ip.sh 2>/dev/null || "
    "bash -c '"
    "for i in eth0 end0 end1 usb0; do "
    "[ -d /sys/class/net/$i ] && [ \"$(cat /sys/class/net/$i/operstate 2>/dev/null)\" = up ] "
    "&& IF=$i && break; done; "
    "[ -n \"$IF\" ] || exit 1; "
    f"echo {DEFAULT_PASSWORD} | sudo -S ip addr add {USB_ETHERNET_IP}/24 dev $IF 2>/dev/null || true; "
    f"echo {DEFAULT_PASSWORD} | sudo -S ip link set $IF up; "
    "ip -4 addr show dev $IF'"
)

# Paths Field Bench / sync commonly overwrite; root-owned leftovers cause Errno 13.
UPLOAD_CHOWN_PATHS = (
    "~/radxa",
    "~/vision",
    "~/lora_protocol.py",
    "~/models",
)


def log_connect(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n"
    try:
        with CONNECT_LOG.open("a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def build_start_cmd(
    source: str,
    device: str,
    vision: dict[str, int | float] | None = None,
    backend: str = "npu",
) -> str:
    args = build_thunder_args(source, device, vision, backend=backend)
    env = f"PYTHONPATH=$HOME/radxa AXONYX_SUDO_PW={DEFAULT_PASSWORD}"
    if backend.strip().lower() == "npu":
        env = f"LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH {env}"
    return (
        "cd ~/radxa && "
        f"(nohup env {env} python3 thunder_server.py {args} "
        ">>/tmp/thunder_server.log 2>&1 </dev/null &) && "
        "sleep 2 && echo started"
    )


def _safe_api_host(host: str) -> str:
    """Never pass IPv6 link-local literals to HTTP/urllib (breaks on Windows)."""
    h = host.strip()
    if not h or h.startswith("fe80:"):
        return DEFAULT_CUBIE_HOST
    if any(ord(c) < 32 for c in h):
        return DEFAULT_CUBIE_HOST
    return h


def _is_ipv4(host: str) -> bool:
    try:
        ipaddress.IPv4Address(host.strip())
        return True
    except ValueError:
        return False


def _is_mdns(host: str) -> bool:
    return host.strip().lower().endswith(".local")


def _http_url(host: str, port: int, path: str) -> str:
    host = _safe_api_host(host)
    if ":" in host and not host.startswith("["):
        return f"http://[{host}]:{port}{path}"
    return f"http://{host}:{port}{path}"


def _addrinfos(host: str, port: int) -> list[tuple]:
    try:
        return socket.getaddrinfo(host.strip(), port, type=socket.SOCK_STREAM)
    except OSError:
        return []


def probe_tcp(host: str, port: int, timeout: float = 3.0) -> bool:
    for info in _addrinfos(host, port):
        sockaddr = info[4]
        family = info[0]
        try:
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect(sockaddr)
            sock.close()
            return True
        except OSError:
            continue
    return False


def probe_openssh(host: str, port: int = DEFAULT_PORT, timeout: float = 2.0) -> bool:
    """True only for OpenSSH — skips home-router Dropbear on :22."""
    for info in _addrinfos(host, port):
        sockaddr = info[4]
        family = info[0]
        try:
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect(sockaddr)
            banner = sock.recv(256)
            sock.close()
            if b"OpenSSH" in banner:
                return True
        except OSError:
            continue
    return False


def probe_http(host: str, port: int = HTTP_PORT, timeout: float = 3.0) -> bool:
    """True when thunder_server answers GET /api/device."""
    path = "/api/device"
    for info in _addrinfos(host, port):
        sockaddr = info[4]
        family = info[0]
        if family == socket.AF_INET6:
            ip = sockaddr[0]
            url = _http_url(ip, port, path)
        else:
            url = _http_url(sockaddr[0], port, path)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                return resp.status == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            continue
    url = _http_url(host.strip(), port, path)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def probe_ssh(host: str, port: int = DEFAULT_PORT, timeout: float = 3.0) -> bool:
    # Prefer OpenSSH banner so Find/Connect do not latch onto a router.
    if probe_openssh(host, port, timeout=timeout):
        return True
    return probe_tcp(host, port, timeout=timeout)


def discover_link_local_host(hostname: str = "radxa-cubie-a7s.local") -> bool:
    """True when Windows ping sees Cubie on IPv6 link-local (do not use fe80 in URLs)."""
    if sys.platform != "win32":
        return False
    try:
        result = subprocess.run(
            ["ping", "-n", "1", "-w", "1500", hostname],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return bool(re.search(r"\[fe80:[^\]]+\]", result.stdout))
    except (OSError, subprocess.TimeoutExpired):
        return False


def scan_lan_cubie(*, per_host_timeout: float = 0.25, max_workers: int = 64) -> str | None:
    """Probe USB Ethernet /24 (and a few farm-LAN hints) for OpenSSH.

    Full arbitrary /24 sweeps are avoided — they can latch onto unrelated Linux
    boxes. USB ICS subnet is the reliable Field Bench path on Windows.
    """
    candidates: list[str] = []
    seen: set[str] = set()

    def add(ip: str) -> None:
        if ip not in seen and not ip.endswith(".0") and not ip.endswith(".255"):
            seen.add(ip)
            candidates.append(ip)

    add(USB_ETHERNET_IP)
    ics = ipaddress.ip_network("192.168.137.0/24")
    for host in ics.hosts():
        add(str(host))

    # Common farm / bench addresses from STATUS (not a full /24).
    for tip in (
        "192.168.1.43",
        "192.168.1.105",
        "192.168.4.1",
        "10.55.227.5",
    ):
        add(tip)

    log_connect(f"lan scan candidates={len(candidates)}")

    def check(ip: str) -> str | None:
        if probe_openssh(ip, timeout=per_host_timeout):
            return ip
        return None

    found: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        for result in pool.map(check, candidates):
            if result:
                found.append(result)

    if USB_ETHERNET_IP in found:
        return USB_ETHERNET_IP
    return found[0] if found else None


def resolve_cubie_host(host: str = "", *, timeout: float = 3.0) -> str:
    """Return a hostname/IP safe for SSH + HTTP.

    Windows mDNS (.local) is unreliable — prefer USB Ethernet IPv4.
    A typed IPv4 is tried first (as-is) so a LAN scan cannot steal the target.
    """
    user = host.strip()
    candidates: list[str] = []

    def push(c: str) -> None:
        c = c.strip()
        if c and c not in candidates and not c.startswith("fe80:"):
            candidates.append(c)

    # Typed IPv4 wins first (field boards on farm LAN).
    if user and _is_ipv4(user):
        push(user)

    # Always prefer the USB Ethernet bench IP before mDNS.
    push(USB_ETHERNET_IP)
    push(DEFAULT_CUBIE_HOST)

    for c in CUBIE_HOST_CANDIDATES:
        if not _is_mdns(c):
            push(c)

    # Typed non-IP (hostname) after IPs, but before generic .local fallback.
    if user and not _is_ipv4(user) and not _is_mdns(user):
        push(user)

    # mDNS last — short probe budget on Windows.
    if user and _is_mdns(user):
        push(user)
    for c in CUBIE_HOST_CANDIDATES:
        if _is_mdns(c):
            push(c)
    push("radxa-cubie-a7s.local")

    if discover_link_local_host():
        push(USB_ETHERNET_IP)

    log_connect(f"resolve candidates={candidates}")
    for c in candidates:
        wait = timeout
        if _is_mdns(c):
            wait = min(timeout, 1.0)
        elif c == USB_ETHERNET_IP:
            wait = min(timeout, 1.5)
        ssh_ok = probe_openssh(c, timeout=wait) or probe_ssh(c, timeout=wait)
        http_ok = probe_http(c, timeout=wait) if not ssh_ok else False
        log_connect(f"probe {c}: ssh={ssh_ok} http={http_ok}")
        if ssh_ok or http_ok:
            resolved = _safe_api_host(c)
            # If we only reached the board via .local, prefer IP when USB answers.
            if _is_mdns(resolved) and probe_ssh(USB_ETHERNET_IP, timeout=1.0):
                resolved = USB_ETHERNET_IP
            log_connect(f"resolved -> {resolved}")
            return resolved

    scanned = scan_lan_cubie()
    if scanned:
        log_connect(f"lan scan resolved -> {scanned}")
        return scanned

    tried = ", ".join(candidates)
    raise RuntimeError(
        f"No Cubie found on the network (tried: {tried}).\n\n"
        f"Windows mDNS is unreliable — set Host to {USB_ETHERNET_IP} "
        "(USB Ethernet / ICS), or your farm Wi-Fi IPv4.\n"
        "On Cubie: bash ~/radxa/scripts/fix_usb_ethernet_ip.sh\n"
        f"Connect log: {CONNECT_LOG}"
    )


def format_connect_error(exc: BaseException, host: str) -> str:
    msg = str(exc).strip() or exc.__class__.__name__
    low = msg.lower()
    if "no cubie found" in low:
        return msg
    if "timed out" in low or isinstance(exc, TimeoutError):
        return (
            f"Timed out reaching {host}.\n\n"
            "Cubie may have no IPv4 on USB Ethernet, or Windows mDNS failed.\n"
            "Try:\n"
            f"  • Host: {USB_ETHERNET_IP} (prefer IP — not .local)\n"
            "  • On Cubie: bash ~/radxa/scripts/fix_usb_ethernet_ip.sh\n"
            "  • Farm Wi-Fi: type the Cubie IPv4 from nmcli, not the hostname\n"
            "  • Wait ~2 min if NPU warmup is running\n"
            f"  • See {CONNECT_LOG}"
        )
    if "authentication" in low or "auth" in low:
        return f"SSH login failed for {host} — check user/password."
    if "permission denied" in low or "errno 13" in low:
        return (
            f"Upload permission denied on {host}.\n\n"
            "Some files under ~/radxa are likely root-owned from an earlier sudo.\n"
            "Field Bench now chowns the tree before SCP/SFTP; retry Connect / Update.\n"
            "Manual fix: ssh and run\n"
            "  echo radxa | sudo -S chown -R radxa:radxa /home/radxa/radxa /home/radxa/vision"
        )
    if "connection refused" in low or "10061" in low:
        return (
            f"SSH OK but thunder_server not ready on {host}:8080.\n\n"
            "NPU + CSI startup can take ~2 minutes.\n"
            "Wait and click Connect again, or check /tmp/thunder_server.log on Cubie."
        )
    return msg


class CubieSSH:
    def __init__(
        self,
        host: str,
        user: str = DEFAULT_USER,
        password: str = DEFAULT_PASSWORD,
    ) -> None:
        self.host = host.strip()
        self.user = user
        self.password = password
        self._ssh: paramiko.SSHClient | None = None

    def connect(self, timeout: int = 20) -> None:
        self.close()
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        # Prefer shorter timeout on mDNS; caller can pass host already resolved to IP.
        if _is_mdns(self.host):
            timeout = min(timeout, 12)
        try:
            ssh.connect(
                self.host,
                username=self.user,
                password=self.password,
                timeout=timeout,
                banner_timeout=timeout,
                auth_timeout=timeout,
                allow_agent=False,
                look_for_keys=False,
            )
        except Exception as exc:
            log_connect(f"SSH failed host={self.host} err={exc}")
            raise RuntimeError(format_connect_error(exc, self.host)) from exc
        self._ssh = ssh
        log_connect(f"SSH ok host={self.host}")

    def close(self) -> None:
        if self._ssh:
            try:
                self._ssh.close()
            except Exception:
                pass
            self._ssh = None

    def run(self, cmd: str, timeout: int = 45) -> tuple[int, str]:
        if self._ssh is None:
            raise RuntimeError("SSH not connected")
        _, stdout, stderr = self._ssh.exec_command(cmd, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace").strip()
        err = stderr.read().decode("utf-8", errors="replace").strip()
        code = stdout.channel.recv_exit_status()
        text = out or err
        return code, text

    def ensure_upload_writable(self, remote_paths: tuple[str, ...] | None = None) -> str:
        """chown Field Bench upload trees to the SSH user so SFTP/SCP is not Errno 13."""
        paths = remote_paths or UPLOAD_CHOWN_PATHS
        quoted = " ".join(paths)
        cmd = (
            f"echo {self.password} | sudo -S chown -R {self.user}:{self.user} {quoted} "
            f"2>/dev/null || true; "
            f"mkdir -p ~/radxa/scripts ~/radxa/inference ~/radxa/lora ~/vision; "
            f"echo radxa | sudo -S chown -R {self.user}:{self.user} "
            f"/home/{self.user}/radxa /home/{self.user}/vision 2>/dev/null || true; "
            f"echo ok"
        )
        code, text = self.run(cmd, timeout=60)
        log_connect(f"ensure_upload_writable code={code} out={text[:120]}")
        return text or "ownership refreshed"

    def ensure_usb_ipv4(self) -> str:
        """Restore 192.168.137.64 on PC USB Ethernet (never Quectel ECM)."""
        code, text = self.run(FIX_USB_IP_CMD, timeout=25)
        log_connect(f"fix_usb_ipv4 code={code} out={text[:200]}")
        if code != 0:
            return text or "USB IP fix skipped (no link?)"
        if probe_ssh(USB_ETHERNET_IP, timeout=2.0):
            self.host = USB_ETHERNET_IP
            return text or "USB IP restored"
        self.host = _safe_api_host(self.host)
        return text or "USB IP script ran"

    def _fetch_log_tail(self, lines: int = 20) -> str:
        try:
            _, tail = self.run(f"tail -{lines} /tmp/thunder_server.log 2>/dev/null || true", timeout=15)
            return tail
        except RuntimeError:
            return ""

    def stop_thunder_server(self) -> None:
        self.run(STOP_CMD, timeout=15)
        self.run("pkill -9 -f gst-launch || true", timeout=15)
        self.run("sudo -n pkill -9 -f gst-launch || true", timeout=15)
        self.run(f"echo {self.password} | sudo -S pkill -9 -f gst-launch || true", timeout=15)
        self.run("sudo -n pkill -9 -f 'device=/dev/video' || true", timeout=15)
        time.sleep(2.0)

    def ensure_thunder_server(
        self,
        *,
        source: str = CAMERA_USB,
        device: str | None = None,
        vision: dict[str, int | float] | None = None,
        backend: str = "npu",
        restart: bool = False,
        wait_sec: float = 90.0,
        poll_interval: float = 2.0,
    ) -> str:
        """Start thunder_server if needed; wait until HTTP responds."""
        device = device or default_device(source)
        backend = backend.strip().lower()
        if not restart and probe_http(self.host):
            return "thunder_server already responding"

        if restart or source == CAMERA_CSI:
            self.stop_thunder_server()

        if source == CAMERA_CSI:
            wait_sec = 180.0 if backend == "npu" else 120.0
        elif backend == "npu":
            wait_sec = max(wait_sec, 120.0)

        start_cmd = build_start_cmd(source, device, vision, backend=backend)
        code, text = self.run(start_cmd, timeout=45)
        if code != 0 or "started" not in text:
            log_tail = self._fetch_log_tail()
            detail = log_tail or text or "(no output)"
            log_connect(f"start failed: {detail[:300]}")
            raise RuntimeError(f"Failed to start thunder_server:\n{detail}")

        poll_host = self.host
        self.close()

        deadline = time.monotonic() + wait_sec
        while time.monotonic() < deadline:
            if probe_http(poll_host):
                label = "USB" if source == CAMERA_USB else "CSI"
                log_connect(f"thunder_server up on {poll_host}")
                return f"thunder_server started ({label} {device}, {backend})"
            time.sleep(poll_interval)

        log_tail = ""
        try:
            self.connect(timeout=15)
            log_tail = self._fetch_log_tail(30)
        except RuntimeError:
            pass
        finally:
            self.close()
        log_connect(f"thunder_server timeout log={log_tail[:300]}")
        raise RuntimeError(
            f"thunder_server did not respond on :8080 within {int(wait_sec)}s.\n\n"
            f"Last log lines:\n{log_tail or '(log empty)'}"
        )

    def restart_thunder_server(
        self,
        source: str,
        device: str,
        vision: dict[str, int | float] | None = None,
        backend: str = "npu",
    ) -> str:
        return self.ensure_thunder_server(
            source=source,
            device=device,
            vision=vision,
            backend=backend,
            restart=True,
        )

    def sftp_put(self, local: Path, remote: str, *, executable: bool = False) -> None:
        """Upload one file; on PermissionError refresh ownership and retry once."""
        if self._ssh is None:
            raise RuntimeError("SSH not connected")
        if not local.is_file():
            raise FileNotFoundError(str(local))
        remote_path = remote if remote.startswith("/") else f"/home/{self.user}/{remote}"
        sftp = self._ssh.open_sftp()
        try:
            try:
                sftp.put(str(local), remote_path)
            except OSError as exc:
                # Errno 13 mid-upload (e.g. inference/__init__.py root-owned).
                if getattr(exc, "errno", None) not in (13,) and "Permission denied" not in str(exc):
                    raise
                log_connect(f"sftp Permission denied on {remote_path}; chown + retry")
                sftp.close()
                self.ensure_upload_writable()
                sftp = self._ssh.open_sftp()
                sftp.put(str(local), remote_path)
        finally:
            try:
                sftp.close()
            except Exception:
                pass
        rel = remote_path
        if executable:
            self.run(f"chmod +x {remote_path}", timeout=10)
        self.run(f"sed -i 's/\\r$//' {remote_path}", timeout=10)
        log_connect(f"uploaded {rel}")

    def _deploy_flash_bundle(self) -> None:
        """Upload flash scripts from this PC — no manual sync_to_cubie required."""
        if self._ssh is None:
            raise RuntimeError("SSH not connected")
        self.ensure_upload_writable()
        bundle: list[tuple[Path, str, bool]] = [
            (RADXA_DIR / "field_config.py", "radxa/field_config.py", False),
            (RADXA_DIR / "thunder_server.py", "radxa/thunder_server.py", False),
            (RADXA_DIR / "scripts" / "install_thunder_from_config.py", "radxa/scripts/install_thunder_from_config.py", False),
            (RADXA_DIR / "scripts" / "flash_field_config.sh", "radxa/scripts/flash_field_config.sh", True),
            (RADXA_DIR / "scripts" / "fix_usb_ethernet_ip.sh", "radxa/scripts/fix_usb_ethernet_ip.sh", True),
            (RADXA_DIR / "scripts" / "setup_usb_ethernet_persistent.sh", "radxa/scripts/setup_usb_ethernet_persistent.sh", True),
            (RADXA_DIR / "scripts" / "recover_quectel_ecm.sh", "radxa/scripts/recover_quectel_ecm.sh", True),
            (RADXA_DIR / "scripts" / "axonyx_cellular.py", "radxa/scripts/axonyx_cellular.py", True),
            (RADXA_DIR / "scripts" / "axonyx-cellular.service", "radxa/scripts/axonyx-cellular.service", False),
        ]
        self.run("mkdir -p ~/radxa/scripts ~/radxa/inference", timeout=15)
        for local, rel, executable in bundle:
            if not local.is_file():
                log_connect(f"flash bundle missing locally: {local}")
                continue
            self.sftp_put(local, rel, executable=executable)

    def flash_field_config(self, config: dict) -> str:
        """Write field_config.json and enable boot-time systemd service."""
        import base64
        import json

        self._deploy_flash_bundle()

        payload = json.dumps(config, indent=2)
        b64 = base64.standard_b64encode(payload.encode()).decode()
        self.run(
            f"mkdir -p ~/.axonyx && echo '{b64}' | base64 -d > ~/.axonyx/field_config.json",
            timeout=20,
        )
        log_connect("field_config.json written on Cubie")
        code, text = self.run(
            "AXONYX_SUDO_PW=radxa bash ~/radxa/scripts/flash_field_config.sh",
            timeout=180,
        )
        if code != 0:
            # Fallback if shell script missing or bash issue
            code2, text2 = self.run(
                "AXONYX_SUDO_PW=radxa python3 ~/radxa/scripts/install_thunder_from_config.py "
                "&& echo radxa | sudo -S systemctl restart axonyx-thunder.service",
                timeout=180,
            )
            if code2 != 0:
                raise RuntimeError(f"Flash failed:\n{text}\n\nFallback:\n{text2}")
            text = text2
        log_connect(f"flash ok: {text[:200]}")
        return text or "Flashed — axonyx-thunder will start on every power-on"
