"""Publish a feed image or story through the official Instagram Graph API.

The API needs a public HTTPS image URL. It does not accept a local file.
A new account should be posted by hand for the first two weeks. Turn this
on only after the professional account, Facebook Page, and Meta app exist.
"""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .content import Piece

GRAPH_VERSION = "v21.0"


class PublishError(RuntimeError):
    pass


def _post_form(url: str, fields: dict[str, str], transport) -> dict:
    if transport is not None:
        return transport(url, fields)
    data = urlencode(fields).encode()
    req = Request(url, data=data, method="POST")
    try:
        with urlopen(req, timeout=30) as res:
            return json.loads(res.read().decode())
    except HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise PublishError(f"Instagram API {exc.code}: {detail}") from exc
    except URLError as exc:
        raise PublishError(f"Instagram API unreachable: {exc.reason}") from exc


def publish_piece(
    piece: Piece,
    *,
    image_url: str,
    user_id: str | None = None,
    token: str | None = None,
    dry_run: bool | None = None,
    transport=None,
    version: str = GRAPH_VERSION,
) -> dict:
    """Create a media container and publish it. Dry-run does not call the network."""
    user_id = (user_id or os.getenv("IG_USER_ID") or "").strip()
    token = (token or os.getenv("IG_ACCESS_TOKEN") or "").strip()
    if dry_run is None:
        dry_run = os.getenv("POLAR_IG_DRY_RUN", "1").strip() != "0"

    if not image_url or not image_url.startswith("https://"):
        raise PublishError("Instagram needs a public https image URL")

    fields = {
        "image_url": image_url,
        "caption": piece.caption,
        "access_token": token or "dry-run",
    }
    if piece.kind == "story":
        fields["media_type"] = "STORIES"

    if dry_run or not user_id or not token:
        return {
            "dry_run": True,
            "id": piece.id,
            "kind": piece.kind,
            "image_url": image_url,
            "caption": piece.caption,
            "would_post": bool(user_id and token and not dry_run),
        }

    base = f"https://graph.facebook.com/{version}/{user_id}"
    created = _post_form(f"{base}/media", fields, transport)
    creation_id = str(created.get("id") or "")
    if not creation_id:
        raise PublishError(f"Instagram did not return a container id: {created}")
    published = _post_form(
        f"{base}/media_publish",
        {"creation_id": creation_id, "access_token": token},
        transport,
    )
    media_id = str(published.get("id") or "")
    if not media_id:
        raise PublishError(f"Instagram did not publish the container: {published}")
    return {
        "dry_run": False,
        "id": piece.id,
        "kind": piece.kind,
        "creation_id": creation_id,
        "media_id": media_id,
    }
