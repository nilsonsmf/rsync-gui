"""Fail-closed checks for interactive mirrors on Linux SSH destinations."""
import re
import shlex

from .config import REMOTE

SSH = ["ssh", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=10"]
IDENTITY = re.compile(r"[0-9]+:[0-9]+")


def _directory(config):
    cfg = config.validated()
    if not cfg.delete or not REMOTE.fullmatch(cfg.destination):
        raise ValueError("Expected an SSH mirror.")
    host, path = cfg.destination.split(":", 1)
    # The probe and receiver must enforce the same checks.
    target = shlex.quote(path)
    check = (
        f"test -d {target} || exit 41; "
        f"cd -P {target} || exit 42; "
        "physical=$(pwd -P) || exit 43; "
        f'test "$physical" = {target} || {{ printf "physical=%s\\n" "$physical"; exit 44; }}; '
        "test -r . || exit 45; test -w . || exit 46; test -x . || exit 47; "
        "command -v rsync >/dev/null || exit 48; "
        "command -v stat >/dev/null || exit 49; "
        "identity=$(stat -Lc %d:%i .) || exit 50; "
    )
    return host, check


_FAILURES = {
    41: "Directory missing, not a directory or inaccessible. Check the path and mount.",
    42: "Cannot enter the destination. Check directory traversal permissions.",
    43: "Cannot resolve the physical path of the destination.",
    44: "The path contains a symbolic link. Verify the mount and use the physical path.",
    45: "The SSH user cannot read the destination.",
    46: "The SSH user cannot write to the destination. Check permissions and read-only mounts.",
    47: "The SSH user cannot traverse the destination.",
    48: "rsync was not found in the remote non-interactive PATH.",
    49: "stat was not found in the remote non-interactive PATH.",
    50: "Remote stat could not read the directory identity. Check GNU stat compatibility.",
}


def probe(config, run):
    host, check = _directory(config)
    script = check + 'printf "%s\\n" "$identity"'
    output = []
    code = run([*SSH, "--", host, "sh -c " + shlex.quote(script)], output.append)
    if code == 255:
        raise ValueError("SSH connection failed. Check the host key, network and key authentication.")
    if code:
        reason = _FAILURES.get(code, f"Remote check exited with code {code}. Check shell access.")
        if code == 44:
            for line in output:
                if line.startswith("physical=/"):
                    reason += f" Physical path: {ascii(line[9:][:512])}"
                    break
        raise ValueError(f"SSH mirror ({config.destination}): {reason}")
    identities = [line for line in output if IDENTITY.fullmatch(line)]
    if len(identities) != 1:
        raise ValueError("Could not verify the remote directory identity.")
    return identities[0]


def guarded_args(config, args, identity):
    host, check = _directory(config)
    if not IDENTITY.fullmatch(identity):
        raise ValueError("Invalid remote identity.")
    # Run the receiver relative to the verified working directory. Even a rename
    # after this check cannot redirect rsync to a replacement at the original path.
    script = check + f'test "$identity" = {identity} && exec rsync "$@"'
    command = "sh -c " + shlex.quote(script) + " rsync"
    return ["--rsh=" + " ".join(SSH), "--rsync-path=" + command, *args[:-1], host + ":."]
