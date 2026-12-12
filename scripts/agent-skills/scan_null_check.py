#!/usr/bin/env python3
"""Scan Java sources for a small, reviewable subset of NC null-check smells."""

import argparse
import bisect
import os
import re
import sys
from pathlib import Path

IGNORED_DIRS = frozenset(
    {"target", "build", "out", "bin", "dist", ".git", ".gradle", ".idea", "node_modules"}
)

QUALIFIED_OPTIONAL = r"(?:[A-Za-z_$][\w$]*\s*\.\s*)*Optional"
OPTIONAL_PARAM_RE = re.compile(
    rf"(?<![\w$])(?P<optional>{QUALIFIED_OPTIONAL})\s*<[^;{{}}()=]*?>\s*"
    r"(?:\.\.\.\s*)?(?:\[\s*\]\s*)*[A-Za-z_$][\w$]*"
)
NC003_PATTERNS = (
    re.compile(r"==\s*null\s*\|\|\s*\"\"\s*\.\s*equals\s*\("),
    re.compile(r"\.\s*length\s*\(\s*\)\s*==\s*0"),
    re.compile(r"\.\s*trim\s*\(\s*\)\s*\.\s*isEmpty\s*\(\s*\)"),
    re.compile(r"\.\s*equals\s*\(\s*\"\"\s*\)"),
)

RECEIVER = r"(?:this\s*\.\s*)?[A-Za-z_$][\w$]*"
NULL_OR_EMPTY_RE = re.compile(
    rf"(?<![\w$.])(?P<left>{RECEIVER})\s*==\s*null\s*\|\|\s*"
    rf"(?P<right>{RECEIVER})\s*\.\s*(?P<method>isEmpty|size)\s*\(\s*\)"
    r"(?P<zero>\s*==\s*0(?!\d))?"
)

TYPE_NAMES = {
    **{name: "string" for name in ("String", "CharSequence")},
    **{
        name: "collection"
        for name in (
            "Collection", "List", "Set", "Map", "Queue", "Deque", "Iterable",
            "SortedSet", "NavigableSet", "SortedMap", "NavigableMap", "ConcurrentMap",
            "ArrayList", "LinkedList", "HashSet", "LinkedHashSet", "TreeSet",
            "HashMap", "LinkedHashMap", "TreeMap", "Hashtable", "ConcurrentHashMap",
            "CopyOnWriteArrayList", "CopyOnWriteArraySet", "ArrayDeque", "PriorityQueue",
        )
    },
}
TYPE_DECL_RE = re.compile(
    r"(?<![\w$])(?:[A-Za-z_$][\w$]*\s*\.\s*)*"
    r"(?P<type>" + "|".join(sorted(TYPE_NAMES)) + r")\b"
    r"(?:\s*<[^;{}()=]*?>)?\s+"
    r"(?P<name>[A-Za-z_$][\w$]*)\s*(?=[=;),:])"
)

METHOD_START_RE = re.compile(r"\b(?P<name>[A-Za-z_$][\w$]*)\s*\(")
METHOD_END_RE = re.compile(r"\s*(?:throws\s+[^{};]+)?(?P<end>[{;])")
RECORD_PREFIX_RE = re.compile(r"\brecord\s+$")
RECORD_START_RE = re.compile(r"\brecord\s+[A-Za-z_$][\w$]*(?:\s*<[^;{}()]*>)?\s*\(")
CONTROL_WORDS = frozenset(
    {"if", "for", "while", "switch", "catch", "synchronized", "try", "do"}
)
FIELD_RE = re.compile(
    r"^[ \t]*(?P<mods>(?:(?:public|protected|private|static|transient|volatile|final)\s+)+)"
    rf"(?P<optional>{QUALIFIED_OPTIONAL})\s*<[^;{{}}()=]*?>\s+"
    r"[A-Za-z_$][\w$]*\s*(?:=[^;{}]*)?;",
    re.MULTILINE,
)
MEMBER_MODIFIERS = frozenset(
    {"public", "protected", "private", "static", "transient", "volatile"}
)

ANNOTATION = r"@\s*(?:[A-Za-z_$][\w$]*\s*\.\s*)*"
ANNOTATION_NAME_RE = re.compile(ANNOTATION + r"[A-Za-z_$][\w$]*")
ANNOTATION_PREFIX_RE = re.compile(ANNOTATION + r"$")
NOT_NULL_RE = re.compile(ANNOTATION + r"NotNull\b")
WEB_INPUT_ANNOTATION_RE = re.compile(ANNOTATION + r"(?:RequestParam|RequestHeader)\b")
CONFIG_PROPERTIES_RE = re.compile(ANNOTATION + r"ConfigurationProperties\b")
VALIDATED_RE = re.compile(ANNOTATION + r"Validated\b")
CLASS_RE = re.compile(r"\b(?:class|record)\s+[A-Za-z_$][\w$]*")
TYPE_BOUNDARY_RE = re.compile(r"[;{}]|\b(?:class|interface|enum|record)\b")
PRINT_STACK_TRACE_RE = re.compile(r"\bprintStackTrace\s*\(\s*\)")
DECLARATION_MODIFIER_RE = re.compile(
    r"(?:public|protected|private|static|final|transient|volatile)\b"
)
STRING_FIELD_START_RE = re.compile(
    r"(?:[A-Za-z_$][\w$]*\s*\.\s*)*String\s+[A-Za-z_$][\w$]*"
)
MESSAGE_ATTRIBUTE_RE = re.compile(r"(?<![\w$])message\s*=")
RETURN_TYPE_PREFIX_RE = re.compile(
    r"(?P<type>(?:[A-Za-z_$][\w$]*\s*\.\s*)*[A-Za-z_$][\w$]*"
    r"(?:\s*<[^;{}()]*>)?(?:\s*\[\s*\])*)\s*$"
)
STATEMENT_KEYWORDS = frozenset(
    {"return", "throw", "throws", "yield", "case", "new", "else", "do"}
)
NONBLANK_MESSAGE_RE = re.compile(
    r"(?:not|non)[\s._-]*(?:be[\s._-]*)?blank"
    r"|非\s*空白"
    r"|(?:不能|不可|不得|不允许)\s*"
    r"(?:只包含|仅包含|包含|只有|仅有|为|是)\s*空白",
    re.IGNORECASE,
)

MESSAGES = {
    "NC-003": "手写字符串空值/空串检查，候选改用 StringUtils.hasText",
    "NC-004": "手写集合/Map 空值/空集合检查，候选改用 CollectionUtils.isEmpty",
    "NC-006": "@NotNull String 字段的消息明确要求非空白，候选改用 @NotBlank",
    "NC-008": "直接调用 printStackTrace()，候选改用日志框架记录异常",
    "NC-009-FIELD": "Optional 用作字段，候选改为普通类型并标注可空语义",
    "NC-009-PARAM": "Optional 用作方法/构造器参数，候选改为普通类型",
    "NC-014": "@ConfigurationProperties 类缺少 @Validated",
}


def sanitize_java(source, preserve_string_contents=False):
    """Mask comments/literals, optionally retaining string contents for message checks."""
    out = list(source)
    state = "code"
    i = 0
    size = len(source)

    def mask(index):
        if source[index] not in "\r\n":
            out[index] = " "

    while i < size:
        ch = source[i]
        if state == "code":
            if source.startswith("//", i):
                mask(i)
                mask(i + 1)
                i += 2
                state = "line_comment"
            elif source.startswith("/*", i):
                mask(i)
                mask(i + 1)
                i += 2
                state = "block_comment"
            elif source.startswith('\"\"\"', i):
                for j in range(i, i + 3):
                    mask(j)
                i += 3
                state = "text_block"
            elif ch == '"':
                # Keep delimiters so equals("") remains distinguishable from equals("x").
                i += 1
                state = "string"
            elif ch == "'":
                mask(i)
                i += 1
                state = "char"
            else:
                i += 1
        elif state == "line_comment":
            if ch == "\n":
                state = "code"
            else:
                mask(i)
            i += 1
        elif state == "block_comment":
            if source.startswith("*/", i):
                mask(i)
                mask(i + 1)
                i += 2
                state = "code"
            else:
                mask(i)
                i += 1
        elif state == "text_block":
            if source.startswith('\"\"\"', i):
                for j in range(i, i + 3):
                    mask(j)
                i += 3
                state = "code"
            elif ch == "\\" and i + 1 < size:
                if not preserve_string_contents:
                    mask(i)
                    mask(i + 1)
                i += 2
            else:
                if not preserve_string_contents:
                    mask(i)
                i += 1
        else:  # string or char
            delimiter = '"' if state == "string" else "'"
            preserve = preserve_string_contents and state == "string"
            if ch == "\\":
                if not preserve:
                    mask(i)
                    if i + 1 < size:
                        mask(i + 1)
                i += 2
            elif ch == delimiter:
                if state == "char":
                    mask(i)
                i += 1
                state = "code"
            else:
                if not preserve:
                    mask(i)
                i += 1
    return "".join(out)


def variable_kinds(code):
    """Index only locally declared String and collection/Map variable names."""
    return {
        match.group("name"): TYPE_NAMES[match.group("type")]
        for match in TYPE_DECL_RE.finditer(code)
    }


def normalized_receiver(receiver):
    return re.sub(r"\s+", "", receiver)


def matching_delimiter(code, opening_index):
    """Return the balanced closing delimiter, or None for malformed source."""
    pairs = {"(": ")", "{": "}", "[": "]"}
    opening = code[opening_index]
    closing = pairs[opening]
    depth = 0
    for index in range(opening_index, len(code)):
        ch = code[index]
        if ch == opening:
            depth += 1
        elif ch == closing:
            depth -= 1
            if depth == 0:
                return index
    return None


def is_annotation_name(code, name_start):
    return ANNOTATION_PREFIX_RE.search(code, 0, name_start) is not None

def is_record_declaration(code, name_start):
    return RECORD_PREFIX_RE.search(code, 0, name_start) is not None


def iter_record_component_ranges(code):
    """Yield balanced (open_paren, close_paren) ranges for record headers."""
    for match in RECORD_START_RE.finditer(code):
        params_open = match.end() - 1
        params_close = matching_delimiter(code, params_open)
        if params_close is not None:
            yield params_open, params_close

def iter_method_declarations(code):
    """Yield method-like declarations with balanced parameter-list offsets."""
    for match in METHOD_START_RE.finditer(code):
        if (match.group("name") in CONTROL_WORDS
                or is_annotation_name(code, match.start("name"))
                or is_record_declaration(code, match.start("name"))):
            continue
        params_open = match.end() - 1
        params_close = matching_delimiter(code, params_open)
        if params_close is None:
            continue
        end = METHOD_END_RE.match(code, params_close + 1)
        if end:
            yield match, params_open, params_close, end


def has_return_type_prefix(code, name_start):
    """Distinguish semicolon-terminated declarations from unqualified calls."""
    match = RETURN_TYPE_PREFIX_RE.search(code, 0, name_start)
    if not match:
        return False
    first_word = re.search(r"[A-Za-z_$][\w$]*", match.group("type"))
    return first_word and first_word.group() not in STATEMENT_KEYWORDS


def skip_spaces(code, position):
    while position < len(code) and code[position].isspace():
        position += 1
    return position


def not_null_message_expression(source, code, annotation, in_record_header=False):
    """Return a field/record-component NotNull message expression, excluding params and methods."""
    position = skip_spaces(code, annotation.end())
    arguments = None
    if position < len(code) and code[position] == "(":
        close = matching_delimiter(code, position)
        if close is None:
            return None
        arguments = (position, close)
        position = close + 1

    # Modifiers and annotations may follow @NotNull in the same declaration.
    while True:
        position = skip_spaces(code, position)
        following = ANNOTATION_NAME_RE.match(code, position)
        if following:
            position = skip_spaces(code, following.end())
            if position < len(code) and code[position] == "(":
                close = matching_delimiter(code, position)
                if close is None:
                    return None
                position = close + 1
            continue
        modifier = DECLARATION_MODIFIER_RE.match(code, position)
        if modifier:
            position = modifier.end()
            continue
        break

    field = STRING_FIELD_START_RE.match(code, position)
    if not field:
        return None
    position = skip_spaces(code, field.end())
    allowed_terminators = ",)" if in_record_header else ";="
    if position >= len(code) or code[position] not in allowed_terminators:
        return None
    if arguments is None:
        return None

    opening, closing = arguments
    message = MESSAGE_ATTRIBUTE_RE.search(code, opening + 1, closing)
    if not message:
        return None
    start = message.end()
    end = closing
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for index in range(start, closing):
        ch = code[index]
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if stack and stack[-1] == pairs[ch]:
                stack.pop()
        elif ch == "," and not stack:
            end = index
            break
    return source[start:end]


def mask_parenthesized(code):
    """Mask annotation/call arguments so their tokens are not class boundaries."""
    out = list(code)
    depth = 0
    for i, ch in enumerate(code):
        if ch == "(":
            depth += 1
            out[i] = " "
        elif ch == ")":
            depth = max(0, depth - 1)
            out[i] = " "
        elif depth and ch not in "\r\n":
            out[i] = " "
    return "".join(out)


def parameter_prefix(params, position):
    """Return the text of the current parameter that precedes `position`.

    The boundary is a comma outside brackets, so commas inside annotation
    arguments or nested generics of the same parameter are kept.
    """
    depth = 0
    start = 0
    for index in range(position - 1, -1, -1):
        ch = params[index]
        if ch in ")]}":
            depth += 1
        elif ch in "([{":
            depth -= 1
        elif ch == "," and depth == 0:
            start = index + 1
            break
    return params[start:position]


def scan_java(source):
    """Return sorted (line, column, rule, message) candidate tuples."""
    code = sanitize_java(source)
    line_starts = [0] + [i + 1 for i, ch in enumerate(source) if ch == "\n"]
    findings = set()

    def add(position, rule, message_key=None):
        line = bisect.bisect_right(line_starts, position)
        column = position - line_starts[line - 1] + 1
        findings.add((line, column, rule, MESSAGES[message_key or rule]))

    methods = list(iter_method_declarations(code))
    record_component_ranges = list(iter_record_component_ranges(code))
    declaration_positions = set()
    method_bodies = []
    for match, _params_open, _params_close, end in methods:
        if end.group("end") == "{":
            declaration_positions.add(match.start("name"))
            body_open = end.end() - 1
            body_close = matching_delimiter(code, body_open)
            if body_close is not None:
                method_bodies.append((body_open, body_close))
        elif has_return_type_prefix(code, match.start("name")):
            declaration_positions.add(match.start("name"))

    for pattern in NC003_PATTERNS:
        for match in pattern.finditer(code):
            add(match.start(), "NC-003")

    kinds = variable_kinds(code)
    for match in NULL_OR_EMPTY_RE.finditer(code):
        if normalized_receiver(match.group("left")) != normalized_receiver(match.group("right")):
            continue
        receiver = normalized_receiver(match.group("left")).removeprefix("this.")
        kind = kinds.get(receiver)
        method = match.group("method")
        if method == "size":
            if kind == "collection" and match.group("zero"):
                add(match.start(), "NC-004")
        elif kind == "collection":
            add(match.start(), "NC-004")
        elif kind == "string":
            add(match.start(), "NC-003")

    for annotation in NOT_NULL_RE.finditer(code):
        in_record_header = any(
            start < annotation.start() < end for start, end in record_component_ranges
        )
        if not in_record_header and any(
            start < annotation.start() < end for start, end in method_bodies
        ):
            continue
        expression = not_null_message_expression(
            source, code, annotation, in_record_header=in_record_header
        )

        if expression and NONBLANK_MESSAGE_RE.search(
            sanitize_java(expression, preserve_string_contents=True)
        ):
            add(annotation.start(), "NC-006")

    for match in PRINT_STACK_TRACE_RE.finditer(code):
        if match.start() in declaration_positions or is_annotation_name(code, match.start()):
            continue
        add(match.start(), "NC-008")

    for match in FIELD_RE.finditer(code):
        modifiers = set(re.findall(r"[A-Za-z]+", match.group("mods")))
        if modifiers & MEMBER_MODIFIERS:
            add(match.start("optional"), "NC-009", "NC-009-FIELD")

    param_ranges = [
        (params_open, params_close)
        for _match, params_open, params_close, _end in methods
    ] + record_component_ranges
    for params_open, params_close in param_ranges:
        params = code[params_open + 1:params_close]
        for optional in OPTIONAL_PARAM_RE.finditer(params):
            # Spring MVC unwraps Optional for @RequestParam / @RequestHeader
            # parameters natively; those parameters are not an NC-009 smell.
            if WEB_INPUT_ANNOTATION_RE.search(
                parameter_prefix(params, optional.start("optional"))
            ):
                continue
            position = params_open + 1 + optional.start("optional")
            add(position, "NC-009", "NC-009-PARAM")

    structural = mask_parenthesized(code)
    for annotation in CONFIG_PROPERTIES_RE.finditer(code):
        declaration = CLASS_RE.search(code, annotation.end())
        if not declaration:
            continue
        between = structural[annotation.end():declaration.start()]
        if TYPE_BOUNDARY_RE.search(between):
            continue
        header_start = max(
            structural.rfind(";", 0, annotation.start()),
            structural.rfind("{", 0, annotation.start()),
            structural.rfind("}", 0, annotation.start()),
        ) + 1
        header = code[header_start:declaration.start()]
        if not VALIDATED_RE.search(header):
            add(annotation.start(), "NC-014")

    return sorted(findings, key=lambda item: (item[0], item[2], item[1], item[3]))


def collect_java_files(raw_paths):
    files = set()
    for raw_path in sorted(raw_paths):
        path = Path(os.path.normpath(raw_path))
        if IGNORED_DIRS.intersection(path.parts):
            continue
        if path.is_dir():
            for root, dirs, names in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
                for name in sorted(names):
                    if name.endswith(".java"):
                        files.add(Path(root) / name)
        elif path.is_file():
            if path.suffix == ".java":
                files.add(path)
        elif not path.exists():
            raise ValueError(f"路径不存在: {path}")
    return sorted(files, key=str)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="输出有限 NC 静态候选；每条命中均需人工确认，不代表完整语义分析。"
    )
    parser.add_argument("paths", nargs="+", help="要扫描的 .java 文件或目录")
    args = parser.parse_args(argv)
    try:
        files = collect_java_files(args.paths)
    except ValueError as exc:
        parser.error(str(exc))

    rows = []
    failed = False
    for path in files:
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"{path}: 读取失败: {exc}", file=sys.stderr)
            failed = True
            continue
        for line, column, rule, message in scan_java(source):
            rows.append((str(path), line, column, rule, message))

    for path, line, column, rule, message in sorted(
        rows, key=lambda row: (row[0], row[1], row[3], row[2], row[4])
    ):
        print(f"{path}:{line} [{rule}] {message}")
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
