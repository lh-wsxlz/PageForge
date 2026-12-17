from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


ACTIONS_PATH = (
    Path(__file__).resolve().parents[3] / "contracts" / "actions.json"
)


@lru_cache
def load_behavior_contract() -> dict[str, Any]:
    return json.loads(ACTIONS_PATH.read_text(encoding="utf-8"))


def behavior_catalog_rules() -> dict[str, Any]:
    contract = load_behavior_contract()
    return {
        "expressionSyntax": contract["expressionSyntax"],
        "actions": contract["actions"],
        "stateModes": contract["stateModes"],
        "conditionOperators": contract["conditionOperators"],
        "bindingRules": [
            "Only bind events declared by the target component manifest.",
            "A behavior event stores an ordered ActionSpec list.",
            "Use sequence for a linear chain and condition for branching.",
            "Use exact scriptId/scriptVersion and operationId/operationVersion values.",
            "Result values are stored in page state and can be consumed by later expressions.",
            "Never hardcode credentials; tokens must reference $state or $event expressions.",
        ],
    }
