"""TwiML generation for the outbound call.

The call is answered straight into a bidirectional media stream. ``<Connect>``
is used rather than ``<Start>`` because we need to *send* audio back, not merely
observe the call, and because ``<Connect>`` keeps the call alive for the life of
the stream.

Scenario and call identifiers travel as ``<Parameter>`` elements so the
WebSocket handler knows which call it is serving without any shared mutable
state between the HTTP and WebSocket layers.
"""

from __future__ import annotations

from xml.sax.saxutils import quoteattr


def stream_twiml(*, websocket_url: str, call_id: str, scenario_id: str, run_id: str) -> str:
    """Build the TwiML that connects the answered call to our media stream."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        "<Connect>"
        f"<Stream url={quoteattr(websocket_url)}>"
        f'<Parameter name="call_id" value={quoteattr(call_id)} />'
        f'<Parameter name="scenario_id" value={quoteattr(scenario_id)} />'
        f'<Parameter name="run_id" value={quoteattr(run_id)} />'
        "</Stream>"
        "</Connect>"
        "</Response>"
    )
