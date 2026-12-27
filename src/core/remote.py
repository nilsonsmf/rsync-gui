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
    # Enter the exact, physical directory. Reject symlinks, including ancestors.
    check = (f"cd -P {shlex.quote(path)} && "
             f'[ "$(pwd -P)" = {shlex.quote(path)} ] && '
             "test -r . && test -w . && test -x .")
    return host, check


def probe(config, run):
    host, check = _directory(config)
    script = check + " && command -v rsync >/dev/null && stat -Lc %d:%i ."
    output = []
    code = run([*SSH, "--", host, "sh -c " + shlex.quote(script)], output.append)
    if code == 255:
        raise ValueError("SSH connection failed. Check the host key, network and key authentication.")
    if code:
        raise ValueError("SSH mirror requires rsync, GNU stat and an existing writable directory "
                         "without symbolic links. Check the remote path and permissions.")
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
    script = (check + f' && [ "$(stat -Lc %d:%i .)" = {identity} ]'
              ' && exec rsync "$@"')
    command = "sh -c " + shlex.quote(script) + " rsync"
    return ["--rsh=" + " ".join(SSH), "--rsync-path=" + command, *args[:-1], host + ":."]
