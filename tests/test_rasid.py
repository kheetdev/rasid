"""Tests for what Rasid adds to Sherlock."""

from sherlock_project.notify import QueryNotifyPrint, QueryNotifyPrintArabic
from sherlock_project.result import QueryStatus
from sherlock_interactives import Interactives


def test_arabic_status_text() -> None:
    assert QueryStatus.CLAIMED.text() == "Claimed"
    assert QueryStatus.CLAIMED.text("en") == "Claimed"
    assert QueryStatus.CLAIMED.text("ar") == "موجود"
    assert QueryStatus.AVAILABLE.text("ar") == "غير موجود"
    assert QueryStatus.WAF.text("ar") == "محجوب"


def test_english_labels_are_untouched() -> None:
    assert QueryNotifyPrint.label_title == "Checking username"
    assert QueryNotifyPrint.label_on == " on:"
    assert QueryNotifyPrint.label_not_found == " Not Found!"
    assert QueryNotifyPrint.label_completed_prefix == "] Search completed with"
    assert QueryNotifyPrint.label_completed_suffix == "results"


def test_arabic_labels_are_translated() -> None:
    assert QueryNotifyPrintArabic.label_title != QueryNotifyPrint.label_title
    assert QueryNotifyPrintArabic.label_completed_suffix == "نتيجة"
    assert QueryNotifyPrintArabic.context_map["Error Connecting"] == "تعذّر الاتصال"


def test_new_flags_are_documented() -> None:
    usage: str = Interactives.run_cli("--help")
    assert "--ar" in usage
    assert "--image" in usage
    assert "--xlsx" not in usage
