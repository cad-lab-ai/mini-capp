"""Operation detail records for the universal cutting profile (GOST 3.1404-86)."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .models import Model, Operation

Identifier = Annotated[str, Field(min_length=1, max_length=100)]
Description = Annotated[str, Field(min_length=1, max_length=2000)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Time(Model):
    minutes: float = Field(ge=0, allow_inf_nan=False)
    basis: Description
    status: Literal["estimate", "norm"]


class CuttingConditions(Model):
    position: str | None = None
    diameter_or_width_mm: Positive | None = None
    travel_mm: Positive | None = None
    depth_mm: Positive | None = None
    passes: int | None = Field(default=None, gt=0)
    feed_mm_rev: Positive | None = None
    spindle_rpm: Positive | None = None
    speed_m_min: Positive | None = None
    source: Description | None = None


class Tool(Model):
    role: Literal["fixture", "auxiliary", "cutting", "measurement"]
    resource_id: Identifier


class Transition(Model):
    id: Identifier
    kind: Literal["cutting", "auxiliary", "inspection"]
    text: Description
    requirement: Description | None = None
    control: Description | None = None
    tools: list[Tool] = Field(default_factory=list)
    conditions: CuttingConditions | None = None
    primary_time: Time | None = None
    auxiliary_time: Time | None = None

    @model_validator(mode="after")
    def check_conditions(self):
        if self.conditions and self.kind != "cutting":
            raise ValueError("cutting conditions require a cutting transition")
        return self


class Setup(Model):
    id: Identifier
    description: Description
    datums: Description | None = None
    supports: Description | None = None
    clamping: Description | None = None
    fixture_ids: list[Identifier] = Field(default_factory=list)
    sketch_reference: Description | None = None
    transitions: list[Transition] = Field(default_factory=list)


class OperationDetail(Model):
    id: Identifier
    process_id: Identifier
    operation_id: Identifier
    profile: Literal["universal_cutting"]
    designation: str = Field(default="", max_length=100)
    organization: str = Field(default="", max_length=100)
    workshop: str = Field(default="", max_length=32)
    section: str = Field(default="", max_length=32)
    workplace: str = Field(default="", max_length=32)
    developer: str = Field(default="", max_length=100)
    reviewer: str = Field(default="", max_length=100)
    assumptions: list[Description] = Field(default_factory=list)
    open_questions: list[Description] = Field(default_factory=list)
    coolant: str = Field(default="", max_length=100)
    hardness: str = Field(default="", max_length=80)
    unit_mass_kg: Positive | None = None
    blank_mass_kg: Positive | None = None
    simultaneous_parts: int | None = Field(default=None, gt=0)
    program: str = Field(default="", max_length=100)
    primary_time: Time | None = None
    auxiliary_time: Time | None = None
    setup_time: Time | None = None
    piece_time: Time | None = None
    setups: list[Setup] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def check_identifiers(self):
        setup_ids = [setup.id for setup in self.setups]
        steps = [step.id for setup in self.setups for step in setup.transitions]
        if len(set(setup_ids)) != len(setup_ids) or len(set(steps)) != len(steps):
            raise ValueError("duplicate setup or transition ID in operation")
        return self

    def resource_uses(self):
        for setup in self.setups:
            for resource_id in setup.fixture_ids:
                yield resource_id, "fixture", {"setup": setup.id}
            for step in setup.transitions:
                for tool in step.tools:
                    yield tool.resource_id, tool.role, {"setup": setup.id, "transition": step.id}

    def route_summary(self, operation: Operation) -> Operation:
        steps = [step for setup in self.setups for step in setup.transitions]
        summary = operation.model_copy(deep=True)
        summary.setups = [setup.description for setup in self.setups]
        summary.transitions = [step.text for step in steps]
        summary.control = [step.control for step in steps if step.control]
        summary.resource_ids = list(dict.fromkeys([*operation.resource_ids, *(rid for rid, _, _ in self.resource_uses())]))
        if self.piece_time:
            summary.time_minutes = self.piece_time.minutes
            summary.time_source = self.piece_time.basis
        return summary
