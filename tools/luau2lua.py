"""luau2lua.py — minimal Luau -> Lua 5.4 conversion for running world-gen modules offline with lupa.

Handles what the WorldGen modules use: type declarations (also multi-line), type annotations on parameters, locals
and return values (nested table types too), '::' casts, compound assignment (+= -= *= /=), generalized iteration
(`for k, v in t do` -> pairs), if-expressions (-> immediately invoked functions). `continue` -> goto (see _continues)
(cut functions that use it before converting). Not a general Luau compiler: verify the output loads.
"""
import re


def _strip_params(params):
    out, depth, cur = [], 0, ""
    for ch in params:
        if ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    names = []
    for p in out:
        p = p.strip()
        names.append(p.split(":")[0].strip() if ":" in p else p)
    return ", ".join(names)


def _function_line(line):
    m = re.search(r"\bfunction\b[^(]*\(", line)
    if not m:
        return line
    start = m.end()
    depth, j = 1, start
    while j < len(line) and depth:
        if line[j] in "({[":
            depth += 1
        elif line[j] in ")}]":
            depth -= 1
        j += 1
    if depth:
        return line  # multi-line parameter list: leave (not used by WorldGen)
    params = line[start:j - 1]
    rest = line[j:]
    rest = re.sub(r"^\s*:\s*[^=]*$", "", rest)  # return type to end of line
    return line[:start] + _strip_params(params) + ")" + rest


def _local_type(line):
    # local name: Type = value   /   local name: Type
    m = re.match(r"^(\s*local\s+)(\w+)\s*:\s*(.+)$", line)
    if not m or "function" in line:
        return line
    rest = m.group(3)
    depth = 0
    for i, ch in enumerate(rest):
        if ch in "({[<":
            depth += 1
        elif ch in ")}]>":
            depth -= 1
        elif ch == "=" and depth == 0:
            return m.group(1) + m.group(2) + " " + rest[i:]
    return m.group(1) + m.group(2)


def _if_expressions(t):
    i, res = 0, []
    while True:
        m = re.search(r"(=\s*|\(\s*|,\s*|return\s+|\{\s*)if ", t[i:])
        if not m:
            res.append(t[i:])
            break
        start = i + m.end() - 3
        res.append(t[i:start])
        j, depth = start, 0
        while j < len(t):
            c = t[j]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif c == "," and depth == 0:
                break
            elif c == "\n" or t.startswith("--", j):
                break  # end of line or a trailing comment ends the expression
            j += 1
        expr = t[start:j].strip()
        parts = re.split(r"\b(then|elseif|else)\b", expr[3:])
        body = "if " + parts[0].strip() + " then return " + parts[2].strip()
        k = 3
        while k < len(parts):
            if parts[k] == "elseif":
                body += " elseif " + parts[k + 1].strip() + " then return " + parts[k + 3].strip()
                k += 4
            else:
                body += " else return " + parts[k + 1].strip()
                k += 2
        res.append("(function() " + body + " end end)()")
        i = j
    return "".join(res)


def _table_iter(expr):
    """Generalized iteration `for k, v in <table expr> do`: a table expression (name, field, index, `f()` or
    `f().Field`) gets pairs(); iterator calls (`pairs(t)`, `string.gmatch(s, p)`, `next, t`) are left alone."""
    depth = 0
    for ch in expr:
        depth += ch in "([{"
        depth -= ch in ")]}"
        if ch == "," and depth == 0:
            return None
    if expr.startswith(("pairs(", "ipairs(", "next")):
        return None
    if not expr.endswith(")") or expr.endswith("()"):
        return "pairs"
    return "__iter"   # f(args): a table (generalized iteration) or an iterator function -> decided at run time


ITER_PRELUDE = ("local __iter = function(f, s, c) if type(f) == 'table' and not (getmetatable(f) or {}).__call "
                "then return pairs(f) end return f, s, c end ")


def convert(src):
    lines, out, skipping, depth = src.split("\n"), [], False, 0
    uses_iter = False
    for line in lines:
        if skipping:
            depth += line.count("{") - line.count("}")
            if depth <= 0:
                skipping = False
            continue
        if re.match(r"\s*(export\s+)?type \w+", line):
            depth = line.count("{") - line.count("}")
            skipping = depth > 0
            continue
        line = re.sub(r"\s*::\s*(\{[^{}]*\}\??|[\w\.\?]+(\s*\{[^}]*\})?)", "", line)  # ':: T', ':: { T }'
        line = _function_line(line)
        line = _local_type(line)
        m = re.match(r"^(\s*)([\w\.\[\]\"]+)\s*([+\-*/])=\s*(.+)$", line)
        if m:
            rhs, comment = m.group(4), ""
            c = re.search(r"\s--(?![\[=]*\[).*$", rhs)  # trailing line comment stays outside the parentheses
            if c and rhs.count('"', 0, c.start()) % 2 == 0:
                rhs, comment = rhs[:c.start()], " " + rhs[c.start():].strip()
            line = f"{m.group(1)}{m.group(2)} = {m.group(2)} {m.group(3)} ({rhs}){comment}"
        m = re.match(r"(\s*for [\w, ]+ in )(.+?)( do\b.*)$", line)
        if m:
            kind = _table_iter(m.group(2).strip())
            if kind:
                line = m.group(1) + kind + "(" + m.group(2).strip() + ")" + m.group(3)
                uses_iter = uses_iter or kind == "__iter"
        out.append(line)
    text = _continues(_if_expressions("\n".join(out)))
    if uses_iter:   # same line as the first line: line numbers stay the same
        text = ITER_PRELUDE + text
    return text


_TOK = re.compile(r'--\[(=*)\[.*?\]\1\]|--[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|\[(=*)\[.*?\]\2\]|[A-Za-z_]\w*', re.S)


def _continues(text):
    """Luau `continue` -> `goto __continue_N` + `::__continue_N::` just before the loop's closing `end`
    (Lua 5.4: a label at the end of a block may follow local declarations). Block tracking on real tokens
    (strings and comments skipped). `continue` inside repeat..until is not supported (raises)."""
    if not re.search(r"\bcontinue\b", text):
        return text
    stack, edits, n = [], [], 0      # stack items: [kind, label or None]; edits: (pos, old_len, new_text)
    prev_loop_kw = False
    for m in _TOK.finditer(text):
        w = m.group(0)
        if w.startswith("--") or w[0] in "\"'[":
            continue
        if w in ("for", "while"):
            prev_loop_kw = True
        elif w == "do":
            stack.append(["loop" if prev_loop_kw else "do", None])
            prev_loop_kw = False
        elif w in ("function", "if"):
            stack.append([w, None])
        elif w == "repeat":
            stack.append(["repeat", None])
        elif w in ("end", "until"):
            item = stack.pop()
            if item[1]:
                edits.append((m.start(), 0, "::" + item[1] + ":: "))
        elif w == "continue":
            for item in reversed(stack):
                if item[0] == "loop":
                    if not item[1]:
                        n += 1
                        item[1] = "__continue_%d" % n
                    edits.append((m.start(), len(w), "goto " + item[1]))
                    break
                if item[0] in ("function", "repeat"):
                    raise ValueError("continue outside a for/while loop")
    for pos, ln, new in sorted(edits, reverse=True):
        text = text[:pos] + new + text[pos + ln:]
    return text
