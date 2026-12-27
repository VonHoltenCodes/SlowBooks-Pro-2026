"""What the access log leaves out.

Uvicorn writes one line per request, address and all, and that file is read
by whoever keeps the log and, as its last lines, by a support request. Three
kinds of page are opened by the token in their address alone: a customer's
payment page, an employee's portal and a print page. Their lines say which
kind of page was asked for, and not which one.
"""

import logging
import re

_TOKEN_PATH = re.compile(r"(/(?:pay|portal|print)/)[^/?\s]+")


def masked(path: str) -> str:
    """The address as the log keeps it."""
    address, mark, query = path.partition("?")
    if "/api/" in address:
        return path
    return _TOKEN_PATH.sub(r"\1[link]", address, count=1) + mark + query


def mask_token_addresses(record):
    # Uvicorn's third access-log argument is the path with its query string.
    args = record.args
    if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
        kept = masked(args[2])
        if kept != args[2]:
            record.args = (*args[:2], kept, *args[3:])
    return True


logging.getLogger("uvicorn.access").addFilter(mask_token_addresses)
