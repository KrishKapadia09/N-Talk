import aiohttp
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_session: Optional[aiohttp.ClientSession] = None

def get_http_session() -> aiohttp.ClientSession:
    """Get or create the global shared aiohttp ClientSession."""
    global _session
    if _session is None or _session.closed:
        logger.info("Initializing global shared aiohttp ClientSession")
        _session = aiohttp.ClientSession()
    return _session

async def close_http_session():
    """Close the global shared aiohttp ClientSession on application shutdown."""
    global _session
    if _session is not None and not _session.closed:
        logger.info("Closing global shared aiohttp ClientSession")
        await _session.close()
        _session = None
