from html import escape
from string import Template

from .models import ProcessPlan
from .store import Store
from .operation_form import render_form


def load_snapshot(store, path, revision):
    if not path.startswith("processes/"):
        raise ValueError("provide a process plan path")
    rev = store.revision(revision)
    plan = ProcessPlan.model_validate(store.load(path, rev))
    resources = {}
    for filename in store.files(plan.passport_revision):
        if filename.startswith("factory/") and filename.endswith(".json"):
            record = store.load(filename, plan.passport_revision)
            resources[record["id"]] = record
    details = {d.operation_id: (p, d) for p, d in store.operation_details(rev, plan.id)}
    return rev, plan, resources, details


def resource_findings(resource_id, resources, location, role=None):
    resource = resources.get(resource_id)
    where = {"resource": resource_id, **location}
    if resource is None:
        yield {"status": "fail", "code": "missing_resource", **where}
        return
    if role and resource["kind"] not in (("quality", "tooling") if role == "measurement" else ("tooling",)):
        yield {"status": "fail", "code": "resource_role_mismatch", "role": role, **where}
    if resource["availability"] != "available" or resource["evidence"]["status"] != "confirmed":
        yield {"status": "unknown", "code": "resource_requires_confirmation",
               "availability": resource["availability"], **where}


def operation_findings(op, detail, resources):
    location = {"operation": op.id}
    for resource_id in op.resource_ids:
        yield from resource_findings(resource_id, resources, location)
    if not op.resource_ids:
        yield {"status": "unknown", "code": "no_resources", **location}
    if op.time_minutes is not None and not op.time_source:
        yield {"status": "unknown", "code": "time_without_source", **location}
    if detail is None:
        return
    if not any(resources.get(rid, {}).get("kind") == "equipment" for rid in op.resource_ids):
        yield {"status": "unknown", "code": "no_equipment", **location}
    for question in detail.open_questions:
        yield {"status": "unknown", "code": "operation_open_question", "text": question, **location}
    for rid, role, use in detail.resource_uses():
        yield from resource_findings(rid, resources, {**location, **use}, role)
    if not detail.setups:
        yield {"status": "unknown", "code": "no_setups", **location}
    for setup in detail.setups:
        where = {**location, "setup": setup.id}
        if not setup.transitions:
            yield {"status": "unknown", "code": "no_transitions", **where}
        for step in setup.transitions:
            if step.kind == "cutting":
                at = {**where, "transition": step.id}
                for field in ("feed_mm_rev", "spindle_rpm", "source"):
                    if getattr(step.conditions, field, None) is None:
                        yield {"status": "unknown", "code": "missing_cutting_parameter", "field": field, **at}
                if not any(tool.role == "cutting" for tool in step.tools):
                    yield {"status": "unknown", "code": "no_cutting_tool", **at}


def assessment(rev, plan, findings):
    statuses = {finding["status"] for finding in findings}
    return {"revision": rev, "passport_revision": plan.passport_revision,
            "structural_status": "fail" if "fail" in statuses else "unknown" if findings else "pass",
            "engineering_status": "unknown", "findings": findings,
            "unchecked": ["machining feasibility", "accuracy and tolerances", "cutting conditions", "time standards", "ESTD compliance"]}


def _assess_plan(store: Store, path: str, revision: str | None):
    with store.locked():
        rev, plan, resources, details = load_snapshot(store, path, revision)
    findings = []
    if not plan.operations:
        findings.append({"status": "fail", "code": "empty_route"})
    for op in plan.operations:
        detail = details[op.id][1] if op.id in details else None
        findings.extend(operation_findings(op, detail, resources))
    if plan.open_questions:
        findings.append({"status": "unknown", "code": "open_questions", "count": len(plan.open_questions)})
    result = assessment(rev, plan, findings)
    for index, op in enumerate(plan.operations):
        if op.id in details:
            plan.operations[index] = details[op.id][1].route_summary(op)
    return result, plan


def assess(store: Store, path: str, revision: str | None = None) -> dict:
    result, plan = _assess_plan(store, path, revision)
    return {**result, "plan": plan.model_dump()}


def render_operation(store, path, operation_id, revision=None):
    with store.locked():
        rev, plan, resources, details = load_snapshot(store, path, revision)
    op = next((op for op in plan.operations if op.id == operation_id), None)
    if op is None:
        raise ValueError("operation_not_found: " + operation_id)
    if op.method == "other":
        raise ValueError("profile_not_applicable: form 3 covers universal cutting")
    if op.id not in details:
        raise ValueError("operation_detail_missing: add an operations/ record through change_apply")
    detail_path, detail = details[op.id]
    findings = list(operation_findings(op, detail, resources))
    if plan.open_questions:
        findings.append({"status": "unknown", "code": "open_questions", "count": len(plan.open_questions)})
    return {**render_form(plan, op, detail, resources, rev), "detail_path": detail_path,
            "operation_id": op.id, "assumptions": [*plan.assumptions, *detail.assumptions],
            "validation": assessment(rev, plan, findings)}


def render_route(store: Store, path: str, revision: str | None = None) -> dict:
    assessment, plan = _assess_plan(store, path, revision)
    e = lambda value: escape(str(value), quote=True)
    rows = []
    for op in plan.operations:
        rows.append("<tr class='operation'>" + "".join(f"<td>{e(v)}</td>" for v in (
            op.number or op.id, op.name, ", ".join(op.resource_ids),
            "\n".join(op.setups + op.transitions), "\n".join(op.control),
            "" if op.time_minutes is None else op.time_minutes)) + "</tr>")
    for _ in range(max(0, 7 - len(plan.operations))):
        rows.append("<tr class='blank'>" + "<td>&nbsp;</td>" * 6 + "</tr>")
    template_info = store.template_get(assessment["revision"])
    template = Template(template_info["html"])
    html = template.substitute(name=e(plan.name), designation=e(plan.id), material=e(plan.material),
                               blank=e(plan.blank), rows="".join(rows), revision=e(assessment["revision"]),
                               passport_revision=e(plan.passport_revision))
    return {"media_type": "text/html", "html": html, "validation": assessment,
            "template": {k: template_info[k] for k in ("source", "path", "revision")}}
