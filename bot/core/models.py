"""Data models shared by the metadata engine, services and bot handlers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from bot.constants import BRAND, VERSION

# ---------------------------------------------------------------------------
# Risk & categories
# ---------------------------------------------------------------------------


class RiskLevel(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"

    @property
    def rank(self) -> int:
        return {
            RiskLevel.INFO: 0,
            RiskLevel.LOW: 1,
            RiskLevel.MEDIUM: 2,
            RiskLevel.HIGH: 3,
            RiskLevel.CRITICAL: 4,
        }[self]


class Category(str, Enum):
    LOCATION = "location"
    DEVICE = "device"
    IDENTITY = "identity"
    TIMESTAMP = "timestamp"
    SOFTWARE = "software"
    EMBEDDED = "embedded"
    OTHER = "other"
    COLOR = "color"
    TECHNICAL = "technical"


CATEGORY_ORDER: tuple[Category, ...] = (
    Category.LOCATION,
    Category.DEVICE,
    Category.IDENTITY,
    Category.TIMESTAMP,
    Category.SOFTWARE,
    Category.EMBEDDED,
    Category.OTHER,
    Category.COLOR,
    Category.TECHNICAL,
)


class PrivacyMode(str, Enum):
    STANDARD = "standard"
    STRICT = "strict"
    LOCATION = "location"


class OutputFormat(str, Enum):
    ORIGINAL = "original"
    JPEG = "jpeg"
    PNG = "png"
    WEBP = "webp"


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    """A single piece of embedded metadata discovered in a file."""

    key: str
    category: Category
    label: str
    value: str
    risk: RiskLevel
    weight: int = 0
    removable: bool = True
    detail: str = ""

    @property
    def is_sensitive(self) -> bool:
        return self.weight > 0


@dataclass(frozen=True)
class GeoPoint:
    latitude: float
    longitude: float
    altitude: float | None = None
    dms_latitude: str = ""
    dms_longitude: str = ""

    @property
    def coordinates(self) -> str:
        ns = "N" if self.latitude >= 0 else "S"
        ew = "E" if self.longitude >= 0 else "W"
        return f"{abs(self.latitude):.6f}° {ns}, {abs(self.longitude):.6f}° {ew}"


# ---------------------------------------------------------------------------
# Container scan (byte-level)
# ---------------------------------------------------------------------------


@dataclass
class SegmentInfo:
    code: str
    name: str
    category: str
    offset: int
    size: int
    is_metadata: bool = False
    detail: str = ""


@dataclass
class TextChunk:
    key: str
    value: str
    chunk_type: str
    offset: int
    size: int


@dataclass
class ContainerScan:
    """Low-level structural map of an image container."""

    format: str = "UNKNOWN"
    segments: list[SegmentInfo] = field(default_factory=list)
    width: int | None = None
    height: int | None = None
    animated: bool = False
    trailing_bytes: int = 0
    exif_bytes: bytes | None = None
    xmp_bytes: bytes | None = None
    icc_bytes: bytes | None = None
    iptc_payload: bytes | None = None
    comments: list[bytes] = field(default_factory=list)
    text_chunks: list[TextChunk] = field(default_factory=list)
    png_time: bytes | None = None
    truncated: bool = False

    def metadata_segments(self) -> list[SegmentInfo]:
        return [s for s in self.segments if s.is_metadata]

    def metadata_names(self) -> list[str]:
        return [s.name for s in self.metadata_segments()]

    def find_segment(self, name: str) -> SegmentInfo | None:
        for seg in self.segments:
            if seg.name == name:
                return seg
        return None


# ---------------------------------------------------------------------------
# Inspection report
# ---------------------------------------------------------------------------


@dataclass
class InspectionReport:
    filename: str
    format: str
    size_bytes: int
    width: int
    height: int
    mode: str
    findings: list[Finding] = field(default_factory=list)
    container: ContainerScan | None = field(default=None, repr=False)
    score: int = 0
    grade: str = "A+"
    icc_bytes: bytes | None = field(default=None, repr=False)
    gps: GeoPoint | None = None
    exif_tag_count: int = 0
    orientation: int = 1
    animated: bool = False
    frame_count: int = 1
    telegram_compressed: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def metadata_segments(self) -> list[SegmentInfo]:
        return self.container.metadata_segments() if self.container else []

    @property
    def exposed_findings(self) -> list[Finding]:
        return [f for f in self.findings if f.weight > 0]

    @property
    def has_gps(self) -> bool:
        return self.gps is not None

    def grouped(self) -> list[tuple[Category, list[Finding]]]:
        groups: list[tuple[Category, list[Finding]]] = []
        for category in CATEGORY_ORDER:
            items = [f for f in self.findings if f.category is category]
            if items:
                groups.append((category, items))
        return groups

    def top(self, limit: int = 5) -> list[Finding]:
        ordered = sorted(
            self.findings,
            key=lambda f: (f.weight, f.risk.rank),
            reverse=True,
        )
        return ordered[:limit]

    def risk_counts(self) -> dict[RiskLevel, int]:
        counts = {level: 0 for level in RiskLevel}
        for finding in self.findings:
            if finding.weight > 0:
                counts[finding.risk] += 1
        return counts


# ---------------------------------------------------------------------------
# Cleaning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CleanOptions:
    mode: PrivacyMode = PrivacyMode.STANDARD
    output_format: OutputFormat = OutputFormat.ORIGINAL
    quality: int = 92
    report_card: bool = True


@dataclass
class Verification:
    passed: bool
    residual_metadata: list[str] = field(default_factory=list)
    residual_score: int = 0
    gps_free: bool = True
    checks: dict[str, bool] = field(default_factory=dict)


@dataclass
class CleanResult:
    data: bytes = field(repr=False)
    filename: str
    format: str
    mime: str
    size_before: int
    size_after: int
    width: int
    height: int
    options: CleanOptions
    removed: list[Finding] = field(default_factory=list)
    verification: Verification | None = None
    score_before: int = 0
    score_after: int = 0
    grade_before: str = "A+"
    grade_after: str = "A+"
    orientation_before: int = 1
    orientation_baked: bool = False
    icc_kept: bool = False
    warnings: list[str] = field(default_factory=list)
    duration_ms: float = 0.0
    source_report: InspectionReport | None = field(default=None, repr=False, compare=False)

    @property
    def removed_count(self) -> int:
        return len(self.removed)

    @property
    def bytes_saved(self) -> int:
        return self.size_before - self.size_after

    @property
    def verified(self) -> bool:
        return bool(self.verification and self.verification.passed)


# ---------------------------------------------------------------------------
# Batch
# ---------------------------------------------------------------------------


@dataclass
class BatchItem:
    source_name: str
    output_name: str = ""
    ok: bool = False
    error: str = ""
    format: str = ""
    size_before: int = 0
    size_after: int = 0
    width: int = 0
    height: int = 0
    score_before: int = 0
    score_after: int = 0
    grade_before: str = "A+"
    grade_after: str = "A+"
    removed_count: int = 0
    removed: list[Finding] = field(default_factory=list)
    verification_passed: bool = False
    icc_kept: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class BatchResult:
    items: list[BatchItem] = field(default_factory=list)
    zip_bytes: bytes = field(default=b"", repr=False)
    zip_filename: str = ""
    manifest: dict = field(default_factory=dict)
    html: str = ""
    mode: str = PrivacyMode.STANDARD.value
    score_before: int = 0
    score_after: int = 0
    grade_before: str = "A+"
    grade_after: str = "A+"
    total_before: int = 0
    total_after: int = 0
    removed_count: int = 0
    top_findings: list[tuple[Finding, int]] = field(default_factory=list)
    duration_ms: float = 0.0

    @property
    def cleaned(self) -> list[BatchItem]:
        return [i for i in self.items if i.ok]

    @property
    def failed(self) -> list[BatchItem]:
        return [i for i in self.items if not i.ok]

    @property
    def cleaned_count(self) -> int:
        return len(self.cleaned)

    @property
    def failed_count(self) -> int:
        return len(self.failed)

    @property
    def bytes_saved(self) -> int:
        return self.total_before - self.total_after


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MediaRef:
    """A downloadable file attached to a Telegram message."""

    file_id: str
    file_unique_id: str
    kind: str  # "photo" | "image" | "zip"
    file_name: str = ""
    file_size: int = 0
    mime_type: str = ""
    width: int = 0
    height: int = 0
    telegram_compressed: bool = False


@dataclass(frozen=True)
class BrandInfo:
    brand: str = BRAND
    version: str = VERSION
