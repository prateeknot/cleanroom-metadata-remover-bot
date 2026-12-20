"""HTML text builders for reports, captions and settings (Telegram parse mode)."""

from __future__ import annotations

import html

from bot.core.masking import truncate
from bot.core.models import (
    BatchResult,
    Category,
    CleanResult,
    Finding,
    InspectionReport,
    PrivacyMode,
)
from bot.db.repository import UserSettings
from bot.i18n import Translator
from bot.utils.formatting import human_size

TELEGRAM_SAFE_LIMIT = 3900


def _esc(value: object) -> str:
    return html.escape(str(value), quote=False)


def _risk_label(translator: Translator, language: str, finding: Finding) -> str:
    return translator.t(language, f"risk.{finding.risk.value}")


def format_inspection_text(report: InspectionReport, language: str, translator: Translator) -> str:
    t = lambda key, **kw: translator.t(language, key, **kw)  # noqa: E731
    compressed_zero = report.telegram_compressed and report.score == 0
    lines: list[str] = [
        f"<b>{_esc(t('report.title'))}</b>",
        f"<i>{_esc(report.filename)}</i>",
        "",
    ]
    if compressed_zero:
        lines.append(t("report.compressed_banner"))
        lines.append("")
    lines.extend(
        [
            _esc(
                t(
                    "report.meta",
                    format=report.format,
                    width=report.width,
                    height=report.height,
                    size=human_size(report.size_bytes),
                )
            ),
            # The translated string contains <b> tags; score/grade are typed values.
            t("report.exposure", score=report.score, grade=report.grade),
        ]
    )
    if report.gps is not None:
        lines.append(_esc(t("report.gps", coords=report.gps.coordinates)))
    lines.append(
        _esc(
            t(
                "report.segments",
                segments=len(report.metadata_segments),
                tags=report.exif_tag_count,
            )
        )
    )

    exposed = report.exposed_findings
    lines.append("")
    if not exposed:
        lines.append(_esc(t("report.none_compressed" if compressed_zero else "report.none")))
    else:
        lines.append(f"<b>{_esc(t('report.identifiers', count=len(exposed)))}</b>")
        for finding in exposed[:9]:
            value = truncate(finding.value, 72)
            lines.append(
                f"<code>{_esc(_risk_label(translator, language, finding))}</code> "
                f"<b>{_esc(finding.label)}</b> — {_esc(value)}"
            )
        if len(exposed) > 9:
            lines.append(f"<i>{_esc(t('report.more', n=len(exposed) - 9))}</i>")

    technical = [
        f
        for f in report.findings
        if f.category in (Category.TECHNICAL, Category.COLOR) and f.weight == 0
    ]
    if technical:
        lines.append("")
        lines.append(f"<b>{_esc(t('report.technical'))}</b>")
        for finding in technical[:5]:
            lines.append(f"{_esc(finding.label)} — {_esc(truncate(finding.value, 72))}")

    if report.telegram_compressed and not compressed_zero:
        lines.append("")
        lines.append(f"<i>{_esc(t('report.note_compressed'))}</i>")

    if not compressed_zero:
        lines.append("")
        lines.append(t("report.footer"))
    return _clip("\n".join(lines))


def clean_caption(result: CleanResult, language: str, translator: Translator) -> str:
    t = lambda key, **kw: translator.t(language, key, **kw)  # noqa: E731
    if "already_clean" in result.warnings:
        return _clip(
            t(
                "result.already_clean_caption",
                size=human_size(result.size_before),
            )
        )
    common = dict(
        format=result.format,
        size_before=human_size(result.size_before),
        size_after=human_size(result.size_after),
        removed=result.removed_count,
        mode=translator.t(language, f"mode.{result.options.mode.value}"),
        quality=result.options.quality,
    )
    if result.options.mode is PrivacyMode.LOCATION:
        return _clip(t("result.location_caption", **common))
    return _clip(t("result.clean_caption", **common))


def batch_caption(batch: BatchResult, language: str, translator: Translator, *, from_zip: bool = False) -> str:
    key = "result.zip_caption" if from_zip else "result.batch_caption"
    return _clip(
        translator.t(
            language,
            key,
            cleaned=batch.cleaned_count,
            failed=batch.failed_count,
            removed=batch.removed_count,
            size_before=human_size(batch.total_before),
            size_after=human_size(batch.total_after),
        )
    )


def card_caption(
    report: InspectionReport,
    result: CleanResult | None,
    language: str,
    translator: Translator,
) -> str:
    if result is None:
        if report.telegram_compressed and report.score == 0:
            return _clip(translator.t(language, "result.card_stripped"))
        return _clip(translator.t(language, "result.card_inspect", score=report.score))
    if "already_clean" in result.warnings:
        if report.telegram_compressed:
            return _clip(translator.t(language, "result.card_stripped"))
        return _clip(translator.t(language, "result.card_already"))
    if result.options.mode is PrivacyMode.LOCATION:
        return _clip(translator.t(language, "result.card_location"))
    return _clip(translator.t(language, "result.card_clean", removed=result.removed_count))


def batch_card_caption(batch: BatchResult, language: str, translator: Translator) -> str:
    return _clip(
        translator.t(
            language,
            "result.card_batch",
            cleaned=batch.cleaned_count,
            removed=batch.removed_count,
        )
    )


def settings_text(settings: UserSettings, language: str, translator: Translator) -> str:
    t = lambda key, **kw: translator.t(language, key, **kw)  # noqa: E731
    mode_label = t(f"mode.{settings.mode}") if translator.has(language, f"mode.{settings.mode}") else settings.mode
    desc = t(f"mode.{settings.mode}.desc") if translator.has(language, f"mode.{settings.mode}.desc") else ""
    format_label = (
        t(f"format.{settings.output_format}")
        if translator.has(language, f"format.{settings.output_format}")
        else settings.output_format
    )
    language_label = t(f"lang.{settings.language}") if translator.has(language, f"lang.{settings.language}") else settings.language
    return t(
        "settings.body",
        mode=_esc(mode_label),
        desc=_esc(desc),
        format=_esc(format_label),
        quality=settings.quality,
        report=_esc(t("btn.on") if settings.report_card else t("btn.off")),
        language=_esc(language_label),
    )


def _clip(text: str, limit: int = TELEGRAM_SAFE_LIMIT) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    newline = cut.rfind("\n")
    if newline > limit * 0.6:
        cut = cut[:newline]
    return cut.rstrip() + "…"
