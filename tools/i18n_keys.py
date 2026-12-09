"""i18n_keys.py — 收集"界面上真正会出现的文案键"。

只扫 tr()/trf() 的第一个实参是不够的：有些文案放在模块级数据里
（皮肤表、事件级别、拓扑设备类型、引导步骤、页面与分组名），
它们在**渲染时**才翻译，得单独收进来，否则会漏译。

供 tools/i18n_check.py 与译稿生成使用。
"""
from __future__ import annotations

import ast
import os

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "src", "jalur")

# 模块级数据 -> 所在文件与变量名
MODULE_DATA = {
    "theme.py": ("SKINS", "PRIMARY_HUES"),
    "pages/events.py": ("SEVERITY_TEXT",),
    "pages/topology.py": ("KIND_LABEL",),
    "pages/help.py": ("STEPS", "SHORTCUTS"),
    "pages/__init__.py": ("PAGE_REGISTRY", "NAV_GROUPS"),
}

UI_FILES = ("app.py", "widgets.py", "theme.py")


def _ui_files():
    files = [os.path.join(SRC, name) for name in UI_FILES]
    pages = os.path.join(SRC, "pages")
    if os.path.isdir(pages):
        for name in sorted(os.listdir(pages)):
            if name.endswith(".py"):
                files.append(os.path.join(pages, name))
    return [f for f in files if os.path.isfile(f)]


def _module_values(path: str, names) -> list:
    """取模块级数据：(变量名, 赋值节点) 列表。

    SKINS: dict = {...} 是 AnnAssign，PAGE_REGISTRY 也可能带注解——
    两种都要收，否则模块级文案（皮肤名、页面名）会整批漏译。
    """
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    out.append((target.id, node.value))
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in names:
                out.append((node.target.id, node.value))
    return out


def _strings_in(node) -> list:
    """把一个数据结构里的字符串常量收出来（不收字典键）。"""
    out = []
    if isinstance(node, ast.Dict):
        for value in node.values:
            out.extend(_strings_in(value))
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for item in node.elts:
            out.extend(_strings_in(item))
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        out.append(node.value)
    return out


def collect_keys(src: str = SRC) -> set:
    """全部待译键（不含十六进制颜色这类非文案）。"""
    import re
    keys = set()

    for path in _ui_files():
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in ("tr", "trf") and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    keys.add(first.value)

    for rel, names in MODULE_DATA.items():
        path = os.path.join(src, rel.replace("/", os.sep))
        if not os.path.isfile(path):
            continue
        for var_name, value in _module_values(path, names):
            if rel == "pages/__init__.py":
                # 页面注册表：只取"显示名"，图标 key 与类名不是文案
                if isinstance(value, ast.Dict):
                    for entry in value.values:
                        if isinstance(entry, ast.Tuple) and entry.elts:
                            first = entry.elts[0]
                            if isinstance(first, ast.Constant):
                                keys.add(first.value)
                elif isinstance(value, (ast.List, ast.Tuple)):
                    for group in value.elts:
                        if not isinstance(group, ast.Tuple):
                            continue
                        for part in group.elts:
                            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                                keys.add(part.value)
                            elif isinstance(part, (ast.List, ast.Tuple)):
                                for item in part.elts:
                                    # 导航项是 (key, 显示名, 图标 key) —— 取显示名
                                    if isinstance(item, ast.Tuple) and len(item.elts) > 1:
                                        label = item.elts[1]
                                        if isinstance(label, ast.Constant):
                                            keys.add(label.value)
                continue
            keys.update(_strings_in(value))
            if rel == "theme.py" and var_name == "PRIMARY_HUES" and isinstance(value, ast.Dict):
                # 强调色名：蓝/绿/紫/… 界面里显示成"蓝色"
                # 只对 PRIMARY_HUES 生效；SKINS 的键是皮肤 id（glacier/sea/…），
                # 拼"色"会造出永远不显示的假键。
                for k in value.keys:
                    if isinstance(k, ast.Constant) and isinstance(k.value, str):
                        keys.add(k.value + "色")

    hexlike = re.compile(r"^#[0-9A-Fa-f]{3,8}$")
    return {k for k in keys if k.strip() and not hexlike.match(k.strip())}


if __name__ == "__main__":
    import json
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "i18n_keys.json"
    keys = sorted(collect_keys())
    with open(out, "w", encoding="utf-8") as f:
        json.dump(keys, f, ensure_ascii=False, indent=1)
    print("键数量:", len(keys), "->", out)
