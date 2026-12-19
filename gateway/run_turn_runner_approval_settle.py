"""Tell the chat when an exec-approval prompt times out (messaging platforms).

``approval.gateway_wait._await_gateway_decision`` calls ``entry.settle(reason)`` once the
wait ends. Only the TUI registered such a hook, so on Telegram / Slack / WhatsApp a card whose
timer ran out kept live buttons and the user never learned the command did NOT run. The turn
runner registers the hook here right after the prompt was delivered. When a mirrored approval
transport answers first, the same card is marked answered.

Best-effort by design: a failed notice is logged at debug — the approval already resolved as
"no", and nothing here may block the agent thread.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Optional

from agent.i18n import t
from gateway.platforms.base import fit_prefix
from gateway.platforms.base_exec_approval import (
    approval_timeout_seconds, ea_default_reason_text, ea_reason_label_text, format_approval_timed_out_notice)

logger = logging.getLogger(__name__)


def register_timeout_notice(
    runner, approval_data: dict, *, command: str, card_message_id: Optional[str]) -> None:
    """Arm a settle hook that posts the timed-out notice for ``approval_data['request_id']``.

    ``runner`` is the ``TurnRunner`` (for ``_ctx`` and ``_schedule``); ``card_message_id`` is the
    delivered BUTTON card's id when the adapter returned one, so the card itself is edited in place
    (which also drops its buttons). The plain-text prompt passes ``None``: it has no buttons to
    drop and rewriting it would erase the record of what was asked. ``command`` is the
    already-redacted command shown to the user. The notice is skipped when the run is no longer
    current (``ctx._run_still_current``). A mirrored transport's answer marks the card answered.
    """
    from approval.gate import ANSWERED_BY_TRANSPORT, observe_gateway_answer, register_gateway_settle

    request_id = approval_data.get("request_id")
    session_key = runner._ctx.session_key or ""
    if not request_id or not session_key:
        return
    timeout_s = approval_data.get("timeout_s")
    if timeout_s is None:
        timeout_s = approval_timeout_seconds()
    flagged = approval_data.get("description") or ea_default_reason_text()

    def settle(reason: str) -> None:
        if reason != "timeout":
            return  # answered / interrupted / notify_failed already produced their own feedback
        # Same guard as every other late notice in TurnRunner: after /stop, /new or a restart the
        # turn is over and this chat belongs to a newer run — do not edit or post into it.
        still_current = getattr(runner._ctx, "_run_still_current", None)
        if callable(still_current) and not still_current():
            return
        runner._schedule(
            _post_timeout_notice(runner._ctx, command, card_message_id, timeout_s, flagged),
            "Approval timeout notice scheduling error")

    def answered(reason: str, choice: Optional[str], answered_by: Optional[str],
                 answered_via: Optional[str]) -> None:
        # A mirrored approval transport answered first: the card's buttons already resolve nothing
        # (its request left the queue), so mark the card answered instead of leaving it looking live.
        if reason != "resolved" or choice is None or answered_by != ANSWERED_BY_TRANSPORT:
            return
        still_current = getattr(runner._ctx, "_run_still_current", None)
        if callable(still_current) and not still_current():
            return
        runner._schedule(
            _post_transport_answer_notice(runner._ctx, command, card_message_id, choice, answered_via),
            "Approval transport answer notice scheduling error")

    register_gateway_settle(session_key, request_id, settle)
    observe_gateway_answer(session_key, request_id, answered)


async def _post_timeout_notice(
        ctx, command: str, card_message_id: Optional[str], timeout_s: int, reason: str = "") -> None:
    from gateway.run import _interim_metadata

    from gateway.bot_peer_notices import automatic_notices_allowed

    adapter = ctx._status_adapter
    if not automatic_notices_allowed(getattr(ctx, "source", None)):
        return
    notice = format_approval_timed_out_notice(timeout_s)
    metadata = _interim_metadata(ctx._status_thread_metadata)
    try:
        # Plain markdown, not the card's platform markup: ``edit_message`` re-formats it itself.
        if card_message_id and await _edit_card(adapter, ctx._status_chat_id, card_message_id, notice, command, reason):
            return
        await adapter.send(ctx._status_chat_id, notice, metadata=metadata)
    except Exception:
        logger.debug("Approval timeout notice failed", exc_info=True)


def _transport_answer_text(choice: str, transport: Optional[str] = None) -> str:
    """The confirmation ``/approve`` or ``/deny`` would have posted for *choice*, plus which transport
    answered, so a group chat can tell a phone answer from someone's ``/approve``."""
    notice = t("gateway.deny.denied_singular") if choice == "deny" else t(f"gateway.approve.{choice}_singular")
    if not transport:
        return notice
    return f"{notice}\n{t('gateway.exec_approval.answered_via', transport=transport)}"


async def _post_transport_answer_notice(ctx, command: str, card_message_id: Optional[str], choice: str,
                                        transport: Optional[str] = None) -> None:
    from gateway.run import _interim_metadata

    from gateway.bot_peer_notices import automatic_notices_allowed

    adapter = ctx._status_adapter
    if not automatic_notices_allowed(getattr(ctx, "source", None)):
        return
    notice = _transport_answer_text(choice, transport)
    try:
        if not (card_message_id and await _edit_card(adapter, ctx._status_chat_id, card_message_id, notice, command)):
            await adapter.send(ctx._status_chat_id, notice, metadata=_interim_metadata(ctx._status_thread_metadata))
    except Exception:
        logger.debug("Approval transport answer notice failed", exc_info=True)
    # Typing was paused when the approval was sent; the /approve and /deny paths resume it too.
    try:
        adapter.resume_typing_for_chat(ctx._status_chat_id)
    except Exception:
        logger.debug("resume_typing_for_chat after a transport answer failed", exc_info=True)


def _timed_out_card_body(adapter, chat_id: str, notice: str, command: str, reason: str = "") -> str:
    """The notice plus the reason and command, which are now the card's only record of the request. It must fit one
    message in the platform's own units (Telegram counts UTF-16), or the edit is truncated in
    place behind a dangling "(1/N)" and keeps streaming-preview state. A run of backticks in the
    command would close the card's fence and let the platform's formatter rewrite, and grow,
    the rest, so it is split with zero-width spaces (which also ride along in a copy)."""
    command, reason = (re.sub(r"`{3,}", lambda run: "\u200b".join(run.group()), s) for s in (command, reason))
    measure, suffix = adapter.message_len_fn_for_chat(chat_id), "..."
    if reason:  # capped like the card's own reason, so the command keeps most of the budget
        notice = f"{notice}\n{ea_reason_label_text()}: {fit_prefix(reason, 500, measure, suffix)}"
    frame = measure(t("gateway.exec_approval.timed_out_card_body", notice=notice, command=""))
    budget = adapter.max_message_length_for_chat(chat_id) - frame - measure(suffix)
    return t("gateway.exec_approval.timed_out_card_body", notice=notice,
             command=fit_prefix(command, max(0, budget), measure, suffix))


async def _edit_card(adapter, chat_id: str, message_id: str, notice: str, command: str, reason: str = "") -> bool:
    """Edit the card in place to the timed-out body; False sends the notice as a new message.
    Platforms whose edit replaces the markup drop the buttons here; Discord's edit keeps them,
    and its card's settle observer removes them."""
    edit: Optional[Callable[..., Any]] = getattr(adapter, "edit_message", None)
    if edit is None:
        return False
    try:
        # No later preview will replace a timeout that the adapter drops for pacing.
        body = _timed_out_card_body(adapter, chat_id, notice, command, reason)
        result = await edit(chat_id, message_id, body, finalize=True)
    except Exception:
        logger.debug("Approval card edit failed; sending the notice as a new message", exc_info=True)
        return False
    raw = getattr(result, "raw_response", None)
    return bool(getattr(result, "success", False)) and not (isinstance(raw, dict) and raw.get("skipped"))
