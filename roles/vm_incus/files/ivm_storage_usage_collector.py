#!/usr/bin/python3 -I
"""Sample each incus VM's `root.img` allocation for `ivm info` - run as root ONLY by
`ivm-storage-usage.service` (a systemd timer, every 5 min; sandboxed, its ONLY capability
CAP_DAC_READ_SEARCH).

Why root + CAP_DAC_READ_SEARCH: incus locks each VM dir (mode 0100, owned by its QEMU user
`incus` / `nobody`), so neither an `incus`-group user nor a capability-less root can even
`stat` a VM's `root.img`. Why safe: this takes NO user input and never reads file contents
(O_PATH + fstat only). The pool dir and the
report dir come from the unit's ExecStart (written by Ansible); the VM list comes from the
pool's own `virtual-machines/` dir.

Path safety:
  - the pool dir fd is checked to BE the root of a btrfs mount (its `mnt_id` from
    /proc/self/fdinfo looked up in /proc/self/mountinfo, whose mount point must equal the
    fd's own /proc/self/fd path) - all on the pinned fd, so no race;
  - below it, ONE path component is opened at a time (names come from the directory
    listing, so never `/` or `..`), each with O_NOFOLLOW, and each opened fd must sit on that
    SAME mount (its own `mnt_id`): a symlink or any mount crossing - a bind mount over
    `virtual-machines/`, a VM dir, or a single `root.img` - is refused on the pinned fd, so
    no race. `root.img` is opened O_PATH (no read access) and must be a regular file.
Per VM dir `<project>_<vm>` (split at the LAST `_`: project names may contain `_`, instance
names cannot; `default`-project VMs have no prefix): only a project named EXACTLY
`user-<uid>` (canonical decimal) is published, to `<report-dir>/<uid>.json` - root-owned,
readable by that uid ONLY via a POSIX ACL, written + flushed before the ACL is applied, then
atomically renamed into place. Every run rewrites every report and deletes the reports of
uids that no longer have a VM. Recorded: `st_blocks * 512` (allocated - includes extents
shared with the base image / snapshots) and `st_size` (apparent).

Quiet by design: the pool not mounted (incus stopped / unmounting) is a clean skip; a VM
created / deleted mid-run is skipped; success prints only to stdout (the unit's
`LogLevelMax=notice` keeps it out of the journal); warnings / errors - incl. any unexpected
traceback - carry a `<4>` / `<3>` syslog-priority prefix under journald so they still show.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import re
import stat
import struct
import sys
import time
import traceback
from typing import Any

INCUS_VM_DIR_NAME: str = "virtual-machines"
VM_ROOT_DISK_FILE_NAME: str = "root.img"
# Bounds one run's work (one `fstat` per VM); past this, the rest wait for a later run.
MAX_VM_DIRS_PER_RUN: int = 4096
REPORT_SCHEMA_VERSION: int = 1
MAX_UID: int = 0xFFFFFFFE  # (uid_t)-1 is the "no uid" sentinel
INCUS_USER_PROJECT_PATTERN: re.Pattern[str] = re.compile(r"user-([0-9]+)")
REPORT_FILE_NAME_PATTERN: re.Pattern[str] = re.compile(r"([0-9]+)\.json")
MOUNTINFO_OCTAL_ESCAPE_PATTERN: re.Pattern[bytes] = re.compile(rb"\\([0-7]{3})")

# `system.posix_acl_access` binary layout: linux include/uapi/linux/posix_acl_xattr.h
# (__le32 version, then __le16 tag / __le16 perm / __le32 id per entry) + posix_acl.h.
POSIX_ACL_ACCESS_XATTR_NAME: str = "system.posix_acl_access"
POSIX_ACL_XATTR_VERSION: int = 0x0002
ACL_USER_OBJ: int = 0x01
ACL_USER: int = 0x02
ACL_GROUP_OBJ: int = 0x04
ACL_MASK: int = 0x10
ACL_OTHER: int = 0x20
ACL_UNDEFINED_ID: int = 0xFFFFFFFF
ACL_READ: int = 0x04
ACL_NO_PERMISSION: int = 0x00


class PoolNotMounted(Exception):
    """The pool dir is not (or no longer) the btrfs mount - incus stopped or unmounting."""


class PoolWithoutVmDir(PoolNotMounted):
    """The pool dir looks mounted but has no `virtual-machines/` (incus creates it in every
    pool): unmounted while this run started, or damaged storage - skipped WITH a warning."""


class PoolRefused(RuntimeError):
    """The pool is mounted but must not be sampled (not btrfs, or `virtual-machines/` is a
    symlink / another mount) - logged as ONE error line, not a traceback."""


def journal_priority_prefix(syslog_priority: int) -> str:
    """`<N>` (sd-daemon priority prefix) when stderr goes to journald - systemd sets
    `JOURNAL_STREAM` for that - so the line is logged at that priority; empty otherwise,
    keeping a manual run's output plain."""
    return f"<{syslog_priority}>" if "JOURNAL_STREAM" in os.environ else ""


def mounts_by_mount_id(mountinfo_bytes: bytes) -> dict[int, tuple[str, str]]:
    """mount ID -> (mount point, filesystem type), from `/proc/self/mountinfo`. Parsed as
    BYTES on the literal `\\n` / ` ` separators the kernel emits (it octal-escapes space, tab,
    newline and backslash in paths; any other byte, incl. non-UTF-8, appears raw): field 1 =
    mount ID, field 5 = mount point, the field after the lone `-` = fstype."""
    mounts: dict[int, tuple[str, str]] = {}
    for mountinfo_line in mountinfo_bytes.split(b"\n"):
        mountinfo_fields: list[bytes] = mountinfo_line.split(b" ")
        if len(mountinfo_fields) < 10:
            continue
        separator_index: int = mountinfo_fields.index(b"-", 6)
        mount_point: bytes = MOUNTINFO_OCTAL_ESCAPE_PATTERN.sub(
            lambda escape_match: bytes([int(escape_match.group(1), 8)]), mountinfo_fields[4])
        mounts[int(mountinfo_fields[0])] = (os.fsdecode(mount_point), os.fsdecode(mountinfo_fields[separator_index + 1]))
    return mounts


def mount_id_of_fd(open_fd: int) -> int:
    """The `mnt_id` of the mount `open_fd` lives on, from /proc/self/fdinfo/<fd>."""
    with open(f"/proc/self/fdinfo/{open_fd}", encoding="utf-8") as fdinfo_file:
        for fdinfo_line in fdinfo_file:
            fdinfo_key, _, fdinfo_value = fdinfo_line.partition(":")
            if fdinfo_key == "mnt_id":
                return int(fdinfo_value)
    raise RuntimeError(f"no mnt_id in /proc/self/fdinfo/{open_fd}")


def open_component_on_mount(dir_fd: int, component_name: str, open_flags: int, expected_mount_id: int) -> int:
    """openat(dir_fd, component_name) of ONE path component with O_NOFOLLOW, verified to
    sit on `expected_mount_id` - else OSError(EXDEV) (the fd is closed)."""
    if "/" in component_name or component_name in ("", ".", ".."):
        raise ValueError(f"not a single path component: {component_name!r}")
    opened_fd: int = os.open(component_name, open_flags | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dir_fd)
    if mount_id_of_fd(opened_fd) != expected_mount_id:
        os.close(opened_fd)
        raise OSError(errno.EXDEV, "crosses a mount", component_name)
    return opened_fd


def open_pool_dir(pool_dir: str) -> int:
    """An fd of `pool_dir`, verified to be the ROOT of a btrfs mount: the PINNED fd's own path
    (/proc/self/fd/<fd>, no second lookup of `pool_dir`) is its mount's mount point. Raises
    PoolNotMounted when `pool_dir` is missing or not a mount root (incus stopped /
    unmounting), its PoolWithoutVmDir subclass when it has no `virtual-machines/`,
    PoolRefused when it is mounted but not btrfs (a misconfiguration)."""
    try:
        pool_dir_fd: int = os.open(pool_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError as missing_error:
        raise PoolNotMounted(f"{pool_dir} does not exist") from missing_error
    try:
        with open("/proc/self/mountinfo", "rb") as mountinfo_file:
            pool_mount_point, pool_fstype = mounts_by_mount_id(mountinfo_file.read()).get(
                mount_id_of_fd(pool_dir_fd), ("", ""))
        if pool_mount_point != os.readlink(f"/proc/self/fd/{pool_dir_fd}"):
            raise PoolNotMounted(f"{pool_dir} is not mounted (incus stopped?)")
        # The unit bind-mounts the pool dir into its namespace, so an EMPTY dir (pool unmounted
        # right after the unit's ConditionPathIsMountPoint= passed) is a mount root here too.
        # A real incus pool always has `virtual-machines/` (one of incus's base dirs).
        try:
            os.stat(INCUS_VM_DIR_NAME, dir_fd=pool_dir_fd, follow_symlinks=False)
        except FileNotFoundError as missing_error:
            raise PoolWithoutVmDir(f"{pool_dir} has no {INCUS_VM_DIR_NAME}/ - unmounted while this run "
                                   f"started, or incomplete incus storage") from missing_error
        if pool_fstype != "btrfs":
            raise PoolRefused(f"{pool_dir} is a {pool_fstype} mount, not btrfs")
    except BaseException:
        os.close(pool_dir_fd)
        raise
    return pool_dir_fd


def read_only_for_uid_acl_xattr(uid: int) -> bytes:
    """A `system.posix_acl_access` value granting read to the owner (root) and `uid` only.
    Entries are in the tag order `posix_acl_valid` requires; a named USER entry requires a
    MASK. The kernel then sets the mode's group bits from the MASK (mode 0440)."""
    acl_entries: list[tuple[int, int, int]] = [
        (ACL_USER_OBJ, ACL_READ, ACL_UNDEFINED_ID),
        (ACL_USER, ACL_READ, uid),
        (ACL_GROUP_OBJ, ACL_NO_PERMISSION, ACL_UNDEFINED_ID),
        (ACL_MASK, ACL_READ, ACL_UNDEFINED_ID),
        (ACL_OTHER, ACL_NO_PERMISSION, ACL_UNDEFINED_ID),
    ]
    return struct.pack("<I", POSIX_ACL_XATTR_VERSION) + b"".join(
        struct.pack("<HHI", acl_tag, acl_permission, acl_id) for acl_tag, acl_permission, acl_id in acl_entries)


def sample_root_disk(vm_dirs_fd: int, vm_dir_name: str, pool_mount_id: int) -> dict[str, Any] | None:
    """`{allocated_bytes, apparent_bytes}` of `<vm_dir_name>/root.img`, `{error}`, or None
    when it is gone (a VM deleted or still being created mid-run). A symlinked VM dir fails
    O_DIRECTORY|O_NOFOLLOW; a symlinked `root.img` fstat-s as a link, not a regular file."""
    try:
        vm_dir_fd: int = open_component_on_mount(vm_dirs_fd, vm_dir_name, os.O_PATH | os.O_DIRECTORY, pool_mount_id)
        try:
            root_disk_fd: int = open_component_on_mount(vm_dir_fd, VM_ROOT_DISK_FILE_NAME, os.O_PATH, pool_mount_id)
        finally:
            os.close(vm_dir_fd)
    except OSError as open_error:
        if open_error.errno == errno.ENOENT:
            return None
        if open_error.errno in (errno.ELOOP, errno.ENOTDIR):
            return {"error": "a symlink in the path - skipped"}
        if open_error.errno == errno.EXDEV:
            return {"error": "the path crosses a mount - skipped"}
        return {"error": f"cannot open {VM_ROOT_DISK_FILE_NAME}: {open_error.strerror}"}
    try:
        root_disk_stat: os.stat_result = os.fstat(root_disk_fd)
    finally:
        os.close(root_disk_fd)
    if not stat.S_ISREG(root_disk_stat.st_mode):
        return {"error": f"{VM_ROOT_DISK_FILE_NAME} is not a regular file - skipped"}
    return {"allocated_bytes": root_disk_stat.st_blocks * 512, "apparent_bytes": root_disk_stat.st_size}


def uid_of_user_project(incus_project: str) -> int | None:
    """The uid of an incus-user project named EXACTLY `user-<uid>` (canonical decimal, so
    `user-01000` is NOT uid 1000), else None."""
    user_project_match: re.Match[str] | None = INCUS_USER_PROJECT_PATTERN.fullmatch(incus_project)
    if user_project_match is None:
        return None
    uid: int = int(user_project_match.group(1))
    return uid if uid <= MAX_UID and incus_project == f"user-{uid}" else None


def sample_user_project_vms(pool_dir_fd: int) -> dict[int, dict[str, dict[str, Any]]]:
    """uid -> {vm_name -> sample} for every `user-<uid>_<vm>` dir below the pool.
    `virtual-machines/` gone (pool unmounted mid-run) = PoolNotMounted, so no report is
    wiped; a symlinked one or one on another mount = PoolRefused (never followed / crossed)."""
    pool_mount_id: int = mount_id_of_fd(pool_dir_fd)
    try:
        vm_dirs_fd: int = open_component_on_mount(pool_dir_fd, INCUS_VM_DIR_NAME, os.O_RDONLY | os.O_DIRECTORY,
                                                  pool_mount_id)
    except FileNotFoundError as missing_error:
        raise PoolNotMounted(f"{INCUS_VM_DIR_NAME}/ vanished mid-run (pool unmounted?)") from missing_error
    except OSError as open_error:
        if open_error.errno in (errno.EXDEV, errno.ELOOP, errno.ENOTDIR):
            raise PoolRefused(f"{INCUS_VM_DIR_NAME}/ is a symlink or another mount - nothing sampled") from open_error
        raise
    samples_by_uid: dict[int, dict[str, dict[str, Any]]] = {}
    try:
        with os.scandir(vm_dirs_fd) as vm_dir_entries:
            vm_dir_names: list[str] = sorted(vm_dir_entry.name for vm_dir_entry in vm_dir_entries)
        if len(vm_dir_names) > MAX_VM_DIRS_PER_RUN:
            print(f"{journal_priority_prefix(4)}WARNING: {len(vm_dir_names)} VM dirs - sampling only the "
                  f"first {MAX_VM_DIRS_PER_RUN}", file=sys.stderr)
        for vm_dir_name in vm_dir_names[:MAX_VM_DIRS_PER_RUN]:
            incus_project, project_separator, vm_name = vm_dir_name.rpartition("_")
            uid: int | None = uid_of_user_project(incus_project) if project_separator else None
            if uid is None:
                continue
            root_disk_sample: dict[str, Any] | None = sample_root_disk(vm_dirs_fd, vm_dir_name, pool_mount_id)
            if root_disk_sample is not None:
                samples_by_uid.setdefault(uid, {})[vm_name] = root_disk_sample
    finally:
        os.close(vm_dirs_fd)
    return samples_by_uid


def publish_reports(report_dir: str, samples_by_uid: dict[int, dict[str, dict[str, Any]]],
                    sampled_at_epoch_seconds: int) -> None:
    """Atomically (re)write `<report_dir>/<uid>.json` per uid (root-owned, mode 0400, then
    a read ACL for `uid` once the content is written), then delete the reports of uids
    absent from this run."""
    report_dir_fd: int = os.open(report_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        for uid, vm_samples in sorted(samples_by_uid.items()):
            report_bytes: bytes = (json.dumps({
                "schema": REPORT_SCHEMA_VERSION,
                "sampled_at": sampled_at_epoch_seconds,
                "incus_project": f"user-{uid}",
                "vms": vm_samples,
            }, indent=2, sort_keys=True) + "\n").encode()
            staging_file_name: str = f".{uid}.json.staging"
            try:
                os.unlink(staging_file_name, dir_fd=report_dir_fd)
            except FileNotFoundError:
                pass  # no leftover from an interrupted run - the normal case
            staging_fd: int = os.open(staging_file_name,
                                      os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                                      0o400, dir_fd=report_dir_fd)
            try:
                written_byte_count: int = 0
                while written_byte_count < len(report_bytes):
                    written_byte_count += os.write(staging_fd, report_bytes[written_byte_count:])
                os.setxattr(staging_fd, POSIX_ACL_ACCESS_XATTR_NAME, read_only_for_uid_acl_xattr(uid))
            finally:
                os.close(staging_fd)
            os.rename(staging_file_name, f"{uid}.json", src_dir_fd=report_dir_fd, dst_dir_fd=report_dir_fd)
        for report_file_name in os.listdir(report_dir_fd):
            report_file_match: re.Match[str] | None = REPORT_FILE_NAME_PATTERN.fullmatch(report_file_name)
            if report_file_match and int(report_file_match.group(1)) not in samples_by_uid:
                os.unlink(report_file_name, dir_fd=report_dir_fd)
    finally:
        os.close(report_dir_fd)


def main() -> None:
    argument_parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    argument_parser.add_argument("--pool-dir", required=True,
                                 help="the incus btrfs pool mount, e.g. /var/lib/incus/storage-pools/default")
    argument_parser.add_argument("--report-dir", required=True, help="where `<uid>.json` reports go")
    parsed_args: argparse.Namespace = argument_parser.parse_args()
    try:
        pool_dir_fd: int = open_pool_dir(os.path.normpath(parsed_args.pool_dir))
        try:
            samples_by_uid: dict[int, dict[str, dict[str, Any]]] = sample_user_project_vms(pool_dir_fd)
        finally:
            os.close(pool_dir_fd)
    except PoolWithoutVmDir as without_vm_dir_error:
        print(f"{journal_priority_prefix(4)}WARNING: skipped: {without_vm_dir_error} - reports kept as they are",
              file=sys.stderr)
        return
    except PoolNotMounted as not_mounted_error:
        print(f"skipped: {not_mounted_error} - reports kept as they are")
        return
    publish_reports(parsed_args.report_dir, samples_by_uid, int(time.time()))
    vm_count: int = sum(len(vm_samples) for vm_samples in samples_by_uid.values())
    print(f"sampled {vm_count} VM root disk(s) for {len(samples_by_uid)} `user-<uid>` project(s) "
          f"-> {parsed_args.report_dir}")


if __name__ == "__main__":
    try:
        main()
    except PoolRefused as refused_error:
        print(f"{journal_priority_prefix(3)}ERROR: {refused_error}", file=sys.stderr)
        sys.exit(1)
    except Exception:  # noqa: BLE001 - re-reported at err priority, then a failing exit
        for traceback_line in traceback.format_exc().splitlines():
            print(f"{journal_priority_prefix(3)}{traceback_line}", file=sys.stderr)
        sys.exit(1)
