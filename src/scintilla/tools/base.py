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
from scintilla.deid.obscuring import Obscured
from scintilla.errors import InvalidInput, PolicyDenied, ScintillaError
from scintilla.policy.models import ReasonCode
from scintilla.registry import Provenance, ToolContext, ToolRuntime, ToolSpec

logger = logging.getLogger(__name__)


class GovernedTool(Tool):
    _spec: ToolSpec = PrivateAttr()
    _runtime: ToolRuntime = PrivateAttr()

    @classmethod
    def from_spec(cls, spec: ToolSpec, runtime: ToolRuntime) -> GovernedTool:
        tool = cls(
            name=spec.name,
            title=spec.title,
            description=spec.description,
            parameters=spec.input_model.model_json_schema(),
            output_schema=spec.output_model.model_json_schema(),
            annotations=spec.annotations,
        )
        tool._spec = spec
        tool._runtime = runtime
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

        rt = self._runtime
        ctx = ToolContext(
            fhir=rt.fhir,
            pseudonymizer=rt.pseudonymizer,
            disclosure_level=decision.disclosure_level,
            principal=state.principal,
            source=rt.source,
            measures=rt.measures,
            cql=rt.cql,
            small_cell_threshold=rt.small_cell_threshold,
            profile=rt.profile,
            terminology=rt.terminology,
            obscured=Obscured(
                refs=decision.obscured_refs,
                codes=decision.obscured_codes,
                labels=decision.obscured_labels,
            ),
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
