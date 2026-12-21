from typing import Literal

from pydantic import Field, model_validator

from app.models.requests import ContractModel, HistoryMessage
from app.models.sources import PreparedImport


class EvaluationError(ValueError):
    pass


class Evidence(ContractModel):
    source_id: str
    source_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_file: str
    quote: str = Field(min_length=1)
    section_path: str | None
    page: int | None = Field(gt=0)


class EvaluationCase(ContractModel):
    case_id: str
    split: Literal["development", "holdout"]
    scenario_group: str
    tenant_id: Literal["demo", "atelier"]
    query: str = Field(min_length=1)
    history: list[HistoryMessage] = Field(default_factory=list)
    tags: list[str]
    answerable: bool
    reference_answer: str = Field(min_length=1)
    evidence: list[Evidence]

    @model_validator(mode="after")
    def references(self):
        if self.answerable != bool(self.evidence):
            raise ValueError("Only answerable cases require evidence")
        return self


class Dataset(ContractModel):
    schema_version: Literal[1]
    dataset_version: str
    corpus_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    license: Literal["CC0-1.0"]
    authorship: str
    cases: list[EvaluationCase]

    @model_validator(mode="after")
    def split_integrity(self):
        development = [case for case in self.cases if case.split == "development"]
        holdout = [case for case in self.cases if case.split == "holdout"]
        if len(development) != 50 or len(holdout) != 30 or sum(case.answerable for case in holdout) != 20:
            raise ValueError("Dataset requires 50 development and 30 holdout cases, with 20 answerable holdout cases")
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("Case IDs must be unique")
        groups, sources, queries = {}, {}, {}
        for case in self.cases:
            keys = [(groups, case.scenario_group), (queries, (case.tenant_id, case.query.casefold(),
                                                            tuple(message.content for message in case.history)))]
            keys += [(sources, (case.tenant_id, evidence.source_id)) for evidence in case.evidence]
            for owners, key in keys:
                if key in owners and owners[key] != case.split:
                    raise ValueError("Scenario, source or repeated question leaks between splits")
                owners[key] = case.split
        return self


class FrozenCorpus(ContractModel):
    schema_version: Literal[1]
    corpus_version: str
    embedding_model: str
    embedding_dimensions: int
    chunk_size: int
    chunk_overlap: int
    snapshots: dict[str, PreparedImport]


class Mapping(ContractModel):
    schema_version: Literal[1]
    dataset_sha256: str
    corpus_sha256: str
    relevant_chunks: dict[str, list[str]]
