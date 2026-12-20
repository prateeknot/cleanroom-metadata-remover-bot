"""Inline keyboards. Labels use geometric glyphs only — never emoji."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from bot.constants import CB_FORGET, CB_MENU, CB_SET
from bot.db.repository import UserSettings
from bot.i18n import Translator


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data)


def _mark(active: bool) -> str:
    return "● " if active else "○ "


def main_menu(language: str, translator: Translator) -> InlineKeyboardMarkup:
    t = lambda key: translator.t(language, key)  # noqa: E731
    return InlineKeyboardMarkup(
        [
            [_button(t("btn.inspect"), f"{CB_MENU}:inspect"), _button(t("btn.clean"), f"{CB_MENU}:clean")],
            [_button(t("btn.batch"), f"{CB_MENU}:batch"), _button(t("btn.settings"), f"{CB_MENU}:settings")],
            [_button(t("btn.privacy"), f"{CB_MENU}:privacy"), _button(t("btn.help"), f"{CB_MENU}:help")],
        ]
    )


def back_menu(language: str, translator: Translator) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[_button(translator.t(language, "btn.back"), f"{CB_MENU}:home")]])


def settings_menu(settings: UserSettings, language: str, translator: Translator) -> InlineKeyboardMarkup:
    t = lambda key: translator.t(language, key)  # noqa: E731

    def option(label: str, field: str, value: str, active: bool) -> InlineKeyboardButton:
        return _button(f"{_mark(active)}{label}", f"{CB_SET}:{field}:{value}")

    rows = [
        [
            option(t("mode.standard"), "mode", "standard", settings.mode == "standard"),
            option(t("mode.strict"), "mode", "strict", settings.mode == "strict"),
            option(t("mode.location"), "mode", "location", settings.mode == "location"),
        ],
        [
            option(t("format.original"), "format", "original", settings.output_format == "original"),
            option(t("format.jpeg"), "format", "jpeg", settings.output_format == "jpeg"),
        ],
        [
            option(t("format.png"), "format", "png", settings.output_format == "png"),
            option(t("format.webp"), "format", "webp", settings.output_format == "webp"),
        ],
        [
            option("85", "quality", "85", settings.quality == 85),
            option("92", "quality", "92", settings.quality == 92),
            option("100", "quality", "100", settings.quality == 100),
        ],
        [
            option(t("btn.on"), "report", "on", settings.report_card),
            option(t("btn.off"), "report", "off", not settings.report_card),
        ],
        [
            option(t("lang.en"), "lang", "en", settings.language == "en"),
            option(t("lang.hi"), "lang", "hi", settings.language == "hi"),
        ],
        [_button(t("btn.back"), f"{CB_MENU}:home")],
    ]
    return InlineKeyboardMarkup(rows)


def forget_menu(language: str, translator: Translator) -> InlineKeyboardMarkup:
    t = lambda key: translator.t(language, key)  # noqa: E731
    return InlineKeyboardMarkup(
        [
            [
                _button(t("btn.confirm"), f"{CB_FORGET}:yes"),
                _button(t("btn.cancel"), f"{CB_FORGET}:no"),
            ],
            [_button(t("btn.back"), f"{CB_MENU}:home")],
        ]
    )


def language_menu(settings: UserSettings, language: str, translator: Translator) -> InlineKeyboardMarkup:
    t = lambda key: translator.t(language, key)  # noqa: E731
    return InlineKeyboardMarkup(
        [
            [
                _button(f"{_mark(settings.language == 'en')}{t('lang.en')}", f"{CB_SET}:lang:en"),
                _button(f"{_mark(settings.language == 'hi')}{t('lang.hi')}", f"{CB_SET}:lang:hi"),
            ],
            [_button(t("btn.back"), f"{CB_MENU}:home")],
        ]
    )
