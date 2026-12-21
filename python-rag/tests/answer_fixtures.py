import json

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.models.answers import QueryRewrite, StructuredAnswer


class StructuredLLM:
    def __init__(self, text="ověřená odpověď", *, ids=None, insufficient=False, parsing_error=None, error=None):
        self.text, self.ids, self.insufficient = text, ids, insufficient
        self.parsing_error, self.error = parsing_error, error
        self.calls = []
        self.query = "samostatný dotaz"

    def with_structured_output(self, schema, **kwargs):
        assert kwargs["method"] == "json_schema" and kwargs["strict"] and kwargs["include_raw"]

        async def invoke(prompt):
            self.calls.append((schema, prompt, kwargs))
            if self.error:
                raise self.error
            data = json.loads(prompt.to_messages()[-1].content)
            if schema is QueryRewrite:
                parsed = QueryRewrite(query=self.query)
            else:
                assert schema is StructuredAnswer
                ids = self.ids if self.ids is not None else [entry["evidence_id"] for entry in data["evidence"]]
                parsed = StructuredAnswer(text=self.text, evidence_ids=ids, insufficient_evidence=self.insufficient)
            return {"raw": AIMessage(content="structured fixture", usage_metadata={"input_tokens": 10,
                     "output_tokens": 4, "total_tokens": 14}), "parsed": parsed, "parsing_error": self.parsing_error}

        return RunnableLambda(invoke)
