
from pydantic import BaseModel, ConfigDict, Field


class Outage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: int
    end: int


class Machine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    outages: list[Outage] = Field(default_factory=list)


class MachineChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    machine: str
    duration: int


class Operation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    choices: list[MachineChoice] = Field(default_factory=list)


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    release: int | None = None
    due: int | None = None
    deadline: int | None = None
    weight: float | None = None
    return_minutes: int | None = None
    operations: list[Operation] = Field(default_factory=list)


class FrozenAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: str
    machine: str
    start: int
    end: int


class SchedulingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    problem_type: str = "scheduling"
    horizon: int | None = None
    objective: str | None = None
    machines: list[Machine] = Field(default_factory=list)
    jobs: list[Job] = Field(default_factory=list)
    frozen: list[FrozenAssignment] = Field(default_factory=list)
