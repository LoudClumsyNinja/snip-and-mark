"""Microsoft Store in-app consumable Tip Jar integration via WinRT StoreContext."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from typing import Any
import uuid

from snip_and_mark.platform.win_startup import is_running_as_msix

_logger = logging.getLogger("snip_and_mark")


@dataclass(frozen=True)
class StorePurchaseOutcome:
    succeeded: bool
    status: str
    message: str


def is_store_id_configured(store_id: str) -> bool:
    """Return True if a Partner Center Add-on Store ID has been populated."""
    cleaned = (store_id or "").strip()
    return bool(cleaned and not cleaned.upper().startswith("YOUR_"))


def _initialize_store_context_hwnd(store_context: Any, hwnd: int) -> None:
    if not hwnd:
        return
    try:
        from winrt.runtime.interop import initialize_with_window

        initialize_with_window(store_context, int(hwnd))
    except Exception as exc:
        _logger.warning("Failed to attach HWND to StoreContext: %s", exc)


async def _purchase_and_fulfill(store_context: Any, store_id: str) -> StorePurchaseOutcome:
    from winrt.windows.services.store import StoreConsumableStatus, StorePurchaseStatus

    result = await store_context.request_purchase_async(store_id)
    status = result.status

    if status == StorePurchaseStatus.NOT_PURCHASED:
        return StorePurchaseOutcome(
            False,
            "cancelled",
            "Checkout was cancelled — no charge was made.",
        )

    if status in (StorePurchaseStatus.SUCCEEDED, StorePurchaseStatus.ALREADY_PURCHASED):
        fulfill = await store_context.report_consumable_fulfillment_async(
            store_id, 1, uuid.uuid4()
        )
        if fulfill.status != StoreConsumableStatus.SUCCEEDED:
            _logger.warning(
                "Consumable fulfillment status for %s: %s (ext=%s)",
                store_id,
                fulfill.status,
                getattr(fulfill, "extended_error", None),
            )
        return StorePurchaseOutcome(
            True,
            "succeeded",
            "Thank you so much for supporting Zack's college fund!",
        )

    ext = getattr(result, "extended_error", None)
    _logger.warning("Store purchase failed for %s: status=%s ext=%s", store_id, status, ext)
    if status == StorePurchaseStatus.NETWORK_ERROR:
        return StorePurchaseOutcome(
            False,
            "network_error",
            "Microsoft Store checkout could not connect. Please check your internet connection.",
        )
    return StorePurchaseOutcome(
        False,
        "error",
        "Microsoft Store checkout could not be completed right now. Ugift above is always available!",
    )


def purchase_consumable_tip(store_id: str, hwnd: int) -> StorePurchaseOutcome:
    """Launch Microsoft Store Checkout for a 1-click consumable tip add-on."""
    if not is_running_as_msix():
        return StorePurchaseOutcome(
            False,
            "not_packaged",
            "Tip Jar via Microsoft Store Checkout is active in the Microsoft Store version. "
            "You can still contribute directly via Ugift above with zero fees!",
        )

    if not is_store_id_configured(store_id):
        return StorePurchaseOutcome(
            False,
            "not_configured",
            "Store Tip Jar add-on IDs have not been linked in Partner Center yet. "
            "Ugift above is ready now!",
        )

    try:
        from winrt.runtime import ApartmentType, init_apartment, uninit_apartment
        from winrt.windows.services.store import StoreContext
    except Exception as exc:
        _logger.warning("WinRT Store SDK unavailable: %s", exc)
        return StorePurchaseOutcome(
            False,
            "sdk_unavailable",
            "Microsoft Store checkout service is unavailable on this system.",
        )

    apt_initialized = False
    try:
        try:
            init_apartment(ApartmentType.MULTI_THREADED)
            apt_initialized = True
        except Exception:
            apt_initialized = False

        ctx = StoreContext.get_default()
        _initialize_store_context_hwnd(ctx, hwnd)
        return asyncio.run(_purchase_and_fulfill(ctx, store_id))
    except Exception as exc:
        _logger.warning("Unexpected Store checkout error for %s: %s", store_id, exc)
        return StorePurchaseOutcome(
            False,
            "exception",
            "Could not open Microsoft Store checkout. You can use Ugift above anytime!",
        )
    finally:
        if apt_initialized:
            try:
                uninit_apartment()
            except Exception:
                pass
