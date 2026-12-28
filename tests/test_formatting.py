from html.parser import HTMLParser

from formatting import LIMIT, RLM, to_document, to_messages, visible_len


class Balanced(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []

    def handle_starttag(self, tag, attrs):
        self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack.pop() == tag


def check(messages):
    for m in messages:
        p = Balanced()
        p.feed(m)
        assert not p.stack and 0 < visible_len(m) <= 4096


def test_persian_is_rtl_and_code_is_not():
    out = to_messages("# عنوان\n- Run کن `npm test` را\n```bash\necho سلام <x>\n```\nEnglish only")[0]
    lines = out.split("\n")
    assert lines[0] == f"{RLM}<b>عنوان</b>"
    assert lines[1].startswith(f"{RLM}• Run")
    assert '<pre><code class="language-bash">echo سلام &lt;x&gt;</code></pre>' in out
    assert lines[-1] == "English only"


def test_table():
    out = to_messages("| نام | مقدار |\n|---|---|\n| الف | ۱ |\nبعد")[0]
    assert "<b>الف</b>" in out and "مقدار: ۱" in out and "|" not in out and "بعد" in out


def test_long_and_nasty_input_stays_valid():
    check(to_messages("سلام **دنیا** <b> & `a<b`\n" * 800))
    check(to_messages("```python\n" + "x < 1 && '😀'\n" * 2000))
    check(to_messages("😀" * 9000))
    check(to_messages("**a `b** c` [x](http://a.b/\"q) ~~~ ** | - |\n***\n"))
    assert to_messages("  \n") == []
    assert LIMIT < 4096


def test_document_escapes():
    doc = to_document("<t>", [("من", "<script>alert(1)</script>")]).decode()
    assert "<script>" not in doc and 'dir="rtl"' in doc
