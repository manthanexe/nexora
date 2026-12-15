from __future__ import annotations

import ipaddress
import os
import re
import shutil
import socket
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..security_policy import sanitize_text, validate_security_rule
from .base import BaseTargetAdapter, RuleApplyResult, TargetHealth


@dataclass(slots=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


CommandRunner = Callable[[list[str], int], CommandResult]
TcpProbe = Callable[[str, int, int], bool]

_ALLOWED_VBOX_SUBCOMMANDS = {"showvminfo", "list", "startvm"}
_WINDOWS_DEFAULT_VBOXMANAGE = Path(r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe")
_VM_STATE_RE = re.compile(r'^VMState="([^"]+)"', re.MULTILINE)


def _default_command_runner(args: list[str], timeout_seconds: int) -> CommandResult:
    completed = subprocess.run(
        args,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    return CommandResult(
        returncode=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
    )


def _default_tcp_probe(host: str, port: int, timeout_seconds: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            return True
    except OSError:
        return False


class VirtualBoxTarget(BaseTargetAdapter):
    target_id = "virtualbox"
    display_name = "VirtualBox Ubuntu VM (Private Cloud)"
    mode = "private"

    def __init__(
        self,
        settings: Settings,
        command_runner: CommandRunner | None = None,
        tcp_probe: TcpProbe | None = None,
    ) -> None:
        self._settings = settings
        self._runner = command_runner or _default_command_runner
        self._tcp_probe = tcp_probe or _default_tcp_probe

    def resolve_vboxmanage(self) -> str | None:
        configured = self._settings.vboxmanage_path.strip()
        if configured:
            if Path(configured).exists():
                return configured
            found = shutil.which(configured)
            if found:
                return found
            return None

        on_path = shutil.which("VBoxManage") or shutil.which("VBoxManage.exe")
        if on_path:
            return on_path
        if os.name == "nt" and _WINDOWS_DEFAULT_VBOXMANAGE.exists():
            return str(_WINDOWS_DEFAULT_VBOXMANAGE)
        return None

    def _run_vboxmanage(self, vboxmanage: str, subcommand: str, args: list[str]) -> CommandResult:
        if subcommand not in _ALLOWED_VBOX_SUBCOMMANDS:
            raise ValueError(f"Disallowed VBoxManage operation '{subcommand}'.")
        return self._runner([vboxmanage, subcommand, *args], self._settings.subprocess_timeout_seconds)

    def _get_vm_state(self, vboxmanage: str, vm_name: str) -> tuple[str, str]:
        result = self._run_vboxmanage(vboxmanage, "showvminfo", [vm_name, "--machinereadable"])
        if result.returncode != 0:
            err = sanitize_text(result.stderr.strip() or result.stdout.strip(), self._settings.secret_values())
            return "not_found", err or f"VM '{vm_name}' not found."
        match = _VM_STATE_RE.search(result.stdout)
        state = match.group(1) if match else "unknown"
        return state, f"VM '{vm_name}' state is '{state}'."

    def check_health(self) -> TargetHealth:
        if not self._settings.is_virtualbox_configured():
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=False,
                status="unconfigured",
                reachable=False,
                message="Set VIRTUALBOX_VM_NAME and PRIVATE_VM_HOST to connect the private VM.",
                details={},
            )

        vboxmanage = self.resolve_vboxmanage()
        if not vboxmanage:
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=True,
                status="unavailable",
                reachable=False,
                message="VBoxManage executable not found. Set VBOXMANAGE_PATH or add VirtualBox to PATH.",
                details={"vm_name": self._settings.virtualbox_vm_name},
            )

        try:
            vm_state, state_msg = self._get_vm_state(vboxmanage, self._settings.virtualbox_vm_name)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=True,
                status="unavailable",
                reachable=False,
                message=f"VBoxManage check failed: {exc}",
                details={"vm_name": self._settings.virtualbox_vm_name, "vboxmanage": vboxmanage},
            )

        host = self._settings.private_vm_host.strip()
        ssh_reachable = False
        if vm_state == "running" and host:
            ssh_reachable = self._tcp_probe(
                host,
                self._settings.private_vm_ssh_port,
                min(self._settings.ssh_timeout_seconds, 5),
            )

        if vm_state == "running" and (not host or ssh_reachable):
            status = "connected" if host else "unavailable"
            reachable = bool(host and ssh_reachable)
            msg = (
                f"VM '{self._settings.virtualbox_vm_name}' is running and SSH is reachable at {host}:{self._settings.private_vm_ssh_port}."
                if host
                else f"VM '{self._settings.virtualbox_vm_name}' is running, but PRIVATE_VM_HOST is not configured."
            )
        elif vm_state == "running":
            status = "unavailable"
            reachable = False
            msg = f"VM '{self._settings.virtualbox_vm_name}' is running, but SSH at {host}:{self._settings.private_vm_ssh_port} is unreachable."
        elif vm_state in {"poweroff", "saved", "aborted"}:
            status = "stopped"
            reachable = False
            msg = f"VM '{self._settings.virtualbox_vm_name}' is powered off ({vm_state})."
        else:
            status = "unavailable"
            reachable = False
            msg = state_msg

        return TargetHealth(
            target_id=self.target_id,
            display_name=self.display_name,
            mode=self.mode,
            configured=True,
            status=status,
            reachable=reachable,
            message=msg,
            details={
                "vm_name": self._settings.virtualbox_vm_name,
                "vm_state": vm_state,
                "vboxmanage": vboxmanage,
                "private_host": host or None,
                "ssh_port": self._settings.private_vm_ssh_port,
                "app_port": self._settings.private_vm_app_port,
                "ssh_reachable": ssh_reachable,
            },
        )

    def ensure_vm_running_and_ssh_ready(self) -> tuple[bool, str]:
        if not self._settings.is_virtualbox_configured():
            return False, "VIRTUALBOX_VM_NAME is not configured."

        vboxmanage = self.resolve_vboxmanage()
        if not vboxmanage:
            return False, "VBoxManage executable not found on this host."

        host = self._settings.private_vm_host.strip()
        if not host:
            return False, "PRIVATE_VM_HOST is not configured."

        vm_name = self._settings.virtualbox_vm_name
        vm_state, state_msg = self._get_vm_state(vboxmanage, vm_name)

        if vm_state == "not_found":
            return False, state_msg

        if vm_state != "running":
            if not self._settings.virtualbox_auto_start:
                return (
                    False,
                    f"VirtualBox VM '{vm_name}' is '{vm_state}'. Start it manually or set VIRTUALBOX_AUTO_START=true.",
                )
            start_res = self._run_vboxmanage(vboxmanage, "startvm", [vm_name, "--type", "headless"])
            if start_res.returncode != 0:
                err = sanitize_text(start_res.stderr or start_res.stdout, self._settings.secret_values())
                return False, f"Failed to start VirtualBox VM '{vm_name}': {err}"

            deadline = time.monotonic() + max(self._settings.ssh_timeout_seconds, 10)
            while time.monotonic() < deadline:
                if self._tcp_probe(host, self._settings.private_vm_ssh_port, 3):
                    return True, f"VirtualBox VM '{vm_name}' started and SSH is ready."
                time.sleep(1)
            return False, f"VirtualBox VM '{vm_name}' started, but SSH on {host}:{self._settings.private_vm_ssh_port} timed out."

        if not self._tcp_probe(host, self._settings.private_vm_ssh_port, min(self._settings.ssh_timeout_seconds, 5)):
            return False, f"VirtualBox VM '{vm_name}' is running, but SSH on {host}:{self._settings.private_vm_ssh_port} is not reachable."

        return True, f"VirtualBox VM '{vm_name}' is running and SSH is ready."

    def validate_pre_deploy(self) -> tuple[bool, str]:
        if not self._settings.private_vm_ssh_user.strip():
            return False, "PRIVATE_VM_SSH_USER is not configured."
        return self.ensure_vm_running_and_ssh_ready()

    def _run_guest_ssh_command(self, remote_args: list[str]) -> CommandResult:
        host = self._settings.private_vm_host.strip()
        user = self._settings.private_vm_ssh_user.strip()
        if not host or not user:
            raise ValueError("PRIVATE_VM_HOST and PRIVATE_VM_SSH_USER must be configured.")

        ssh_bin = shutil.which("ssh") or "ssh"
        cmd = [
            ssh_bin,
            "-o",
            "BatchMode=yes",
            "-o",
            f"ConnectTimeout={self._settings.ssh_timeout_seconds}",
            "-p",
            str(self._settings.private_vm_ssh_port),
        ]
        key_path = self._settings.private_vm_ssh_key_path.strip()
        if key_path:
            cmd.extend(["-i", key_path])
        cmd.append(f"{user}@{host}")
        cmd.extend(remote_args)
        return self._runner(cmd, self._settings.subprocess_timeout_seconds)

    def _check_admin_ssh_lockout(self, protocol: str, port: int, source_cidr: str) -> str | None:
        admin_cidr = self._settings.private_vm_admin_cidr.strip()
        if not admin_cidr or protocol.lower() != "tcp" or port != self._settings.private_vm_ssh_port:
            return None
        try:
            admin_net = ipaddress.ip_network(admin_cidr, strict=False)
            rule_net = ipaddress.ip_network(source_cidr, strict=False)
            if admin_net.version == rule_net.version and (admin_net.subnet_of(rule_net) or admin_net == rule_net):
                return (
                    f"Refusing to remove SSH rule covering configured administrator CIDR '{admin_cidr}' "
                    "to prevent locking out the deployment host."
                )
        except ValueError:
            return None
        return None

    def apply_security_rule(
        self,
        *,
        protocol: str,
        port: int,
        source_cidr: str,
        description: str | None = None,
        previous_rule: tuple[str, int, str] | None = None,
    ) -> RuleApplyResult:
        normalized_cidr = validate_security_rule("virtualbox", protocol, port, source_cidr)
        proto = protocol.lower()

        if not self._settings.private_vm_host.strip():
            return RuleApplyResult(
                success=False,
                supported=True,
                message="PRIVATE_VM_HOST is not configured; cannot reach Ubuntu guest for UFW updates.",
            )

        try:
            status_res = self._run_guest_ssh_command(["sudo", "-n", "ufw", "status"])
            if status_res.returncode != 0:
                detail = sanitize_text(status_res.stderr or status_res.stdout, self._settings.secret_values())
                return RuleApplyResult(
                    success=False,
                    supported=True,
                    message=(
                        "Unable to query UFW on the Ubuntu guest via non-interactive SSH. "
                        f"Ensure UFW is enabled and passwordless sudo is configured for ufw. Details: {detail}"
                    ),
                )

            if "Status: active" not in status_res.stdout:
                return RuleApplyResult(
                    success=False,
                    supported=True,
                    message=(
                        "UFW is installed on the Ubuntu guest but not active. "
                        "Manual step on guest: ensure SSH is allowed for your admin IP (`sudo ufw allow from <ADMIN_CIDR> to any port 22 proto tcp`) then run `sudo ufw enable`."
                    ),
                )

            if previous_rule and previous_rule != (proto, int(port), normalized_cidr):
                prev_proto, prev_port, prev_cidr = previous_rule
                lockout_err = self._check_admin_ssh_lockout(prev_proto, prev_port, prev_cidr)
                if lockout_err:
                    return RuleApplyResult(success=False, supported=True, message=lockout_err)
                del_res = self._run_guest_ssh_command(
                    ["sudo", "-n", "ufw", "delete", "allow", "from", prev_cidr, "to", "any", "port", str(prev_port), "proto", prev_proto]
                )
                if del_res.returncode != 0 and "Could not delete non-existent rule" not in (del_res.stdout + del_res.stderr):
                    detail = sanitize_text(del_res.stderr or del_res.stdout, self._settings.secret_values())
                    return RuleApplyResult(
                        success=False,
                        supported=True,
                        message=(
                            f"Failed to delete previous UFW rule ({prev_proto.upper()} {prev_port} from {prev_cidr}). "
                            f"Manual cleanup may be required. Details: {detail}"
                        ),
                    )

            add_res = self._run_guest_ssh_command(
                ["sudo", "-n", "ufw", "allow", "from", normalized_cidr, "to", "any", "port", str(int(port)), "proto", proto]
            )
            if add_res.returncode != 0:
                detail = sanitize_text(add_res.stderr or add_res.stdout, self._settings.secret_values())
                return RuleApplyResult(
                    success=False,
                    supported=True,
                    message=f"UFW rule application failed: {detail}",
                )

            return RuleApplyResult(
                success=True,
                supported=True,
                message=f"Applied UFW allow rule for {proto.upper()} {port} from {normalized_cidr} on VirtualBox guest.",
                details={"vm_name": self._settings.virtualbox_vm_name, "host": self._settings.private_vm_host},
            )
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return RuleApplyResult(
                success=False,
                supported=True,
                message=sanitize_text(f"VirtualBox UFW command failed: {exc}", self._settings.secret_values())
                or "VirtualBox UFW command failed.",
            )

    def revoke_security_rule(
        self,
        *,
        protocol: str,
        port: int,
        source_cidr: str,
    ) -> RuleApplyResult:
        normalized_cidr = validate_security_rule("virtualbox", protocol, port, source_cidr)
        proto = protocol.lower()

        lockout_err = self._check_admin_ssh_lockout(proto, port, normalized_cidr)
        if lockout_err:
            return RuleApplyResult(success=False, supported=True, message=lockout_err)

        if not self._settings.private_vm_host.strip():
            return RuleApplyResult(
                success=False,
                supported=True,
                message="PRIVATE_VM_HOST is not configured; cannot reach Ubuntu guest to revoke UFW rule.",
            )

        try:
            del_res = self._run_guest_ssh_command(
                ["sudo", "-n", "ufw", "delete", "allow", "from", normalized_cidr, "to", "any", "port", str(int(port)), "proto", proto]
            )
            combined = del_res.stdout + del_res.stderr
            if del_res.returncode != 0 and "Could not delete non-existent rule" not in combined:
                detail = sanitize_text(del_res.stderr or del_res.stdout, self._settings.secret_values())
                return RuleApplyResult(
                    success=False,
                    supported=True,
                    message=(
                        f"Could not guarantee exact UFW rule deletion for {proto.upper()} {port} from {normalized_cidr}. "
                        f"Check `sudo ufw status numbered` on the guest. Details: {detail}"
                    ),
                )

            return RuleApplyResult(
                success=True,
                supported=True,
                message=f"Revoked UFW rule for {proto.upper()} {port} from {normalized_cidr} on VirtualBox guest.",
            )
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return RuleApplyResult(
                success=False,
                supported=True,
                message=sanitize_text(f"VirtualBox UFW revoke failed: {exc}", self._settings.secret_values())
                or "VirtualBox UFW revoke failed.",
            )
