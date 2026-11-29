import pytest

from process_planning.planning import assess, render_operation, render_route
from process_planning.store import Store


def write(path, record):
    return {"op": "put", "path": path, "record": record}


def test_operation_lifecycle(tmp_path):
    store = Store(tmp_path / "catalog")
    head = store.initialize()["revision"]
    evidence = {"source": "synthetic test", "observed_at": "2026-11-29", "status": "confirmed"}
    tool = {"id": "T", "name": "Резец <T>", "kind": "tooling", "availability": "available", "evidence": evidence}
    machine = dict(tool, id="M", name="Станок", kind="equipment")
    passport = store.apply(head, "catalog", [write("factory/t.json", tool), write("factory/m.json", machine)])["revision"]
    plan_path = "processes/p.json"
    card_path = "operations/turn.json"
    plan = {"id": "PART", "name": "Крышка", "blank": "Пруток", "part_revision": "1", "material": "сталь",
            "passport_revision": passport, "drawing_source": "fixture", "operations": [
                {"id": "turn", "number": "015", "name": "Токарная", "resource_ids": ["M"]},
                {"id": "055", "name": "Приёмка", "method": "other"}]}
    old_plan = store.apply(passport, "route", [write(plan_path, plan)])["revision"]
    with pytest.raises(ValueError, match="operation_detail_missing"):
        render_operation(store, plan_path, "turn")
    with pytest.raises(ValueError, match="profile_not_applicable"):
        render_operation(store, plan_path, "055")
    with pytest.raises(ValueError, match="operation_not_found"):
        render_operation(store, plan_path, "absent")
    step = {"id": "1", "kind": "cutting", "text": "Торцевать <А>", "tools": [{"role": "cutting", "resource_id": "T"}],
            "conditions": {"feed_mm_rev": 0.12, "source": "fixture"},
            "primary_time": {"minutes": 9.87, "status": "estimate", "basis": "fixture calculation"}}
    detail = {"id": "OK", "process_id": "PART", "operation_id": "turn", "profile": "universal_cutting",
              "setups": [{"id": "I", "description": "В патроне", "transitions": [dict(step, id=str(i)) for i in range(11)]}]}
    rev = store.apply(old_plan, "detail", [write(card_path, detail)])["revision"]
    preview = render_operation(store, plan_path, "turn")
    assert preview["pages"] == 3 and "Лист 3 из 3" in preview["html"]
    assert "Форма 2а" in preview["html"] and "Торцевать &lt;А&gt;" in preview["html"]
    assert "9,87" not in preview["html"] and "Приёмка" not in preview["html"]
    assert preview["validation"]["findings"][0]["field"] == "spindle_rpm"
    assert preview["validation"]["findings"][0]["transition"] == "0"
    assert store.impact("T")["processes"][0]["detail_uses"][0]["setup"] == "I"
    assert "Торцевать &lt;А&gt;" in render_route(store, plan_path)["html"]
    assert "Торцевать" not in render_route(store, plan_path, old_plan)["html"]
    assert store.browse("operations", text="OK")["entries"][0]["path"] == card_path
    with pytest.raises(ValueError, match="orphan_operation_detail"):
        store.apply(rev, "invalid delete", [{"op": "delete", "path": plan_path}])
    plan["operations"][0]["transitions"] = ["Legacy full put"]
    with pytest.raises(ValueError, match="detail_conflict"):
        store.apply(rev, "conflict", [write(plan_path, plan)])
    plan["operations"][0]["transitions"] = []
    assert not store.apply(rev, "repeat", [write(plan_path, plan)])["changed"]
    latest = store.apply(rev, "unavailable now", [write("factory/t.json", dict(tool, availability="unavailable"))])["revision"]
    assert render_operation(store, plan_path, "turn", rev) == preview
    plan["passport_revision"] = latest
    latest = store.apply(latest, "revalidate", [write(plan_path, plan)])["revision"]
    assert any(f.get("transition") == "1" and f["code"] == "resource_requires_confirmation"
               for f in assess(store, plan_path)["findings"])
    assert "resource_requires_confirmation" not in str(preview)
    # An updated passport and a renamed operation are read together at the requested revision.
    plan["operations"][0]["number"] = "025"
    step_with_norm = detail["setups"][0]["transitions"][0]
    step_with_norm["primary_time"] = {"minutes": 1.25, "status": "norm", "basis": "test standard"}
    step_with_norm["text"] = "Long description " * 90 + "<LAST>"
    step_with_norm["tools"] = [{"role": "cutting", "resource_id": "M"}]
    latest = store.apply(latest, "renumber and update detail",
                         [write(plan_path, plan), write(card_path, detail)])["revision"]
    updated = render_operation(store, plan_path, "turn")
    assert "025" in updated["html"] and "&lt;LAST&gt;" in updated["html"]
    assert "То 1,25" in updated["html"] and "Long description" in updated["html"]
    assert updated["validation"]["structural_status"] == "fail"
    assert any(f["code"] == "resource_role_mismatch" for f in updated["validation"]["findings"])
    assert render_operation(store, plan_path, "turn", rev) == preview
    with pytest.raises(ValueError, match="duplicate operation detail"):
        store.apply(latest, "duplicate", [write("operations/copy.json", dict(detail, id="COPY"))])
    detail["setups"][0]["transitions"][1]["id"] = "0"
    with pytest.raises(ValueError, match="duplicate setup or transition"):
        store.apply(latest, "duplicate transition", [write(card_path, detail)])
    assert store.revision() == latest
    store.apply(latest, "remove", [{"op": "delete", "path": card_path}, {"op": "delete", "path": plan_path}])
    assert store.impact("T")["processes"] == []
