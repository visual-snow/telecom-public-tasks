"""Control tools for staged network deployment configuration.

Houses `finalize_config`, the agent-callable submit tool. Task state lives in
`network_deployment.sandbox.state.EndToEndSubmission`.
"""

from __future__ import annotations

from inspect_ai.tool import ToolError, tool
from inspect_ai.util import store_as

from network_deployment.sandbox.state import EndToEndSubmission
from network_deployment.tools.staged_config import (
    COMPONENT_NAMES,
    DISPLAY_NAMES,
    record_final_preflight,
    structural_validation_errors,
)


@tool
def finalize_config():
    """Accept the staged network configuration for deployment.

    Call this after all components have been staged consistently.
    """

    async def execute(reasoning: str) -> str:
        """Accept the staged network configuration.

        Args:
            reasoning: Brief explanation of what was configured and why.

        Returns:
            Confirmation that staged configuration is accepted.
        """
        if not isinstance(reasoning, str) or not reasoning.strip():
            raise ToolError("reasoning must be a non-empty string")

        submission = store_as(EndToEndSubmission)
        errors = structural_validation_errors(submission)
        record_final_preflight(submission, errors)
        if errors:
            submission.submitted = False
            raise ToolError("Cannot finalize: " + "; ".join(errors))

        submission.submitted = True
        submission.reasoning = reasoning.strip()
        submission.finalize_rejected_before_deployment = False
        submission.final_preflight_errors = []
        submission.missing_components = []

        staged = ", ".join(DISPLAY_NAMES[name] for name in COMPONENT_NAMES)
        return f"Configuration accepted for deployment. Staged components: {staged}."

    return execute
