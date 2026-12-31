"""Data passed between modules.

These are plain, immutable records. Modules exchange them instead of calling
into each other, so each one can be built and tested separately.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Mode(StrEnum):
    UPDATE = "update"
    FIRST_INSTALL = "first_install"


class FileRole(StrEnum):
    """Which upload a ZIP file is."""

    OLD = "old"
    NEW = "new"
    SINGLE = "single"  # the only file in a first-install check


class BrowserRun(StrEnum):
    """Which browser session a request was recorded in."""

    BASELINE = "baseline"  # a clean browser with no extension
    OLD = "old"
    NEW = "new"  # the new version, or the only one in a first-install check


class Section(StrEnum):
    CAN_DO = "can_do"  # found by reading the files
    DID = "did"  # seen during a browser run


class Scope(StrEnum):
    """How much of a completed check was done."""

    FILES_ONLY = "files_only"  # only the files were compared, so no score exists
    INCOMPLETE = "incomplete"  # it was run, but some traffic escaped recording
    FULL = "full"


class Category(StrEnum):
    # These four make up the update score.
    SENSITIVE_PERMISSION = "sensitive_permission"
    ALL_WEBSITES = "all_websites"
    NEW_SERVER = "new_server"
    DECOY_SENT = "decoy_sent"
    # These are reported but never scored.
    OTHER_PERMISSION = "other_permission"
    WEBSITE_ACCESS = "website_access"  # narrower than all websites
    OPTIONAL_ACCESS = "optional_access"  # Chrome asks the user before granting it
    UNUSUAL_PERMISSION = "unusual_permission"  # not mentioned in the description
    DYNAMIC_CODE = "dynamic_code"  # eval or new Function
    OBFUSCATED_CODE = "obfuscated_code"
    REMOTE_CODE = "remote_code"
    HARDCODED_SERVER = "hardcoded_server"
    DELAYED_ACTIVATION = "delayed_activation"
    MONITORING_DISABLED = "monitoring_disabled"  # avoided Turncoat's recorder
    UNSEEN_CONTACT = "unseen_contact"  # the contents could not be recorded


class Level(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class StoredUpload:
    """A ZIP file whose browser and server hashes matched."""

    role: FileRole
    original_name: str
    path: Path
    sha256: str


@dataclass(frozen=True)
class ExtensionIdentity:
    """Name and version from the manifest. Untrusted text: never show as HTML."""

    name: str
    version: str


@dataclass(frozen=True)
class ExtractedExtension:
    role: FileRole
    root: Path
    file_count: int
    unpacked_bytes: int


@dataclass(frozen=True)
class Manifest:
    name: str
    version: str
    description: str
    permissions: frozenset[str]
    optional_permissions: frozenset[str]
    host_permissions: frozenset[str]
    optional_host_permissions: frozenset[str]
    content_script_matches: frozenset[str]
    scripts: frozenset[str]  # files the manifest runs as code


@dataclass(frozen=True)
class Finding:
    section: Section
    category: Category
    title: str
    evidence: str
    file_path: str | None = None
    # ObservedRequest.sequence of the request that proves this finding, and
    # the browser run it belongs to.
    request_sequence: int | None = None
    browser_run: BrowserRun | None = None


@dataclass(frozen=True)
class CodeSignal:
    """Something noticed in the code. A lead, not proof."""

    category: Category
    title: str
    excerpt: str  # what tells two signals of one category apart
    file_path: str  # where it was first seen
    line: int


@dataclass(frozen=True)
class FileAnalysis:
    """Everything learned from one extension without running it."""

    role: FileRole
    manifest: Manifest
    signals: tuple[CodeSignal, ...]
    # Types with so many matches that reading stopped early.
    truncated: frozenset[Category] = frozenset()


@dataclass(frozen=True)
class Decoys:
    """Fake secrets, generated for one check and recognisable if sent."""

    username: str
    password: str
    cookie: str


@dataclass(frozen=True)
class ObservedRequest:
    """A full recorded request. Kept only while its check is running."""

    browser_run: BrowserRun
    sequence: int
    observed_at: str  # ISO 8601, UTC
    method: str
    url: str
    host: str
    port: int
    body: bytes
    # True when the proxy answered an outside request itself. False when the
    # request went to one of Turncoat's own local test servers.
    stubbed: bool
    headers: str = ""  # "name: value" lines


@dataclass(frozen=True)
class RequestSummary:
    """The only part of a request that is stored after a check ends."""

    browser_run: BrowserRun
    sequence: int
    method: str
    scheme: str
    host: str  # decoy data masked
    port: int
    path: str  # decoy data masked, no query string
    decoy_seen: bool


@dataclass(frozen=True)
class Capture:
    """The traffic from one browser run.

    `error` is set when the run did not finish. An incomplete capture must
    never be compared or scored, because missing traffic looks harmless.
    The same goes for one with `bypasses`: signs that the extension sent
    traffic around the recorder.
    """

    browser_run: BrowserRun
    requests: tuple[ObservedRequest, ...]
    error: str | None = None
    bypasses: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return self.error is None and not self.bypasses


@dataclass(frozen=True)
class BrowserRuns:
    """Every browser run of one check, in the order they were done."""

    decoys: Decoys
    captures: tuple[Capture, ...]


@dataclass(frozen=True)
class UpdateScore:
    total: int
    level: Level
    counted: tuple[Category, ...]


@dataclass(frozen=True)
class UpdateResult:
    score: UpdateScore
    findings: tuple[Finding, ...]


@dataclass(frozen=True)
class FirstInstallResult:
    """Deliberately has no score.

    Compared with an empty browser everything looks new, so the update score
    would be misleading here.
    """

    can_do: tuple[Finding, ...]
    did: tuple[Finding, ...] | None  # None when the extension was never run
