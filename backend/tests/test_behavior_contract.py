from app.schemas.page import ActionType
from app.services.behavior_registry import behavior_catalog_rules


def test_shared_action_catalog_matches_backend_action_enum() -> None:
    contract = behavior_catalog_rules()
    contract_types = {
        action["type"]
        for action in contract["actions"]
    }
    enum_types = {action.value for action in ActionType}

    assert contract_types == enum_types
    assert "condition" in contract_types
    assert {
        option["value"]
        for option in contract["stateModes"]
    } == {"set", "toggle", "increment", "append"}
