import asyncio
from collections.abc import Callable
from contextlib import suppress

from ovid_core.read import ResourceReadError

from ovid_ext_documents._native import CancelToken, NativeDocumentError


async def run_native[T](call: Callable[[CancelToken], T]) -> T:
    """Run a native parser in a worker thread and translate its expected failures to `ResourceReadError`.

    When the caller cancels, the token stops the parser at its next check, and the call returns after the parser stops.
    """
    token = CancelToken()
    worker = asyncio.ensure_future(asyncio.to_thread(call, token))
    try:
        await asyncio.wait((worker,))
    except asyncio.CancelledError:
        token.cancel()
        with suppress(NativeDocumentError):
            await worker
        raise

    try:
        return worker.result()
    except NativeDocumentError as error:
        kind, message = error.args
        raise ResourceReadError(kind, message) from None
