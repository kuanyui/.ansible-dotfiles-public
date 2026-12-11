# Common Guidelines
<!-- https://github.com/multica-ai/andrej-karpathy-skills/blob/main/CLAUDE.md -->

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

# Project Guidelines

- **Execution transparency is a core principle.** When a behavior can be visible or hidden, choose visible: fail loudly (never swallow an error to keep a step green), print commands before running them, never hide a step behind a vague message. A silent wrong "success" is worse than a loud failure - the concrete forms are the print-command and privileged-action rules below.
- NEVER commit, stage, or push (`git commit` / `git add` / `git push`) - and don't offer to, even after large multi-file changes. Make the edits and stop; the user reviews and commits in their own batches, so leave the working tree dirty.
- **Concurrency: when the user DOES explicitly authorize committing for a task, stage ONLY the exact files you yourself modified - by explicit path.** Other sessions may be editing this same project at the same time, so their in-progress changes can be sitting in the working tree alongside yours. NEVER `git add -A` / `git add .` / `git add -u` / `git commit -a` / stage whole directories - that sweeps another session's unfinished work into your commit. Before each commit run `git status` to see what's dirty, `git add <specific paths>` only your files, and confirm with `git status` that nothing foreign is staged. If a file you need to commit also has changes you didn't make, STOP and ask rather than committing a mixed file.
- **Self-commit grant is per-session and explicit.** By default (the user did NOT say "you may commit this session") committing is FORBIDDEN - make edits and stop, per the rule above. Only when the user grants it for the session may you commit yourself.
- **Correcting your OWN not-yet-pushed commit: amend, never stack a fix-up.** If a commit you made this session is wrong and is NOT pushed (nothing foreign on top), fold the fix INTO it (`git commit --amend`, or `git reset --soft <base>` + one commit for several) - never add a second "fix the previous commit" commit. Pushed commits: never rewrite.
- **Worktree cleanup is YOUR job - never leave an orphan.** Name a worktree's branch with a `worktree-` prefix so it's identifiable as throwaway (a plain name like `aardvark-dns-fix` gives the user no way to tell it's a worktree branch). When the work is done, fold your changes back into the original branch yourself (`cherry-pick` or `rebase`), then remove BOTH the worktree and its branch - do not leave them for the user to delete by hand. Fold-back via a real commit only if self-commit is granted this session (above); otherwise apply the diff onto the original branch's working tree and leave it dirty.
- Commit-message scope `type: [scope] subject` - when `[scope]` names a specific FILE, write it WITH its extension (`[REFACTOR.md]`, `[Makefile]`, `[roles/vm_incus/tasks/main.yml]`); when it names a role / component / phase (not a file), no extension (`[apparmor]`, `[provision]`, `[0e]`). A sweeping multi-file change may use a glob (`[roles/apparmor/**]`) or phase label (`[0e]`) instead of listing files.
- Regression-fix commits: `fix: [scope] (Regression) <subject>` - put the `(Regression)` marker in the subject AND cite the commit / phase that introduced it in the body (e.g. "Phase 1.3 / 8027ffd moved the dotfiles"). User's convention.
- Sandbox is YOUR verification step, never a question. When a change touches a role that has a sandbox config (`scripts/sandbox/configs/<name>.py`), run its target (`make <name>-sandbox`, e.g. `vm-incus-sandbox` / `sandbox-essentials-user`) YOURSELF to finish the job - same reflex as `py_compile` / `ansible-playbook --syntax-check`. NEVER ask "should I run the sandbox?" or offer it as an option; just run it and report the result. (It builds a podman+systemd container, ~2-3 min; if the `/tmp` tmpfs fills, `podman unshare rm -rf /tmp/ansible-dotfiles-sandbox-*` between runs.)
- Task tracking: the in-session task tool (TaskCreate / TaskList) is local, ephemeral, and not git-tracked, so it doesn't survive across machines. Mirror every task into a committed `TODO.md` (one line each: status + subject) - the durable, in-repo source of truth; keep the two in sync.
- Auto-memory (`~/.claude/projects/<project>/memory/`) is local-only and doesn't follow the user across machines - never rely on it. Anything durable (a project rule, working preference, debug lesson) goes in THIS git-tracked `CLAUDE.md`, not auto-memory. Tempted to `Write` a memory file? Add a `CLAUDE.md` bullet instead.
- Debugging any external tool (`incus` / `podman`, a library, daemon, API, framework): `WebFetch` / `WebSearch` its upstream source / docs / issues FIRST, then conclude. Cite the source (GitHub raw path, doc URL, dated thread), or frame the claim as an explicit assumption to verify - never fabricate "version N does B" from memory. "I remembered" is not a citation.
- All code content (comments, variable names, strings) must be in English.
- Variable names must be unambiguous in isolation - the name alone answers "X of what?". Not `current` / `zone` / `name` / `path` / `count`, but `current_zone_of_bridge` / `firewalld_zone` / `vm_name` / `staging_dir` / `mount_count`. Applies to all languages (bash, Python, Jinja, Ansible).
  - Second test, just as binding: when the value comes from a known system/convention (ansible fact, env var, API field, distro concept), name it with that source's EXACT identifier so the value domain is inferable. Not `os_family` but `ansible_os_family` (values `Debian` / `Suse` / `RedHat`, not `opensuse`); not `family` / `distro` / `mgr` but `ansible_os_family` / `os_distro` / `package_manager`. Constants/maps too: `DISTRO_TO_ANSIBLE_OS_FAMILY`, not `DISTRO_TO_FAMILY`.
- The Claude Code execution environment is NOT the user's main machine. Read only within the project dir (pwd); don't explore outside it (no `ls /home/user/`, no sibling dirs).
- Use hyphens (-) not em-dashes (—).
- Explain every new term on first use; never invent terminology. When a term / acronym / jargon first appears in a reply (`.desktop` ID, MAC, `attach_disconnected`, userns, ...), define it inline right there - one clause is enough. Always use the real spec / upstream / source name for a concept; never an ad-hoc coinage or a renamed version of an established name. If a standard name exists, use THAT and define it. The user has flagged this repeatedly - treat unexplained jargon or invented names as a defect, not a stylistic nicety.
- Documentation (READMEs, role docstrings, human-facing comments): assume dyslexic readers. Concise, no fluff; tables and short bullets over prose; cut anything that carries no information. Applies to newly-written content; don't retroactively rewrite existing docs unless editing them anyway.
- Comments must NOT restate Linux-user common sense. What `less` / `curl` / `tmux` is, what a standard command or flag does - no comment; the name alone carries it. Comment only what the code cannot say: a non-obvious constraint, ordering, exact value, or workaround. The user has flagged this repeatedly - treat a common-knowledge comment as a defect.
- "Print the command, then execute": when pointing the user at a next command (Claude replies, Makefile recipes, script error helpers), first echo the exact bare starter on its own plain-text line - that's what they copy-paste (inline execution leaves the string nowhere). Bare invocation only (`python3 scripts/foo.py`, not `... --help`) so they can append args; no placeholder garbage like `<path> [...]` (breaks double-click). Script "next-command" helpers: `echo "Run:"`, blank line, the bare command, blank line, a divider, blank line, then exec the script with `--help` so its full usage prints as reference.
- Ansible: use ansible-core only, no community.general or other collections.
- Python: every function signature needs type annotations (params + return). Modern syntax (`list[str]`, `tuple[int, str]`, `X | None`), not the deprecated `typing` aliases (`List`, `Tuple`, `Optional`).
- Ansible task names: name the controlling variables directly (e.g. "Packages to install when `provision_distro_packages_install_basic_tools` is true") so debugging needs no reverse-engineering. Conventions:
  - Backtick anything from code, not prose: var names (`setup_podman_oci_runtimes`), values (`libkrun`, `user`, `system`), binaries (`zypper`, `podman`, `crun`), flags (`+LIBKRUN`), filenames/paths (`containers.conf`, `~/.config/containers/containers.conf`, `/etc/containers/containers.conf`), Jinja (`` `{{ _podman_containers_conf_path }}` ``). Otherwise they blur into the English.
  - Tasks that write/remove a file: name the destination (the literal path, or `` `{{ var }}` `` if computed earlier) so the name answers "`~/...` or `/etc/...`?" without reading the module args.
  - Idempotence-purpose removals (deleting a deprecated / superseded file an earlier version deployed, so re-runs converge) start the `name:` with `[IDEMPOTENCE] Remove deprecated file ` then the destination path - e.g. `[IDEMPOTENCE] Remove deprecated file ~/.local/bin/{{ item }}`. The prefix flags at a glance that the task is cleanup of our own old artifacts, NOT active deployment nor neutralizing a current conflicting system file. YAML gotcha: a `name:` starting with `[` must be quoted (`name: "[IDEMPOTENCE] ..."`) or YAML parses it as a flow list.
- Target hosts are usually VMs, not bare metal. So VM-in-VM features (notably `podman_runtime: libkrun`) stay off by default (`setup_podman_oci_runtimes: false`) - nested KVM in a guest is rarely wanted. Keep them opt-in; don't enable globally without an explicit request.
- Never write the user's real home layout into committed files (docstrings, comments, examples, READMEs, tests - anywhere, incl. this CLAUDE.md): real dir names, the real username in paths, or any path learned from `local_vars/` and other gitignored state. This repo is public - leaking paths fingerprints the user and helps no one (others have different layouts). Use generic placeholders: `~/secrets`, `~/Personal/Projects/*`, `~/Personal/Vault/*` (TitleCase, clearly not a real lowercase home; avoid `~/projects/*`, too close to real layouts).
- CLI args in code / scripts / Makefiles / subprocess calls: always the long `--option` form (`--non-interactive`, `--yes`, `--recursive`), never short (`-n`, `-y`, `-r`). Short flags are opaque and command-specific (`-n` = non-interactive in `zypper`, no-recursion in `tar`, line-number in `grep`); long flags self-document in diffs and matter for security-relevant sudo flags.
- Transparency before privileged actions: any step that needs `sudo` / root, modifies system files, or fetches outside-repo assets must print BEFORE running: (1) the exact command (full argv, copyable, e.g. via `shlex.join`), (2) the source of anything installed (distro repo vs `pip` / PyPI vs `curl | sh` vs vendor binary), (3) that sudo may prompt. Never hide privileged behavior behind a vague "Installing X...".
- Ansible role naming: `_`-prefixed role dirs (e.g. `roles/_install_distro_packages/`) are internal utility roles - invoked via `ansible.builtin.include_role` from other roles, never as a standalone playbook entry point. No paired `playbooks/<role>.yml`, no Makefile target. The `_` prefix is the marker; the missing playbook is the structural check. (Same `_` convention as internal task files like `roles/apparmor/tasks/_install.yml`.)
- Ansible-managed home namespace: every face role owns exactly one hyphenated subdir under `~/.local/share/ansible-managed/`:

  ```
  ~/.local/share/ansible-managed/vm-podman/            <- roles/vm_podman
  ~/.local/share/ansible-managed/vm-incus/             <- roles/vm_incus
  ```

  - Subdir uses hyphens, the role dir uses underscores - on purpose (XDG-ish path vs Ansible role-name convention).
  - Everything the role deploys (manifest, completions, staging files, ssh keys, ...) lives inside that one subdir.
  - Uninstall = `rm -rf ~/.local/share/ansible-managed/<role-subdir>/`. No per-file manifest chasing.
  - Nothing lands directly at `~/.local/share/ansible-managed/` itself - it breaks the `.../*/zsh-completions(N)` glob in `roles/zsh/templates/.zshrc.j2` and defeats `rm -rf` uninstall.
  - Utility roles consumed by a SINGLE face role may guest inside that face role's subdir (e.g. `.../<face-role-subdir>/<utility>/`); they must NOT own a top-level subdir of their own - they're cleaned up with their host face role. (A utility role consumed by SEVERAL face roles is the "shared prebuilt-asset dir" exception below.)
  - Shared prebuilt-asset dirs: the ONE sanctioned exception to "utility roles don't own a top-level subdir". A top-level subdir owned by an internal `_`-prefixed PRODUCER role and consumed by SEVERAL face roles - e.g. `shared-prebuilt-provision-assets/`, produced by `roles/_shared_prebuilt_provision_assets`, read by `roles/vm_incus` (`ivm`) and later `vm_quickemu` / `vm_podman`. It is a REGENERABLE cache (any consumer's apply rebuilds it; it holds no unique state). Cleanup: while ONE consumer exists (today `vm_incus`/`ivm`), that consumer's uninstall removes it (apply/uninstall symmetric, low-stakes); once SEVERAL co-produce it (`qvm`/`pvm`), one consumer's uninstall must NOT delete a cache the others still need - make removal conditional / ref-counted, or hand it to a dedicated cleanup target.
- Provision registries: each registry in `roles/provision/defaults/main/` (`distro_packages.yml` / `thirdparty_software.yml`) is ONE dict variable (`provision_distro_packages` / `provision_thirdparty_software`); entries are its keys. Adding a bundle / recipe = define the entry there - NOTHING else: `roles/_shared_prebuilt_provision_assets` serializes each dict VERBATIM to the shared JSON, and the launcher completions read that JSON dynamically (see `_ivm_unit_names` in `roles/vm_incus/files/completions/_ivm` + `ivm.bash`; same pattern in the qvm/pvm completions). Per-consumer visibility: an entry MAY carry `available_on: [host|ivm|qvm|pvm]` (ABSENT = every consumer); enforcement is consumer-side and must stay in sync in BOTH places per launcher - the `available_on_this_launcher` filter in the launcher's registry loaders AND the `offered()` filter in its shell completions - plus the host-side assert in `roles/provision/tasks/main.yml`. The install toggles (`provision_distro_packages_install_*`) stay FLAT vars on purpose (a host_var can flip one without redeclaring the whole dict); registry ENTRIES cannot be overridden per-host individually (dict = replace, not merge) - that is the accepted trade-off.
- zsh completion is part of EVERY launcher feature, NOT an afterthought (this has been missed repeatedly). The completion DATA can be dynamic (reads the JSON / templates), but the DISPLAY wiring is MANUAL per case: when you add a completable arg / subcommand, or new metadata a completion should surface (e.g. a `description`), update the matching `_ivm` / `_qvm` / `_pvm` case in the SAME change - use `_describe` ("name:description" -> `name  -- description`), not a bare `compadd` / name list. zsh is the login shell + the ONLY shell that shows inline descriptions (bash completions list names only; for bash users a no-arg `init` / `provision` should LIST everything + descriptions). Before calling a launcher change done, eyeball that every completion case you touched `_describe`s what it should - and run the matching `*-sandbox`.
- Launcher status / info output (`ivm info`, and the same when building `qvm` / `pvm`): print EVERY field on EVERY run, with an explicit PLACEHOLDER when it is empty / none / not-yet-set / unavailable - `(none)`, `(unset - ...)`, `(vm not running)`, `?`. NEVER hide a field by omitting its line when it has no value. A silently-absent row reads as "this VM has no such concept" (wrong + confusing); a labelled `(none)` tells the reader the field exists and is currently empty. Same spirit as the no-arg `init` / `provision` "list everything" rule above - surface the full shape, don't conditionally vanish parts of it.
- Size / usage figures in launcher output (`ivm info` Storage, `ivm list` DISK/MEM, `storage-status`; same for `qvm` / `pvm`): every printed figure carries an ultra-brief inline note naming its VIEW + SCOPE - which layer it measures (guest `df /` vs pool-internal filesystem vs host `.img` allocation) and whose it is (this VM alone vs shared by all VMs vs the whole host filesystem). An unlabelled figure WILL be misread: `ivm info`'s pool `used/total` was mistaken for per-VM usage and for real host bytes. Sparse/thin storage also states its growth semantics where the host figure prints (`shrinks only via fstrim/discard`).
