"""FastMCP adapter that runs a ToolSpec under governance.

The tool refuses to run unless the authorization middleware recorded an allow
decision for this exact tool in the current request. That backstop means a
misordered or missing middleware fails closed instead of open.
"""

from __future__ import annotations

import logging
from typing import Any

from fastmcp.tools.base import Tool, ToolResult
from pydantic import PrivateAttr, ValidationError

from scintilla.context import current_state
from scintilla.deid.pseudonymize import Pseudonymizer
from scintilla.errors import InvalidInput, PolicyDenied, ScintillaError
from scintilla.fhir.client import FhirClient
from scintilla.policy.models import ReasonCode
from scintilla.registry import Provenance, ToolContext, ToolSpec

logger = logging.getLogger(__name__)


class GovernedTool(Tool):
    _spec: ToolSpec = PrivateAttr()
    _fhir: FhirClient = PrivateAttr()
    _pseudonymizer: Pseudonymizer = PrivateAttr()
    _source: str = PrivateAttr()

    @classmethod
    def from_spec(
        cls, spec: ToolSpec, *, fhir: FhirClient, pseudonymizer: Pseudonymizer, source: str
    ) -> GovernedTool:
        tool = cls(
            name=spec.name,
            title=spec.title,
            description=spec.description,
            parameters=spec.input_model.model_json_schema(),
            output_schema=spec.output_model.model_json_schema(),
            annotations=spec.annotations,
        )
        tool._spec = spec
        tool._fhir = fhir
        tool._pseudonymizer = pseudonymizer
        tool._source = source
        return tool

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        state = current_state()
        decision = state.decision if state is not None else None
        if (
            state is None
            or state.principal is None
            or state.tool_name != self.name
            or decision is None
            or not decision.allow
            or decision.disclosure_level is None
        ):
            raise PolicyDenied(ReasonCode.POLICY_ERROR)

        try:
            params = self._spec.input_model.model_validate(arguments)
        except ValidationError:
            # Pydantic errors echo input values; never surface or log them.
            raise InvalidInput() from None

        ctx = ToolContext(
            fhir=self._fhir,
            pseudonymizer=self._pseudonymizer,
            disclosure_level=decision.disclosure_level,
            principal=state.principal,
            source=self._source,
        )
        try:
            output = await self._spec.handler(params, ctx)
        except ScintillaError:
            raise
        except Exception as exc:  # noqa: BLE001 - mask anything unexpected
            logger.error("tool handler failed", extra={"error_type": type(exc).__name__})
            raise ScintillaError(ReasonCode.INTERNAL_ERROR) from None

        if not isinstance(output, self._spec.output_model):
            raise ScintillaError(ReasonCode.INTERNAL_ERROR)
        provenance = getattr(output, "provenance", None)
        if isinstance(provenance, Provenance):
            state.resource_count = provenance.result_count
        return ToolResult(structured_content=output.model_dump(mode="json"))
