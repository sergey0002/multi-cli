"""_pre.py — фаза pre (C1.2): rewrite ДО запуска subprocess, после PARALLEL_ALLOW.

- denylist: когда rewrite ЗАПРЕЩЁН (streaming/interactive/pipes/sudo/…);
- inject: {args, skip_if_present} — впрыск аргументов (snip-эталон);
- defaults: args — дефолтные аргументы (не перекрывают пользователя);
- normalize для матчинга уже в _dispatch; здесь — только исполнение.
Отказы — enum-строки (sqz Skip): StateChange, Background, LongRunning, ...
"""
import re

from ._dispatch import tokenize

DENY_PATTERNS: list[tuple[str, str]] = [
    (r"(^|[ \t])(tail|less|watch)[ \t]+-f\b", "streaming"),
    (r"--watch\b", "streaming"),
    (r"journalctl[ \t]+-f\b", "streaming"),
    (r"docker[ \t]+logs[ \t]+-f\b", "streaming"),
    (r"docker[ \t]+compose[ \t]+up\b(?!.*-d)", "streaming"),
    (r"(^|[ \t])(vim|nvim|nano|emacs|ssh|python3?[ \t]+-i)\b", "interactive"),
    (r"sudo[ \t]", "sudo"),
    (r"^\s*[A-Za-z_][A-Za-z0-9_]*=", "env"),
    (r"<\(", "procsub"),
    (r"\n", "multiline"),
    (r"^\s*multi-(exec|search)\b", "recursion"),
    (r"(^|[ \t])nohup[ \t]", "Background"),
    (r"[ \t]&\s*$", "Background"),
    (r"(\^|disown)\b", "Background"),
    (r"(^|[ \t])watch[ \t]", "LongRunning"),
    (r"^\s*(cd|export|source|\.)[ \t]", "StateChange"),
]

_STATE_RE = re.compile(r"(^|[ \t;&])(cd|export|source)\b")


def deny_reason(cmd: str) -> str | None:
    """Причина запрета rewrite или None (rewrite разрешён)."""
    if "\n" in cmd:
        return "multiline"
    for pat, reason in DENY_PATTERNS:
        if reason == "multiline":
            continue
        if re.search(pat, cmd, re.M):
            return reason
    # Never append plugin defaults to a shell compound command: the suffix
    # could otherwise become an argument of a different command or redirection.
    quote = ""
    escaped = False
    for ch in cmd:
        if escaped:
            escaped = False
            continue
        if ch == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = ""
            elif quote == '"' and ch in "`$":
                return "shell_expansion"
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "|&;<>" or ch in "()`$":
            return "shell_operator"
    # An unterminated quote/escape is not safe to rewrite either.
    if quote or escaped:
        return "shell_syntax"
    return None


def _has_flag(cmd: str, flag: str) -> bool:
    """Есть ли flag как токен или flag=value (quote-aware)."""
    toks = tokenize(cmd)
    if flag in toks:
        return True
    return any(t.startswith(flag + "=") for t in toks)


def rewrite(cmd: str, plugin: dict | None) -> tuple[str, list[str]]:
    """Вернуть (cmd_executed, applied[]). Ничего не менять при отказе.

    ``plugin`` — словарь с ключами name/inject/defaults/env (движок собирает
    его из атрибутов класса плагина).
    """
    applied: list[str] = []
    reason = deny_reason(cmd)
    if reason:
        return cmd, [f"skipped_rewrite:{reason}"]
    if re.search(r"(?:^|[\s;&|])(?:[^\s/]+/)?(?:bash|sh|zsh|dash|ksh)\s+-[A-Za-z]*c\s+['\"]", cmd):
        # Defaults дописываются в конец строки: у shell-обёрток (-c '…')
        # они оказались бы вне кавычек — семантику не меняем (§2.2).
        return cmd, ["skipped_rewrite:quoted"]

    out = cmd
    if plugin:
        inject = plugin.get("inject") or {}
        defaults_cfg = plugin.get("defaults") or {}
        # Appending any arguments after a literal -- can turn options into
        # operands or arguments to a child command. A conservative token
        # check also covers a quoted or escaped separator.
        end_of_options = "--" in tokenize(cmd)
        if end_of_options and (inject.get("args") or defaults_cfg.get("args")):
            applied.append("skipped_args:end_of_options")
        skip = inject.get("skip_if_present")
        args = inject.get("args") or []
        if args and not end_of_options and not (skip and (skip in out if isinstance(skip, str)
                                   else any(s in out for s in skip))):
            out = out + " " + " ".join(str(a) for a in args)
            applied.append("inject:" + " ".join(str(a) for a in args))

        defaults = defaults_cfg.get("args") or []
        dskip = defaults_cfg.get("skip_if_present") or []
        if isinstance(dskip, str):
            dskip = [dskip]
        # группа дефолтов добавляется целиком, только если ПЕРВИЧНЫЙ флаг
        # отсутствует (пользовательский `-n 3` не конфликтует с `-n 10`)
        # и пользователь не задал альтернативный формат (skip_if_present)
        skipped_by_user = end_of_options or any(_has_flag(out, tok) for tok in dskip)
        # git status -s/-b/-z explicitly selects a format or branch flag.
        # Adding defaults can change it, including in clustered short options.
        if plugin.get("name") == "git/status":
            tokens = tokenize(out)
            skipped_by_user = skipped_by_user or any(
                re.fullmatch(r"-[a-zA-Z]*[bsz][a-zA-Z]*", tok) for tok in tokens)
        # Git accepts both -N and attached -nN as max-count spellings.
        if plugin.get("name") == "git/log":
            skipped_by_user = skipped_by_user or any(
                re.fullmatch(r"-(?:n)?[0-9]+", tok) for tok in tokenize(out))
        if (defaults and not skipped_by_user
                and not _has_flag(out, str(defaults[0]).split("=")[0])):
            args_text = " ".join(str(a) for a in defaults)
            if plugin.get("name") == "git/log":
                # Git rejects options after an implicit pathspec. Insert before
                # all operands; if we cannot identify a literal prefix safely,
                # leave the command untouched rather than append blindly.
                prefix = re.match(r"^(\s*(?:[^\s]+/)?git\s+log)(?=\s|$)", out)
                if prefix:
                    out = out[:prefix.end()] + " " + args_text + out[prefix.end():]
                    applied.append("defaults:" + args_text)
            else:
                out = out + " " + args_text
                applied.append("defaults:" + args_text)

        # env-префиксы плагина (C2.1): GIT_PAGER=cat git log …
        env = plugin.get("env") or {}
        if isinstance(env, dict) and env:
            import shlex
            pairs = [f"{k}={v}" for k, v in sorted(env.items())]
            out = " ".join(shlex.quote(p) for p in pairs) + " " + out
            applied.append("env:" + ",".join(pairs))

    if out != cmd:
        applied.append("rewrite")
    return out, applied


def is_state_change(cmd: str) -> bool:
    return bool(_STATE_RE.match(cmd.strip()))
