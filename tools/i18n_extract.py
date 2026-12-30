"""i18n_extract.py — 界面文案抽取：把中文文案包成 tr(...) / trf(...)。

为什么要有这个工具：界面多语言的前提是**所有面向用户的文案都走翻译函数**。
靠人肉搜索必然漏，所以这里用 AST 扫（不是正则）：

  * docstring、字典键、f-string 片段、百分号格式模板、logger 调用
    —— 这些不是"界面上一句独立的话"，不动；
  * 普通中文字符串常量 —— 包成 tr("原文")；
  * 带中文的 f-string —— 改写成 trf("原文{0}原文{1}", 参数…)，
    模板当键、参数按序填回，语序不同的语言照样正确。

两种用法：

    python tools/i18n_extract.py           # 只报告：哪些中文文案还没包
    python tools/i18n_extract.py --fix     # 直接包上（并补 import）

报告模式可以直接接进 CI：新加中文文案忘了包，CI 会红。

注意：ast 的 col_offset 是**字节**偏移（UTF-8），不是字符偏移——
按字符切会切错中文串，所以这里全程用字节切片。
"""
from __future__ import annotations

import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "jalur")

LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}
TARGET_DIRS = ("pages",)
TARGET_FILES = ("app.py", "widgets.py", "theme.py")


def _is_chinese(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _mark_docstrings(tree: ast.AST) -> set:
    marked = set()

    def walk_body(body):
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            if isinstance(body[0].value.value, str):
                marked.add(id(body[0].value))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            walk_body(node.body)
    return marked


class Collector(ast.NodeVisitor):
    def __init__(self):
        self.plain = []        # [(node, value)]
        self.dict_keys = set()
        self.in_joined = set()
        self.percent_fmt = set()
        self.log_calls = set()

    def visit_JoinedStr(self, node):
        for child in ast.walk(node):
            self.in_joined.add(id(child))
        self.generic_visit(node)

    def visit_Dict(self, node):
        for key in node.keys:
            if key is not None:
                self.dict_keys.add(id(key))
        self.generic_visit(node)

    def visit_BinOp(self, node):
        if isinstance(node.op, ast.Mod):
            self.percent_fmt.add(id(node.left))
        self.generic_visit(node)

    def visit_Call(self, node):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in LOG_METHODS:
            for arg in node.args:
                for child in ast.walk(arg):
                    self.log_calls.add(id(child))
        elif isinstance(func, ast.Name) and func.id in ("tr", "trf"):
            # 已经包在翻译函数里的文案不算"漏网"——
            # 否则报告模式会把全量译文自己报成未包（假阳性）。
            for arg in node.args:
                for child in ast.walk(arg):
                    self.log_calls.add(id(child))
        self.generic_visit(node)

    def visit_Constant(self, node):
        if not isinstance(node.value, str) or not _is_chinese(node.value):
            return
        if id(node) in self.dict_keys or id(node) in self.in_joined:
            return
        if id(node) in self.percent_fmt or id(node) in self.log_calls:
            return
        if "%" in node.value:
            return          # 百分号格式模板：语序会变，交给人处理
        self.plain.append((node, node.value))


def _collect_fstrings(tree: ast.AST, source: str) -> list:
    """收集带中文的 f-string（带转换符或格式说明的先放过，交给人处理）。"""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        template = ""
        args = []
        ok = True
        index = 0
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                template += part.value.replace("{", "{{").replace("}", "}}")
            elif isinstance(part, ast.FormattedValue):
                if part.conversion not in (-1, None) or part.format_spec is not None:
                    ok = False
                    break
                segment = ast.get_source_segment(source, part.value)
                if segment is None:
                    ok = False
                    break
                template += "{" + str(index) + "}"
                args.append(segment)
                index += 1
        if ok and _is_chinese(template) and args:
            out.append((node, template, args))
    return out


def _warn_fstrings_with_chinese_in_args(tree: ast.AST, source: str) -> list:
    """警告：f-string 的模板无中文，但表达式参数里有中文字符串字面量。

    这类 f-string 无法自动包成 tr()/trf()（中文在表达式里，不在模板里），
    需要人工重构成先翻译再拼接的形式。例如::

        # 现状（工具报警告）
        toast(self.app, f"{action} {'完成' if ok else '失败'}：{state}")

        # 应改成
        status = tr("完成") if ok else tr("失败")
        toast(self.app, trf("{0} {1}：{2}", action, status, state))
    """
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        template = ""
        has_chinese_in_args = False
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                template += part.value
            elif isinstance(part, ast.FormattedValue):
                # 检查表达式里是否有中文字符串字面量
                for sub in ast.walk(part.value):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        if _is_chinese(sub.value):
                            has_chinese_in_args = True
                            break
                if has_chinese_in_args:
                    break
        if has_chinese_in_args and not _is_chinese(template):
            out.append((node.lineno, template))
    return out


def _ensure_import(text: str) -> str:
    if "from jalur.i18n import" in text:
        return text
    statement = "from jalur.i18n import tr, trf"
    anchor = "from __future__ import annotations"
    if anchor in text:
        idx = text.index(anchor) + len(anchor)
        return text[:idx] + "\n" + statement + text[idx:]
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.startswith("import ") or line.startswith("from "):
            lines.insert(i, statement + "\n")
            return "".join(lines)
    return statement + "\n" + text


def _quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _byte_offsets(data: bytes) -> list:
    offsets = []
    pos = 0
    for line in data.splitlines(keepends=True):
        offsets.append(pos)
        pos += len(line)
    return offsets


_KNOWN = None


def _known_keys() -> set:
    """已知"有译文"的键（含 tr() 包住的与模块级数据的）。"""
    global _KNOWN
    if _KNOWN is None:
        try:
            from i18n_keys import collect_keys
            _KNOWN = collect_keys()
        except Exception:
            _KNOWN = set()
    return _KNOWN


def process(path: str, fix: bool) -> list:
    with open(path, "rb") as f:
        data = f.read()
    source = data.decode("utf-8")
    tree = ast.parse(source, filename=path)
    docstrings = _mark_docstrings(tree)
    collector = Collector()
    collector.visit(tree)
    plain = [(n, v) for n, v in collector.plain if id(n) not in docstrings]
    fstrings = _collect_fstrings(tree, source)

    # 模块级数据（皮肤表 / 页面注册表 / 引导步骤…）是**渲染时**翻译的，
    # 不能包成 tr()——模块级求值会把语言冻结在 import 那一刻。
    # 这些串已在 i18n_keys 的键集里（说明有译文），所以这里放过。
    known = _known_keys()
    plain = [(n, v) for n, v in plain if v not in known]
    fstrings = [(n, t, a) for n, t, a in fstrings if t not in known]

    # 警告：f-string 模板无中文但表达式参数里有中文字面量（无法自动修复）
    warnings = _warn_fstrings_with_chinese_in_args(tree, source)
    if warnings and not fix:
        for lineno, template in warnings:
            # Windows 控制台可能是 GBK，用 buffer.write + errors='ignore' 避免崩溃
            msg = "  %s:%d [WARN] f-string has Chinese in expression, needs manual refactor: %s\n" % \
                  (os.path.relpath(path, ROOT), lineno, template[:60])
            try:
                sys.stdout.write(msg)
            except UnicodeEncodeError:
                sys.stdout.buffer.write(msg.encode('utf-8', errors='ignore'))

    if not fix:
        return [v for _n, v in plain] + [t for _n, t, _a in fstrings]

    edits = []
    for node, value in plain:
        edits.append((node.lineno, node.col_offset, node.end_lineno, node.end_col_offset,
                      "tr(" + _quote(value) + ")"))
    for node, template, args in fstrings:
        call = "trf(" + _quote(template)
        for arg in args:
            call += ", " + arg
        call += ")"
        edits.append((node.lineno, node.col_offset, node.end_lineno, node.end_col_offset, call))

    offsets = _byte_offsets(data)
    # 从后往前替换，避免位移错乱
    for lineno, col, end_lineno, end_col, replacement in sorted(edits, reverse=True):
        start = offsets[lineno - 1] + col
        end = offsets[end_lineno - 1] + end_col
        data = data[:start] + replacement.encode("utf-8") + data[end:]
    text = _ensure_import(data.decode("utf-8"))
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))
    return [v for _n, v in plain] + [t for _n, t, _a in fstrings]


def _iter_files():
    for name in sorted(os.listdir(SRC)):
        full = os.path.join(SRC, name)
        if name in TARGET_FILES and os.path.isfile(full):
            yield full
    for folder in TARGET_DIRS:
        base = os.path.join(SRC, folder)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if name.endswith(".py"):
                yield os.path.join(base, name)


def main(argv: list) -> int:
    fix = "--fix" in argv
    total = 0
    for path in _iter_files():
        try:
            found = process(path, fix)
        except SyntaxError as exc:
            print("跳过（语法错误）：%s：%s" % (path, exc))
            continue
        if found:
            total += len(found)
            print("%s %d 条%s" % (os.path.relpath(path, ROOT), len(found),
                                  "（已包）" if fix else "（未包）"))
    if fix:
        print("\n已包上 %d 条文案。" % total)
        return 0
    if total:
        print("\n共 %d 条中文文案还没包——跑 python tools/i18n_extract.py --fix" % total)
        return 1
    print("所有中文文案都已包。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
