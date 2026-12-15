"""Python-плагины: реестр, сборка OutputDoc и стадия движка (план 21 A3/A4).

Плагин — класс с атрибутами ``name`` и ``argv_prefix`` и методом
``transform(doc) -> OutputDoc``. Базовый класс ``Plugin`` появляется в C1;
до его готовности реестр принимает любой совместимый класс (утиная типизация).

Стадия вызывается из ``_engine._process_inner`` после generic/treegroup и
преобразование текста; если плагин вернул документ, используется он.
"""
from __future__ import annotations

from typing import Any

from .. import tokens as _tokens
from ._dispatch import normalize_tokens, tokenize
from ._doc import OutputDoc

PLUGINS: dict[str, type] = {}

DEFAULT_MAX_INPUT_BYTES = 1_000_000

METADATA_TYPES: dict[str, tuple[type, ...]] = {
    "name": (str,),
    "argv_prefix": (tuple, list),
    "on_empty": (str, dict),
    "original": (str, dict),
    "caption": (str,),
    "answers": (str, type(None)),
    "handles_failure": (bool,),
    "streams": (str,),
    "exclude_argv": (tuple, list),
    "hint": (str,),
    "hint_ok": (str,),
    "always_view": (bool,),
    "preview": (bool,),
    "defaults": (dict,),
    "env": (dict,),
    "view_format": (str,),
    "attributes": (dict,),
    "redacts_secrets": (bool,),
    "tests": (tuple, list),
    "children": (tuple, list),
    "inject": (dict,),
    "capabilities": (tuple, list),
    "preview_min_lines": (int,),
    "preview_head": (int,),
    "preview_tail": (int,),
    "min_input_length": (int,),
    "min_input_tokens": (int,),
    "ratio_gate": (int, float),
    "recover_critical_lines": (int,),
    "noise_lines": (tuple, list),
    "json_compact": (bool,),
    "ansi": (bool,),
}


class Plugin:
    """Базовый класс плагина (план 20 §2.3, план 21 C1).

    Метаданные — атрибуты класса; анализ — ``transform(doc)``; рендер и
    решение — тонкий сахар над ``tools/``. Никакого I/O и недетерминизма.
    """

    name: str = ""
    argv_prefix: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    on_empty: str | dict = "warn"          # ok|warn|error|original|message
    original: str | dict = "never"         # never|always|on_error|only
    caption: str = ""                      # ASCII English, <= 80
    answers: str | None = None             # вопрос из закрытого списка 6.18
    handles_failure: bool = False
    streams: str = "stdout"                # stdout | stderr | both
    exclude_argv: tuple[str, ...] = ()
    tests: tuple[dict, ...] = ()           # golden: input -> expected
    children: tuple[dict, ...] = ()
    inject: dict = {}
    preview_min_lines: int | None = None
    preview_head: int | None = None
    preview_tail: int | None = None
    min_input_length: int | None = None
    min_input_tokens: int | None = None
    ratio_gate: float | None = None
    recover_critical_lines: int | None = None
    noise_lines: tuple | None = None
    json_compact: bool | None = None
    ansi: bool | None = None

    def __init__(self, cfg: dict | None = None) -> None:
        self.cfg: dict = dict(cfg or {})

    # точка решения — единственный обязательный метод
    def transform(self, doc: OutputDoc) -> OutputDoc:
        raise NotImplementedError

    # --- рендер и анализ: сахар над tools/ (§2.3.1) ---
    def table(self, lines: Any, regex: str):
        """Таблица из строк по регэкспу с именованными группами."""
        from ..tools.table import Table
        return Table.parse(lines, regex)

    def critical(self, text: str) -> list[str]:
        """Строки, меняющие решение (reuse ``_critical``)."""
        from . import _critical
        return _critical.find_critical(text)

    def render_kv(self, mapping: dict) -> str:
        """``"key: value"`` по строкам, порядок словаря."""
        return "\n".join(f"{k}: {v}" for k, v in mapping.items())

    def render_counts(self, counts: dict) -> str:
        """``"passed=3 failed=0"`` — одна строка, фиксированный порядок."""
        return " ".join(f"{k}={v}" for k, v in counts.items())

    def render_section(self, title: str, lines: Any) -> str:
        """Заголовок секции + строки (детерминированно)."""
        body = "\n".join(str(ln) for ln in lines)
        return f"== {title} ==\n{body}" if body else f"== {title} =="

    def render_tree(self, tree: str) -> str:
        """ASCII-дерево уже готово — вернуть как есть."""
        return tree

    def verdict(self, doc: OutputDoc, ok: Any = (), fail: Any = ()) -> str:
        """Вердикт по маркерам: fail сильнее ok; нет маркеров — unknown."""
        if any(doc.has(p) for p in fail):
            return "failed"
        if any(doc.has(p) for p in ok):
            return "ok"
        return "unknown"

    def keep_raw(self, doc: OutputDoc) -> OutputDoc:
        """Осознанный отказ: выдать исходный вывод."""
        return doc.with_original()


def validate_plugin(cls: type) -> None:
    """Проверить метаданные класса: типы и обязательный argv_prefix."""
    name = getattr(cls, "name", None) or cls.__name__
    for attr, types in METADATA_TYPES.items():
        value = getattr(cls, attr, None)
        if value is None:
            continue  # атрибут не задан — используется значение по умолчанию
        if not isinstance(value, types):
            raise TypeError(
                f"plugin {name}: {attr} must be {'|'.join(t.__name__ for t in types)}")
    if not tuple(getattr(cls, "argv_prefix", ()) or ()):
        raise ValueError(f"plugin {name}: argv_prefix is required")
    streams = getattr(cls, "streams", "stdout")
    if streams not in ("stdout", "stderr", "both"):
        raise ValueError(f"plugin {name}: bad streams {streams!r}")
    answers = getattr(cls, "answers", None)
    if answers is not None:
        from . import _answers as _answers_mod
        if answers not in _answers_mod.SLUGS:
            raise ValueError(f"plugin {name}: unknown answers {answers!r}")
    caption = getattr(cls, "caption", "") or ""
    if caption and (not caption.isascii() or len(caption) > 80):
        raise ValueError(f"plugin {name}: caption must be ASCII, <=80 chars")
    on_empty = getattr(cls, "on_empty", "warn")
    if isinstance(on_empty, dict):
        policy = str(on_empty.get("policy", "message") or "message")
        if policy not in ("ok", "warn", "error", "original", "message"):
            raise ValueError(f"plugin {name}: bad on_empty policy {policy!r}")
    original = getattr(cls, "original", "never")
    orig_policy = (str(original.get("policy", "never") or "never")
                   if isinstance(original, dict) else str(original))
    if orig_policy not in ("never", "always", "only", "on_error"):
        raise ValueError(f"plugin {name}: bad original policy {orig_policy!r}")
    view_format = getattr(cls, "view_format", None)
    if view_format is not None and view_format not in ("lines", "json", "tree", "answer"):
        raise ValueError(f"plugin {name}: bad view_format {view_format!r}")
    allowed = set(METADATA_TYPES)
    for base in cls.__mro__[1:]:
        allowed.update(vars(base))
    unknown = sorted(
        key for key, value in vars(cls).items()
        if not key.startswith("_") and key not in allowed and not callable(value))
    if unknown:
        raise TypeError(f"plugin {name}: unknown attributes {unknown}")


def register(cls: type) -> type:
    """Зарегистрировать класс плагина (name + argv_prefix обязательны)."""
    if not (isinstance(cls, type) and issubclass(cls, Plugin)):
        raise TypeError("plugin class must subclass Plugin")
    validate_plugin(cls)
    name = getattr(cls, "name", None) or cls.__name__
    PLUGINS[name] = cls
    return cls


def reset() -> None:
    """Очистить реестр (только для тестов)."""
    PLUGINS.clear()
    global _LOADED
    _LOADED = False
    _LOAD_REPORT["loaded"] = {}
    _LOAD_REPORT["shadowed"] = []
    _LOAD_REPORT["errors"] = []


_LOADED = False
_LOAD_REPORT: dict = {"loaded": {}, "shadowed": [], "errors": []}


def _ensure_loaded() -> None:
    """Однократно загрузить drop-in и встроенные папки плагинов."""
    global _LOADED
    if _LOADED:
        return
    try:
        from . import _loader
        report = _loader.load_plugins() or {}
    except Exception as exc:
        report = {"loaded": {}, "shadowed": [],
                  "errors": [f"{type(exc).__name__}: {exc}"]}
    _LOAD_REPORT.update(report)
    if report.get("shadowed") or report.get("errors"):
        from .. import errlog
        errlog.log("engine", "plugin_load",
                   f"shadowed={report.get('shadowed')} errors={report.get('errors')}",
                   plugin="loader")
    _LOADED = True


def _prefix_score(argv, prefix) -> int | None:
    """Специфичность префикса: ``*`` — любой токен; точное совпадение дороже."""
    if not prefix or len(argv) < len(prefix):
        return None
    exact = 0
    for index, want in enumerate(prefix):
        if want == "*":
            continue
        if argv[index] != want:
            return None
        exact += 1
    return len(prefix) * 100 + exact


def match(argv: tuple[str, ...] | list[str]) -> type | None:
    """Самый специфичный плагин по префиксу argv (``*`` = любой токен)."""
    argv = tuple(normalize_tokens(list(argv)))
    best: type | None = None
    best_score = -1
    for cls in PLUGINS.values():
        prefix = tuple(getattr(cls, "argv_prefix", ()) or ())
        score = _prefix_score(tuple(argv), prefix)
        if score is None:
            continue
        exclude = tuple(getattr(cls, "exclude_argv", ()) or ())
        if exclude and len(argv) > 1 and argv[1] in exclude:
            continue
        name = getattr(cls, "name", "")
        if (score > best_score
                or (score == best_score and name < getattr(best, "name", ""))):
            best, best_score = cls, score
    return best


def build_doc(row: dict, text: str, orig: str, err_text: str,
              cfg: dict, pcfg: dict, match_argv: tuple[str, ...] | None = None
              ) -> OutputDoc:
    """Собрать OutputDoc из строки движка (без I/O).

    ``match_argv`` — argv после разворачивания обёрток (``cd … &&`` и др.);
    он используется только для матчинга и guard-проверок, ``row["argv"]``
    остаётся исходным (6.2/6.6).
    """
    stdout_meta = row.get("stdout") or {}
    stderr_meta = row.get("stderr") or {}
    command = str(row.get("cmd", ""))
    from ._dispatch import normalize_tokens
    argv = (tuple(match_argv or ())
            or tuple(row.get("argv") or ())
            or tuple(normalize_tokens(tokenize(command))))
    answer_cfg = pcfg.get("answer")
    answer_cfg = answer_cfg if isinstance(answer_cfg, dict) else {}
    return OutputDoc(
        command=command,
        argv=argv,
        attrs=dict(row.get("attrs") or {}),
        text=text,
        raw_text=orig,
        stderr_text=err_text,
        status=str(row.get("status", "ok")),
        exit_code=int(row.get("exit", 0) or 0),
        streams="both" if stderr_meta.get("path") else "stdout",
        budget_tokens=int(pcfg.get("budget_tokens", 0) or 0),
        settings={
            "stdout_path": stdout_meta.get("path", ""),
            "stderr_path": stderr_meta.get("path", ""),
            "answer_max_items": int(answer_cfg.get("max_items", 20) or 20),
            "answer_where_max_bytes": int(
                answer_cfg.get("where_max_bytes", 800) or 0),
        },
        provenance={},
        chain=[],
        depth=0,
    )


def _instantiate(cls: type, cfg: dict) -> Any:
    """Плагин принимает cfg, если его __init__ это умеет."""
    try:
        return cls(cfg)
    except TypeError:
        return cls()


def _when_ok(spec: dict, doc: OutputDoc) -> bool:
    """Детерминированный предикат ``when`` по документу (§2.10)."""
    if "status" in spec and doc.status != spec["status"]:
        return False
    if "exit" in spec:
        expected = spec["exit"]
        if isinstance(expected, str) and expected.startswith("!="):
            if str(doc.exit_code) == expected[2:]:
                return False
        elif isinstance(expected, (list, tuple)):
            if str(doc.exit_code) not in {str(v) for v in expected}:
                return False
        elif str(doc.exit_code) != str(expected):
            return False
    attrs = spec.get("attrs") or {}
    if any(doc.attrs.get(k) != v for k, v in attrs.items()):
        return False
    attrs_not = spec.get("attrs_not") or {}
    if any(doc.attrs.get(k) == v for k, v in attrs_not.items()):
        return False
    if "streams" in spec and doc.streams != spec["streams"]:
        return False
    for key, present in (("match", True), ("not_match", False)):
        pattern = spec.get(key)
        if pattern is None:
            continue
        import re as _re
        found = bool(_re.search(pattern, doc.text))
        if found is not present:
            return False
    if "raw_match" in spec:
        import re as _re
        if not _re.search(spec["raw_match"], doc.raw_text):
            return False
    tokens = spec.get("tokens") or {}
    if "min" in tokens and doc.tokens < int(tokens["min"]):
        return False
    if "max" in tokens and doc.tokens > int(tokens["max"]):
        return False
    if "count" in spec and doc.count(spec.get("match", "")) != int(spec["count"]):
        return False
    return True


def _load_child(parent_cls: type, spec: dict) -> type | None:
    """Класс дочернего плагина из ``plugin: <file>`` рядом с родителем."""
    import sys
    from pathlib import Path
    from . import _loader

    ref = spec.get("plugin")
    if not ref:
        return None
    module = sys.modules.get(getattr(parent_cls, "__module__", ""))
    base = Path(getattr(module, "__file__", "") or ".").parent
    if not (base / ref).exists():
        # Ребёнок может ссылаться на уже зарегистрированный плагин.
        return PLUGINS.get(spec.get("name") or "")
    classes = _loader._import_file(base / ref)
    name = spec.get("name")
    for cls in classes:
        if name and getattr(cls, "name", "") == name:
            return cls
    return classes[0] if classes else None


def _apply_children(parent_cls: type, doc: OutputDoc, cfg: dict,
                    applied: list[str]) -> OutputDoc:
    """Применить детей по ``when`` (first/all/default), контракт §2.10.1."""
    children = tuple(getattr(parent_cls, "children", ()) or ())
    if not children:
        return doc
    if doc.depth >= 8:
        raise ValueError("children: depth > 8")
    matched = [spec for spec in children
               if _when_ok((spec or {}).get("when") or {}, doc)]
    if not matched:
        default = next((c for c in children if (c or {}).get("default")), None)
        if default is not None:
            matched = [default]
    parent_name = getattr(parent_cls, "name", "") or ""
    for spec in matched:
        name = spec.get("name", "")
        if name and name in doc.chain + [parent_name]:
            raise ValueError(f"children: cycle at {name}")
        child_cls = _load_child(parent_cls, spec)
        if child_cls is None:
            continue          # недоступный ребёнок не блокирует следующих
        child_doc = OutputDoc(
            command=doc.command, argv=doc.argv, attrs=doc.attrs,
            text=doc.text, raw_text=doc.raw_text, stderr_text=doc.stderr_text,
            status=doc.status, exit_code=doc.exit_code,
            streams=getattr(child_cls, "streams", doc.streams),
            budget_tokens=doc.budget_tokens, settings=doc.settings,
            provenance={"parent": doc.provenance.get("plugin")},
            chain=doc.chain + [doc.provenance.get("plugin", "")],
            depth=doc.depth + 1,
        )
        child_doc.verdict = doc.verdict
        child_doc.answer_counts = doc.answer_counts
        child_doc.items = doc.items
        child_doc.where_refs = doc.where_refs
        out = _instantiate(child_cls, cfg).transform(child_doc)
        if not isinstance(out, OutputDoc):
            continue
        applied.append(f"child:{name or getattr(child_cls, 'name', '')}")
        doc = out
        doc.chain = child_doc.chain
        doc.depth = child_doc.depth
        break                     # контракт §2.10.1: первый подходящий ребёнок
    return doc


def apply(doc: OutputDoc, cfg: dict, pcfg: dict,
          applied: list[str],
          match_argv: tuple[str, ...] | None = None) -> OutputDoc | None:
    """Стадия Python-плагина: матч, guard, transform, fail-open.

    Возвращает изменённый документ или ``None`` (плагин не подошёл,
    вход слишком большой или плагин упал — тогда текст остаётся прежним).
    """
    _ensure_loaded()
    cls = match(tuple(match_argv or doc.argv or ()))
    if cls is None:
        return None

    # streams: какой поток анализирует плагин (§2.6)
    streams = getattr(cls, "streams", "stdout")
    if streams == "stderr":
        doc.text = doc.stderr_text
        doc.raw_text = doc.stderr_text
    elif streams == "both" and doc.stderr_text:
        doc.text = (doc.text + "\n" if doc.text else "") + doc.stderr_text
    doc.streams = streams

    limit = int(pcfg.get("max_input_bytes", DEFAULT_MAX_INPUT_BYTES) or 0)
    if limit and (len(doc.raw_text.encode("utf-8", errors="replace"))
                   + len((doc.stderr_text or "").encode("utf-8", errors="replace"))) > limit:
        applied.append("skipped_plugin_input")
        return None

    try:
        plugin = _instantiate(cls, cfg)
        out = plugin.transform(doc)
    except Exception as exc:  # fail-open: сырой вывод остаётся
        applied.append(f"plugin_error:{type(exc).__name__}")
        return None
    if not isinstance(out, OutputDoc):
        return None

    # handles_failure: error-digest обязан сохранить строки, меняющие решение (6.25)
    if getattr(cls, "handles_failure", False) and out.status in ("error", "timeout"):
        from ..tools import scan as _scan
        recovered = _scan.recovery_append(out.text, out.raw_text)
        if recovered != out.text:
            out.text = recovered
            applied.append("failure_retention")

    # Контракт ответа (6.17–6.26): плагин объявил answers — движок строит
    # канонический ответ по raw_text/stderr (не по digest). Если ответ
    # невозможен, verdict остаётся None → skipped_no_answer (6.24).
    answers = getattr(cls, "answers", None)
    if (answers and out.verdict is None
            and out.kind != "refuse"
            and not out.provenance.get("content_delivery")):
        from . import _answers
        _answers.build(str(answers), out, str(getattr(cls, "name", "")))

    # original-политика класса (6.28): never|always|on_error|only,
    # {policy, min_raw_tokens} — оригинал публикуется отдельным полем.
    if out.original is None:
        spec = getattr(cls, "original", "never")
        spec = spec if isinstance(spec, dict) else {"policy": spec}
        policy = str(spec.get("policy", "never") or "never")
        min_tokens = int(spec.get("min_raw_tokens", 200) or 0)
        wants = (policy == "always"
                 or policy == "only"
                 or (policy == "on_error" and out.status in ("error", "timeout")))
        if wants and _tokens.count(out.raw_text) >= min_tokens:
            applied.append(f"original:{policy}")
            out.with_original(None if policy == "only" else out.text)

    name = getattr(cls, "name", None) or cls.__name__
    out.provenance["plugin"] = name
    out.provenance["answers"] = getattr(cls, "answers", None)
    for key in ("always_view", "preview", "hint", "hint_ok", "on_empty", "caption"):
        value = getattr(cls, key, None)
        if value is not None:
            out.provenance[key] = value
    applied.append(f"plugin:{name}")
    return _apply_children(cls, out, cfg, applied)
