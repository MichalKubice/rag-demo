from app.models.requests import ContractModel


class StructuredAnswer(ContractModel):
    text: str
    evidence_ids: list[str]
    insufficient_evidence: bool


class QueryRewrite(ContractModel):
    query: str
