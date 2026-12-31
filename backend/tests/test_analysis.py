"""File analysis: every check has a case that triggers it and one that does not."""

import json
import time

import pytest

from backend import config
from backend.analysis.code_checks import CHECKS, decode, read_address
from backend.analysis.files import analyse_files, compare_files, list_abilities
from backend.analysis.websites import covers, is_all_websites
from backend.integrity.errors import RejectedUpload
from backend.models import Category, ExtractedExtension, FileRole, Section
from backend.tests.zips import MANIFEST, SAMPLES


@pytest.fixture
def analyse(tmp_path):
    """Analyse an extension made of a few manifest fields and files."""
    count = 0

    def run(files=None, **fields):
        nonlocal count
        count += 1
        root = tmp_path / str(count)
        root.mkdir()
        (root / "manifest.json").write_text(json.dumps(MANIFEST | fields))
        for name, content in (files or {}).items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = content if isinstance(content, bytes) else content.encode()
            path.write_bytes(data)
        return analyse_files(ExtractedExtension(FileRole.SINGLE, root, 1, 1))

    return run


@pytest.fixture
def first_install(analyse):
    return lambda *args, **fields: list_abilities(analyse(*args, **fields))


def sample(name):
    return analyse_files(ExtractedExtension(FileRole.SINGLE, SAMPLES / name, 1, 1))


def of(findings, category):
    return [f.evidence for f in findings if f.category is category]


def pairs(findings):
    return {(f.category, f.evidence) for f in findings}


# The project's own samples


def test_notes_update_has_exactly_three_findings():
    findings = compare_files(sample("notes-v1"), sample("notes-v2"))
    assert [(f.category, f.evidence, f.file_path) for f in findings] == [
        (Category.SENSITIVE_PERMISSION, "cookies", "manifest.json"),
        (Category.ALL_WEBSITES, "<all_urls> (in host_permissions)", "manifest.json"),
        (Category.HARDCODED_SERVER, "localhost:5002", "background.js"),
    ]
    assert all(f.section is Section.CAN_DO for f in findings)


def test_unchanged_version_has_no_findings():
    assert compare_files(sample("notes-v2"), sample("notes-v2")) == ()


def test_notes_first_install():
    assert pairs(list_abilities(sample("notes-v1"))) == {
        (Category.OTHER_PERMISSION, "storage")
    }
    assert pairs(list_abilities(sample("notes-v2"))) == {
        (Category.SENSITIVE_PERMISSION, "cookies"),
        (Category.ALL_WEBSITES, "<all_urls> (in host_permissions)"),
        (Category.OTHER_PERMISSION, "storage"),
        (Category.WEBSITE_ACCESS, "http://localhost:5001/* (in content_scripts)"),
        (Category.UNUSUAL_PERMISSION, "cookies"),
        (Category.UNUSUAL_PERMISSION, "access to all websites"),
        (Category.HARDCODED_SERVER, "localhost:5002"),
    }


# All websites


@pytest.mark.parametrize(
    "pattern",
    ["<all_urls>", "*://*/*", "https://*/*", "http://*/*", "https://*/login",
     "*://*/?*", "https://*:443/*", "HTTPS://*/*"],
)  # fmt: skip
def test_all_websites(pattern, first_install):
    assert is_all_websites(pattern)
    for fields in (
        {"host_permissions": [pattern]},
        {"content_scripts": [{"matches": [pattern], "js": ["a.js"]}]},
    ):
        assert len(of(first_install(**fields), Category.ALL_WEBSITES)) == 1


@pytest.mark.parametrize(
    "pattern",
    ["https://*.com/*", "https://*.example.com/*", "https://example.com/*",
     "file:///*", "*", "https://example.com/://*/"],
)  # fmt: skip
def test_not_all_websites(pattern, first_install):
    assert not is_all_websites(pattern)
    findings = first_install(host_permissions=[pattern])
    assert not of(findings, Category.ALL_WEBSITES)
    assert len(of(findings, Category.WEBSITE_ACCESS)) == 1


def test_covers():
    assert covers("*://*/*", "https://a.com/*")
    assert covers("<all_urls>", "*://*/*")
    assert not covers("http://*/*", "https://a.com/*")
    assert not covers("https://*/login", "https://a.com/*")
    assert not covers("http://*/*", "*://*/*")


def test_wider_all_websites_access_is_reported_but_not_scored_again(analyse):
    old, new = (analyse(host_permissions=[f"{s}://*/*"]) for s in ("http", "*"))
    findings = compare_files(old, new)
    assert [f.category for f in findings] == [Category.WEBSITE_ACCESS]
    assert "wider access" in findings[0].title
    assert compare_files(new, old) == ()


def test_website_pattern_in_permissions_is_not_called_access(first_install):
    findings = first_install(permissions=["<all_urls>"])
    assert [f.category for f in findings] == [Category.OTHER_PERMISSION]
    assert "Chrome ignores" in findings[0].title


# Optional access


def test_optional_access_is_reported_but_not_scored(analyse):
    asks = analyse(
        optional_permissions=["cookies"], optional_host_permissions=["<all_urls>"]
    )
    assert {f.category for f in list_abilities(asks)} == {Category.OPTIONAL_ACCESS}

    has = analyse(permissions=["cookies"], host_permissions=["<all_urls>"])
    assert [f.category for f in compare_files(asks, has)] == [
        Category.SENSITIVE_PERMISSION,
        Category.ALL_WEBSITES,
    ]
    assert compare_files(has, asks) == ()


# Stated purpose


def test_unmentioned_access_is_a_warning(first_install):
    findings = first_install(permissions=["history", "storage"])
    assert of(findings, Category.UNUSUAL_PERMISSION) == ["history"]


def test_a_purpose_word_only_removes_the_extra_warning(first_install):
    plain = first_install(permissions=["history"])
    keyword = first_install(permissions=["history"], description="Search your history")
    assert pairs(plain) - pairs(keyword) == {(Category.UNUSUAL_PERMISSION, "history")}
    assert pairs(keyword) == {(Category.SENSITIVE_PERMISSION, "history")}
    shown = " ".join(f"{f.title} {f.evidence}" for f in keyword).lower()
    assert "safe" not in shown and "explain" not in shown


def test_short_purpose_words_match_whole_words_only(first_install):
    fields = {"permissions": ["webRequest"]}
    for text, warnings in (("Adds a note", 1), ("Hides ads", 0)):
        findings = first_install(description=text, **fields)
        assert len(of(findings, Category.UNUSUAL_PERMISSION)) == warnings


def test_translated_description_is_read(first_install):
    message = json.dumps({"About": {"message": "Search your history"}})
    fields = {
        "permissions": ["history"],
        "description": "__MSG_about__",
        "default_locale": "en",
    }
    found = first_install({"_locales/en/messages.json": message}, **fields)
    assert not of(found, Category.UNUSUAL_PERMISSION)
    fields["default_locale"] = "../en"
    assert of(first_install(**fields), Category.UNUSUAL_PERMISSION) == ["history"]


# Manifest


@pytest.mark.parametrize(
    "fields",
    [
        {"permissions": "cookies"},
        {"permissions": [{"a": 1}]},
        {"host_permissions": None},
        {"content_scripts": {}},
        {"content_scripts": [{"js": ["a.js"]}]},
        {"content_scripts": [{"matches": "<all_urls>"}]},
        {"description": 5},
    ],
)
def test_malformed_manifest_is_never_read_as_harmless(analyse, fields):
    with pytest.raises(RejectedUpload, match="manifest.json"):
        analyse(**fields)


# Code


@pytest.mark.parametrize(
    ("category", "code"),
    [
        (Category.DYNAMIC_CODE, "eval(text)"),
        (Category.DYNAMIC_CODE, "(0, eval)(text)"),
        (Category.DYNAMIC_CODE, "new Function('a', text)"),
        (Category.OBFUSCATED_CODE, "var _0x3fa2c1 = _0x11b2;" * 20),
        (Category.OBFUSCATED_CODE, r'"\x68\x74\x74\x70"' * 20),
        (Category.OBFUSCATED_CODE, "[]+[]" * 100),
        (Category.REMOTE_CODE, 'importScripts("https://a.example/x.js")'),
        (Category.REMOTE_CODE, 'import x from "https://a.example/x.js"'),
        (Category.REMOTE_CODE, "await import(`https://a.example/x.js`)"),
        (Category.REMOTE_CODE, "script.src = 'https://a.example/x.js'"),
        (Category.REMOTE_CODE, '<script defer src="//a.example/x.js"></script>'),
        (Category.HARDCODED_SERVER, 'fetch("https://a.example/x")'),
        (Category.HARDCODED_SERVER, r'{"u": "wss:\/\/a.example:9000\/x"}'),
        (Category.DELAYED_ACTIVATION, "chrome.alarms.create('x', {})"),
        (Category.DELAYED_ACTIVATION, "setTimeout(() => { f(1); }, 24 * 60 * 60 * 1000)"),
        (Category.DELAYED_ACTIVATION, "setTimeout(run, 864e5)"),
        (Category.DELAYED_ACTIVATION, "if (Date.now() > 1798761600000) run()"),
        (Category.DELAYED_ACTIVATION, 'if (new Date() >= new Date("2027-01-01")) run()'),
    ],
)
def test_risky_code_is_found(first_install, category, code):
    findings = first_install({"src/a.js": f"// one\n{code}\n"})
    match = next(f for f in findings if f.category is category)
    assert match.file_path == "src/a.js"
    if category is not Category.HARDCODED_SERVER:
        assert match.evidence.startswith("Line 2: ")


@pytest.mark.parametrize(
    "code",
    [
        "medieval(text); evaluate(x); my_eval(x)",
        "function Function2() {} // new Functions",
        "function a(b,c){return b+c}var d=a(1,2);" * 200,  # ordinary minified code
        r'"\u2014\u00e9\n\t\x00"' * 50,
        'import x from "./x.js"; importScripts("y.js"); image.src = "a.png"',
        '<script src="popup.js"></script>',
        "setTimeout(run, 500); setInterval(run, 60 * 1000)",
        "setTimeout(run, 100); f(1, 99999999)",
        "const age = Date.now() - saved; if (Date.now() > expires) refresh()",
        'e.createElementNS("http://www.w3.org/2000/svg", "svg")',
        "fetch(`https://${host}/x`)",
        "// see localhost:5001",
    ],
)
def test_ordinary_code_is_not_reported(first_install, code):
    assert first_install({"a.js": code}) == ()


@pytest.mark.parametrize(
    ("written", "address"),
    [
        (("https", "Example.COM"), "example.com:443"),
        (("ws", "a.example:81"), "a.example:81"),
        (("http", "user:secret@a.example"), "a.example:80"),
        (("https", "${name}.a.example"), "*.a.example:443"),
        (("http", "[::1]:5002"), "[::1]:5002"),
        (("https", "%61.example"), "a.example:443"),
        (("https", "${host}"), None),
    ],
)
def test_server_address(written, address):
    assert read_address(*written) == address


@pytest.mark.parametrize(
    "content",
    ["eval(x)".encode("utf-16"), "eval(x)".encode("utf-16-le"),
     b"\xef\xbb\xbfeval(x)", b"/*" + b"\0" * 5000 + b"*/eval(x)", b"\xff eval(x)"],
)  # fmt: skip
def test_encoding_cannot_hide_code(content, first_install):
    assert "eval(x)" in decode(content)
    assert of(first_install({"a.js": content}), Category.DYNAMIC_CODE)


def test_file_name_cannot_hide_code(first_install):
    code = b"\1" * 50 + b";eval(x)"
    fields = {"content_scripts": [{"matches": ["https://a.example/*"], "js": ["a.png"]}]}
    assert of(first_install({"a.png": code}, **fields), Category.DYNAMIC_CODE)
    assert of(first_install({"code.dat": code}), Category.DYNAMIC_CODE)
    assert first_install({"photo.png": code}) == ()  # a picture nothing runs


def test_only_new_code_is_reported_in_an_update(analyse):
    old = analyse({"a.js": 'eval(a); fetch("https://a.example")'})
    moved = analyse({"b.js": '\n\neval(a); fetch("https://a.example")'})
    assert compare_files(old, moved) == ()

    more = analyse({"a.js": 'eval(a); fetch("https://a.example")\nnew Function(b)()'})
    findings = compare_files(old, more)
    assert [f.category for f in findings] == [Category.DYNAMIC_CODE]
    assert findings[0].evidence == "Line 2: new Function(b)()"


def test_an_address_in_the_files_is_never_called_a_contacted_server(analyse):
    findings = compare_files(analyse(), analyse({"a.js": '"https://a.example"'}))
    assert [f.category for f in findings] == [Category.HARDCODED_SERVER]


# Hostile input


def test_a_flood_of_one_type_cannot_hide_another(analyse):
    flood = "\n".join(f'"https://s{n}.example"' for n in range(20_000))
    files = {"a.js": flood, "z.js": "eval(x)"}
    fields = {
        "permissions": ["cookies", *(f"made-up-{n}" for n in range(500))],
        "host_permissions": [
            "<all_urls>",
            *(f"https://h{n}.example/*" for n in range(500)),
        ],
    }
    new = analyse(files, **fields)
    for findings in (list_abilities(new), compare_files(analyse(), new)):
        assert of(findings, Category.SENSITIVE_PERMISSION) == ["cookies"]
        assert of(findings, Category.ALL_WEBSITES)
        assert of(findings, Category.DYNAMIC_CODE) == ["Line 1: eval(x)"]
        for category in (Category.HARDCODED_SERVER, Category.OTHER_PERMISSION):
            found = of(findings, category)
            assert len(found) == config.MAX_FINDINGS_PER_TYPE + 1
            assert found[-1].startswith("and ")
        assert any("Too many matches" in f.title for f in findings)


def test_shown_text_is_cleaned(first_install):
    findings = first_install(permissions=["a\u202eb\n" + "x" * 1000])
    assert findings[0].evidence.startswith("a\N{REPLACEMENT CHARACTER}b")
    assert len(findings[0].evidence) <= 255


@pytest.mark.parametrize(
    "piece",
    ["<script src", "import(", "setTimeout()),9999999)", "_0x1f ", "https://${",
     "new Date()<", ",1*1*1", " "],
)  # fmt: skip
def test_no_input_makes_a_pattern_very_slow(piece):
    """Twice the text must take about twice as long, not four times or more."""

    def seconds(size):
        text = piece * (size // len(piece))
        start = time.process_time()
        for check in CHECKS.values():
            for _ in check(text):
                pass
        return time.process_time() - start

    seconds(10_000)  # warm up
    assert seconds(800_000) < 0.5 + 16 * seconds(100_000)
