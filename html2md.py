"""Converte a nota técnica (HTML) em Markdown, para os dois não divergirem."""
import re
import sys
from html.parser import HTMLParser
from html import unescape

SKIP = {"style", "script", "head", "video", "source"}
INLINE_OPEN = {"strong": "**", "b": "**", "em": "*", "i": "*", "code": "`"}


class Node:
    def __init__(self, tag, attrs=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.kids = []

    def cls(self):
        return self.attrs.get("class", "")


class Build(HTMLParser):
    VOID = {"br", "hr", "img", "meta", "link", "input"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if self.skip_depth:
            if tag not in self.VOID:
                self.skip_depth += 1
            return
        if tag in SKIP:
            self.skip_depth = 1
            return
        node = Node(tag, attrs)
        self.stack[-1].kids.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if self.skip_depth:
            self.skip_depth -= 1
            return
        if tag in self.VOID:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.skip_depth:
            return
        self.stack[-1].kids.append(data)


def inline(node):
    """Texto de um nó, com marcação inline."""
    out = []
    for kid in node.kids if isinstance(node, Node) else []:
        if isinstance(kid, str):
            out.append(kid)
        elif kid.tag == "br":
            out.append("<br>")
        elif kid.tag == "a":
            href = kid.attrs.get("href", "")
            txt = inline(kid).strip()
            out.append(txt if href.startswith("#") else "[%s](%s)" % (txt, href))
        elif kid.tag in INLINE_OPEN:
            mark = INLINE_OPEN[kid.tag]
            txt = inline(kid).strip()
            out.append("%s%s%s" % (mark, txt, mark) if txt else "")
        elif kid.tag == "span":
            txt = inline(kid).strip()
            klass = kid.cls()
            if not txt:
                continue
            if "pend" in klass:
                out.append("*%s*" % txt)
            elif "grp" in klass:
                out.append("**%s** — " % txt)
            elif "when" in klass:
                out.append(" (%s)" % txt)
            elif "tag" in klass:
                out.append("**%s** " % txt)
            else:
                out.append(txt)
        else:
            out.append(inline(kid))
    return "".join(out)


def clean(text):
    return re.sub(r"\s+", " ", unescape(text)).strip()


def cell(node):
    return clean(inline(node)).replace("|", "\\|")


def rows(table, name):
    found = []
    for kid in table.kids:
        if not isinstance(kid, Node):
            continue
        if kid.tag == name:
            found.append(kid)
        elif kid.tag in ("thead", "tbody"):
            found.extend(k for k in kid.kids if isinstance(k, Node) and k.tag == name)
    return found


def render_table(table):
    head, body = [], []
    for tr in rows(table, "tr"):
        cells = [cell(c) for c in tr.kids if isinstance(c, Node) and c.tag in ("th", "td")]
        if not cells:
            continue
        (head if any(c.tag == "th" for c in tr.kids if isinstance(c, Node)) else body).append(cells)
    if not head and not body:
        return []
    width = max(len(r) for r in head + body)
    head = head or [[""] * width]
    out = ["| " + " | ".join(head[0] + [""] * (width - len(head[0]))) + " |",
           "|" + "---|" * width]
    for r in body:
        out.append("| " + " | ".join(r + [""] * (width - len(r))) + " |")
    return out


def render_list(node, ordered, indent=0):
    out = []
    n = 0
    for li in node.kids:
        if not isinstance(li, Node) or li.tag != "li":
            continue
        n += 1
        own = Node("li")
        own.kids = [k for k in li.kids if not (isinstance(k, Node) and k.tag in ("ul", "ol"))]
        text = clean(inline(own))
        if "check" in node.cls():
            bullet = "- [ ] "
        elif ordered:
            bullet = "%d. " % n
        else:
            bullet = "- "
        out.append(" " * indent + bullet + text)
        for sub in li.kids:
            if isinstance(sub, Node) and sub.tag in ("ul", "ol"):
                out.extend(render_list(sub, sub.tag == "ol", indent + 2))
    return out


def walk(node, out):
    for kid in node.kids:
        if isinstance(kid, str):
            continue
        tag, klass = kid.tag, kid.cls()
        if tag == "h1":
            out += ["# " + clean(inline(kid)), ""]
        elif tag == "h2":
            out.append("@@H2@@" + clean(inline(kid)))
        elif tag == "h3":
            out += ["### " + clean(inline(kid)), ""]
        elif tag == "p":
            text = clean(inline(kid))
            if not text:
                continue
            if klass == "meta":
                out += ["*%s*" % text, "", "---", ""]
            elif klass == "h2sub":
                num = out.pop().replace("@@H2@@", "").strip()
                out += ["## %s — %s" % (num, text), ""]
            else:
                out += [text, ""]
        elif tag in ("ul", "ol"):
            out += render_list(kid, tag == "ol") + [""]
        elif tag == "table":
            out += render_table(kid) + [""]
        elif tag == "details":
            summary = next((k for k in kid.kids if isinstance(k, Node) and k.tag == "summary"), None)
            if summary:
                out += ["#### " + clean(inline(summary)), ""]
            body = Node("x")
            body.kids = [k for k in kid.kids if not (isinstance(k, Node) and k.tag == "summary")]
            walk(body, out)
        elif tag == "figcaption":
            out += ["*%s*" % clean(inline(kid)), ""]
        elif tag == "footer":
            out += ["---", "", clean(inline(kid)), ""]
        elif tag == "hr":
            out += ["---", ""]
        elif tag in ("div", "section", "main", "body", "html", "figure", "header"):
            walk(kid, out)


def main(src, dst):
    with open(src, encoding="utf-8") as fh:
        parser = Build()
        parser.feed(fh.read())
    out = []
    walk(parser.root, out)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    with open(dst, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print("escrito:", dst, len(text), "bytes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
