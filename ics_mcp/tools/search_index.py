"""The semantic index of one document (ICS ADR-0036, section 5). The search by
meaning sends a document's text to the embedding provider; the people who
manage the document decide whether it takes part. The word search is not
affected."""

from __future__ import annotations

from typing import Annotated, Any

from fastmcp import Context, FastMCP
from pydantic import Field

from ics_mcp import models as M
from ics_mcp._helpers import get_mode, map_ics_errors, resolve_id_cached
from ics_mcp._runtime import runtime
from ics_mcp.confirm import confirm_or_skip
from ics_mcp.tools._annotations import DESTRUCTIVE_IDEMP

# ICS tells a person who does not manage the document that it does not exist,
# so the agent cannot tell the two apart from the code alone.
_NOT_MANAGED = (
    "ICS answers this both for a document that does not exist and for one you do "
    "not manage: only an owner of the document, an owner of its project or an "
    "administrator switches its semantic index. Nothing was changed."
)
_HINTS = {
    "asset_not_found": _NOT_MANAGED,
    # A 404 without an ICS code comes from the router: the endpoint is missing.
    "not_found": (
        "This ICS does not have the switch: it needs an ICS with the search by "
        "meaning (ADR-0036). Nothing was changed."
    ),
}


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="ics_asset_set_semantic_index",
        title="Switch a document off or on in the search by meaning",
        description=(
            "Takes one document out of the search by meaning (`enabled=false`) or back "
            "into it (`enabled=true`). Off: ICS deletes the document's passages and "
            "vectors and sends no more of its text to the embedding provider; "
            "`ics_assets_search` still finds it by words. On: ICS indexes it again in "
            "the background. An owner of the document, an owner of its project or an "
            "administrator; anyone else gets `asset_not_found`. Switching off deletes "
            "index data, so it follows the session mode and `confirm` "
            "(`ics_help('confirm')`); switching on does not ask. Idempotent: `noop` "
            "is true when the state was already the one asked for."
        ),
        annotations=DESTRUCTIVE_IDEMP,
    )
    @map_ics_errors(hints=_HINTS)
    async def ics_asset_set_semantic_index(
        ctx: Context,
        slug_or_id: str,
        enabled: Annotated[
            bool,
            Field(description="false takes the document out of the search by meaning, true back."),
        ],
        confirm: M.ConfirmFlag = None,
    ) -> dict[str, Any]:
        # Only switching off deletes anything, so only it asks. An explicit
        # `confirm=false` refuses either way (argument > session mode).
        if not enabled or confirm is False:
            preview = await confirm_or_skip(
                ctx,
                action="enable_semantic_index" if enabled else "disable_semantic_index",
                target=slug_or_id,
                confirm=confirm,
                mode=get_mode(ctx),
            )
            if preview is not None:
                return preview
        asset_id = await resolve_id_cached(ctx, slug_or_id)
        result: dict[str, Any] = await runtime.require_ics().put_json(
            f"/api/assets/{asset_id}/semantic-index", {"enabled": enabled}
        )
        return result
