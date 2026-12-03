from repo_steward.issues import Shown, code_issue
from repo_steward.state import ALERT, OWNER_REQUEST, Request

SERVER = ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-")


def test_only_an_alert_of_a_code_component_is_a_coding_fix() -> None:
    shown = {
        "b1": Shown("700", 0, "RETRO-SPEEDLAB-BACKEND-493", "ValueError", "error", "s"),
        "o1": Shown("800", 0, "RETRO-SPEEDLAB-OPS-14", "Spark stream lag", "error", "s"),
        "i1": Shown("850", 0, "DATENWISSENSCHAFTEN-INFRASTRUCTURE-2", "Vaultwarden new device", "error", "s"),
    }

    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "700", "700", "Fix it"),
        )
        == "b1"
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "800", "800", "Fix it"),
        )
        is None
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "850", "850", "Fix it"),
        )
        is None
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(OWNER_REQUEST, "701", "700", "It is the disk"),
        )
        is None
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "900", "900", "Fix it"),
        )
        is None
    )
