# ivm bash completion (ansible-managed by roles/vm_incus). bashrc sources every
# file under `~/.local/share/ansible-managed/*/bash-completions/` - see
# roles/bash/templates/.bashrc.j2. Two levels: subcommands, then their args - template
# names for `init`/`env`, unit names for `provision`, `snapshot` actions + snapshot
# names, script names for `script`, `user`/`root`.
# All installable unit names for `provision`: keys of the materialized distro-bundle
# + thirdparty-recipe registries + dotfiles feature dirs, from the SHARED provision-asset
# cache (python3 is an ivm dependency, so always present).
_ivm_unit_names() {
    local shared_root="${SHARED_PREBUILT_PROVISION_ASSETS_ROOT:-$HOME/.local/share/ansible-managed/shared-prebuilt-provision-assets}"
    python3 - "$shared_root" 2>/dev/null <<'PY'
import json, os, sys
shared_root = sys.argv[1]
LAUNCHER = "ivm"
def offered(entry):
    # Same `available_on` rule as the launcher's registry loader: the entry's list of
    # consumers; absent = every consumer.
    if not isinstance(entry, dict):
        return True
    available_on = entry.get("available_on")
    return available_on is None or LAUNCHER in available_on
names = []
for f in ("distro-package-groups.json", "thirdparty-software.json"):
    p = os.path.join(shared_root, f)
    if os.path.exists(p):
        try:
            names += [key for key, val in json.load(open(p)).items() if offered(val)]
        except Exception:
            pass
dotfiles = os.path.join(shared_root, "dotfiles")
if os.path.isdir(dotfiles):
    names += sorted(os.listdir(dotfiles))
# A name can be in two registries (e.g. `emacs` is a package bundle AND a dotfiles
# feature) - dedupe so it is offered once, order preserved.
print("\n".join(dict.fromkeys(names)))
PY
}

_ivm() {
    COMPREPLY=()
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local prev="${COMP_WORDS[COMP_CWORD-1]}"
    local subcommands="init shell sh shell-user sh-user shell-root sh-root start reboot stop delete rename env list ls top cd info adopt storage-status overwrite-dotfiles update provision set unset snapshot gui resize mount push expose unexpose script"
    local templates_root="${IVM_ROOT:-$HOME/.local/share/ansible-managed/vm-incus/ivm}/templates"

    # --name / --root take a value: complete VM names after --name.
    if [[ "$prev" == "--name" ]]; then
        COMPREPLY=( $(compgen -W "$(incus list --format csv --columns n 2>/dev/null)" -- "$cur") )
        return
    fi

    # The subcommand is the first non-flag word after `ivm` (--root/--name take a value).
    local i sub=""
    for (( i = 1; i < COMP_CWORD; i++ )); do
        case "${COMP_WORDS[i]}" in
            --root|--name) (( i++ )) ;;
            -*) ;;
            *) sub="${COMP_WORDS[i]}"; break ;;
        esac
    done

    if [[ -z "$sub" ]]; then
        COMPREPLY=( $(compgen -W "${subcommands} --root --name --dry-run --yes" -- "$cur") )
        return
    fi

    case "$sub" in
        init|env)
            local templates=""
            if [[ -d "$templates_root" ]]; then
                local template_file
                for template_file in "$templates_root"/*.yaml; do
                    [[ -e "$template_file" ]] || continue
                    template_file="${template_file##*/}"
                    templates+="${template_file%.yaml} "
                done
            fi
            COMPREPLY=( $(compgen -W "${templates}" -- "$cur") )
            ;;
        cd)
            # Only VMs `ivm cd` can jump to: those with a dir in `user.ivm_host_bound_dir`
            # (unbound appliances and legacy VMs have no tag - `ivm cd` refuses them).
            # bash can't show inline descriptions, so `ivm cd` / `ivm list` show the dirs.
            local managed_vm_names
            managed_vm_names="$(incus list --format csv --columns n,config:user.ivm_host_bound_dir 2>/dev/null | awk -F, 'NF >= 2 && $2 != "" { print $1 }')"
            COMPREPLY=( $(compgen -W "${managed_vm_names}" -- "$cur") )
            ;;
        shell|sh|shell-user|sh-user|shell-root|sh-root|start|stop|reboot|delete|overwrite-dotfiles|update|gui|info|resize)
            # These take an optional trailing <vm> (a shortcut for --name) -> complete VM
            # names. bash can't show descriptions, so state + bound dirs show in `ivm list`.
            # `resize` also offers its flags; `stop`/`reboot` the hard-kill `--force`.
            # `start` / `stop` / `reboot` offer only the VMs ivm acts on - same incus STATE
            # filter as the zsh `_ivm` (see the reasons there): `start` = STOPPED + FROZEN;
            # `stop` / `reboot` = RUNNING, plus FROZEN / ERROR once `--force` is typed.
            local actionable_incus_states="" word_after_subcommand
            case "$sub" in
                start) actionable_incus_states="STOPPED FROZEN" ;;
                stop|reboot)
                    actionable_incus_states="RUNNING"
                    for word_after_subcommand in "${COMP_WORDS[@]:i+1:COMP_CWORD-i-1}"; do
                        [[ "$word_after_subcommand" == --force ]] && actionable_incus_states="RUNNING FROZEN ERROR"
                    done
                    ;;
            esac
            local vm_names_and_subcommand_flags
            vm_names_and_subcommand_flags="$(incus list --format csv --columns n,s 2>/dev/null \
                | awk -F, -v actionable_incus_states=" ${actionable_incus_states} " \
                    'actionable_incus_states == "  " || index(actionable_incus_states, " " $2 " ") { print $1 }')"
            [[ "$sub" == resize ]] && vm_names_and_subcommand_flags="--cpu --memory --disk ${vm_names_and_subcommand_flags}"
            [[ "$sub" == stop || "$sub" == reboot ]] && vm_names_and_subcommand_flags="--force ${vm_names_and_subcommand_flags}"
            COMPREPLY=( $(compgen -W "${vm_names_and_subcommand_flags}" -- "$cur") )
            ;;
        set|unset)
            # Two levels (like mount): the aspect after set/unset, then its args. `i` indexes
            # the set/unset word; flags may sit between, so skip them to find the aspect. bash
            # can't show descriptions - a bare `ivm set` (the Python lister) shows those.
            local aspect="" aspect_word_index
            for (( aspect_word_index = i + 1; aspect_word_index < COMP_CWORD; aspect_word_index++ )); do
                [[ "${COMP_WORDS[aspect_word_index]}" == -* ]] && continue
                aspect="${COMP_WORDS[aspect_word_index]}"; break
            done
            if [[ -z "$aspect" ]]; then
                COMPREPLY=( $(compgen -W "password ssh-server guest-shell-dir host-bound-dir user-sudo git-ssh-key static-ip" -- "$cur") )
            else
                case "$aspect" in
                    password) COMPREPLY=( $(compgen -W "user root" -- "$cur") ) ;;
                    ssh-server) COMPREPLY=( $(compgen -W "user root --pubkey" -- "$cur") $(compgen -A file -- "$cur") ) ;;
                    # `set git-ssh-key <keyfile>` takes a HOST key file; both verbs take --host.
                    git-ssh-key) COMPREPLY=( $(compgen -W "--host" -- "$cur") $(compgen -A file -- "$cur") ) ;;
                    # `set host-bound-dir [<path>]` takes a HOST directory.
                    host-bound-dir) COMPREPLY=( $(compgen -A directory -- "$cur") ) ;;
                    # `set guest-shell-dir <path>` is a GUEST path (not host-completable);
                    # `unset` of either dir aspect and `(un)set user-sudo` take no further args.
                esac
            fi
            ;;
        mount)
            # After `mount`: the action (ls/attach/shadow/detach), then args. `i` indexes
            # the `mount` word; flags may sit between, so skip them to find the action.
            local mount_action="" mount_word_index
            for (( mount_word_index = i + 1; mount_word_index < COMP_CWORD; mount_word_index++ )); do
                [[ "${COMP_WORDS[mount_word_index]}" == -* ]] && continue
                mount_action="${COMP_WORDS[mount_word_index]}"; break
            done
            # The VM this mount command targets (shadow/detach completions need its devices).
            local mount_vm="" name_index
            for (( name_index = 1; name_index < COMP_CWORD; name_index++ )); do
                if [[ "${COMP_WORDS[name_index]}" == "--name" ]]; then
                    mount_vm="${COMP_WORDS[name_index+1]}"; break
                fi
            done
            [[ -z "$mount_vm" ]] && mount_vm="$(incus list --format csv --columns n "user.ivm_host_bound_dir=$PWD" 2>/dev/null)"
            if [[ -z "$mount_action" ]]; then
                COMPREPLY=( $(compgen -W "ls attach shadow detach" -- "$cur") )
            elif [[ "$mount_action" == attach ]]; then
                # <host> is a host path; --ro / --shadow modify the share.
                COMPREPLY=( $(compgen -W "--ro --shadow" -- "$cur") $(compgen -A file -- "$cur") )
            elif [[ "$mount_action" == shadow ]]; then
                # <guest_path>: a guest directory -> offer existing mount guest paths.
                [[ -n "$mount_vm" ]] && COMPREPLY=( $(compgen -W "$(incus config show "$mount_vm" 2>/dev/null | awk '/^[[:space:]]+path:/ && $2 != "/" {print $2}')" -- "$cur") )
            elif [[ "$mount_action" == detach ]]; then
                # detach target: the VM's own mount/shadow device names (ivm_mount_* / ivm_shadow_*).
                [[ -n "$mount_vm" ]] && COMPREPLY=( $(compgen -W "$(incus config device list "$mount_vm" 2>/dev/null | grep '^ivm_')" -- "$cur") )
            fi
            ;;
        push)
            COMPREPLY=( $(compgen -W "--as-root" -- "$cur") $(compgen -A file -- "$cur") )
            ;;
        rename)
            # `incus rename` order: 1st positional may be the OLD VM (optional - omitted,
            # cwd or --name resolves it), 2nd/last is the NEW name. BOTH complete VM
            # names: a rename usually tweaks a few trailing chars, so completing the old
            # name as an editable starting point for the NEW name saves retyping it.
            COMPREPLY=( $(compgen -W "$(incus list --format csv --columns n 2>/dev/null)" -- "$cur") )
            ;;
        unexpose)
            # ONE arg - a host port or `--all` (mutually exclusive) - so nothing once it is
            # given. Host ports: the `expose-tcp-<port>` proxy device names on the target VM
            # (--name, else the cwd-bound VM), stripped to bare host ports. (`expose` takes a
            # free port number -> nothing to complete, so no case for it.)
            (( COMP_CWORD == i + 1 )) || return
            local unexpose_vm="" name_index
            for (( name_index = 1; name_index < COMP_CWORD; name_index++ )); do
                if [[ "${COMP_WORDS[name_index]}" == "--name" ]]; then
                    unexpose_vm="${COMP_WORDS[name_index+1]}"; break
                fi
            done
            [[ -z "$unexpose_vm" ]] && unexpose_vm="$(incus list --format csv --columns n "user.ivm_host_bound_dir=$PWD" 2>/dev/null)"
            local unexpose_host_ports=""
            [[ -n "$unexpose_vm" ]] && unexpose_host_ports="$(incus config device list "$unexpose_vm" 2>/dev/null | sed -n 's/^expose-tcp-//p')"
            [[ -n "$unexpose_host_ports" ]] && COMPREPLY=( $(compgen -W "$unexpose_host_ports --all" -- "$cur") )
            ;;
        storage-status)
            COMPREPLY=( $(compgen -W "--json" -- "$cur") )
            ;;
        script)
            # script <name> [args...]: the 1st positional is a script in <root>/scripts/
            # (executable, not `_`-prefixed); everything after it belongs to the script -> files.
            # bash can't show descriptions - a bare `ivm script` (the Python lister) shows those.
            local script_positional=0 script_word_index
            for (( script_word_index = i + 1; script_word_index < COMP_CWORD; script_word_index++ )); do
                [[ "${COMP_WORDS[script_word_index]}" == -* ]] || (( script_positional++ ))
            done
            if (( script_positional == 0 )); then
                local scripts_root="${IVM_ROOT:-$HOME/.local/share/ansible-managed/vm-incus/ivm}/scripts" script_names=""
                if [[ -d "$scripts_root" ]]; then
                    local script_file
                    for script_file in "$scripts_root"/*; do
                        [[ -f "$script_file" && -x "$script_file" && "${script_file##*/}" != _* ]] || continue
                        script_names+="${script_file##*/} "
                    done
                fi
                COMPREPLY=( $(compgen -W "${script_names}" -- "$cur") )
            else
                COMPREPLY=( $(compgen -A file -- "$cur") )
            fi
            ;;
        provision)
            COMPREPLY=( $(compgen -W "$(_ivm_unit_names)" -- "$cur") )
            ;;
        snapshot)
            # After `snapshot`: an action, then (for restore/delete/rename/show) an
            # EXISTING snapshot name. `i` indexes the `snapshot` word; flags may sit
            # between, so skip them. Mirrors `ivm snapshot <action> [snapname]`.
            local snapshot_action="" snapshot_action_index=-1 word_index
            for (( word_index = i + 1; word_index < COMP_CWORD; word_index++ )); do
                [[ "${COMP_WORDS[word_index]}" == -* ]] && continue
                snapshot_action="${COMP_WORDS[word_index]}"
                snapshot_action_index=$word_index
                break
            done
            if [[ -z "$snapshot_action" ]]; then
                COMPREPLY=( $(compgen -W "create list restore delete rename show" -- "$cur") )
            else
                # Count non-flag positional args already given after the action: only
                # the FIRST one is an existing snapshot name (rename's 2nd arg is new).
                local snapshot_positional=0
                for (( word_index = snapshot_action_index + 1; word_index < COMP_CWORD; word_index++ )); do
                    [[ "${COMP_WORDS[word_index]}" == -* ]] || (( snapshot_positional++ ))
                done
                case "$snapshot_action" in
                    restore|delete|rename|show)
                        if (( snapshot_positional == 0 )); then
                            # Target VM: --name wins, else the VM bound to $PWD via the
                            # user.ivm_host_bound_dir tag (exact-cwd match, no ancestor walk).
                            local snapshot_vm="" name_index
                            for (( name_index = 1; name_index < COMP_CWORD; name_index++ )); do
                                if [[ "${COMP_WORDS[name_index]}" == "--name" ]]; then
                                    snapshot_vm="${COMP_WORDS[name_index+1]}"
                                    break
                                fi
                            done
                            [[ -z "$snapshot_vm" ]] && snapshot_vm="$(incus list --format csv --columns n "user.ivm_host_bound_dir=$PWD" 2>/dev/null)"
                            [[ -n "$snapshot_vm" ]] && COMPREPLY=( $(compgen -W "$(incus snapshot list "$snapshot_vm" --format csv --columns n 2>/dev/null)" -- "$cur") )
                        fi
                        ;;
                esac
            fi
            ;;
    esac
}
complete -F _ivm ivm
