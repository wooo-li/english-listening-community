"""Allowlist numerical audio properties and known codecs, never stream metadata."""


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _format(raw):
    raw = _mapping(raw)
    keys = ("content_type", "codec_type", "sample_rate", "bit_depth", "channels", "bit_rate")
    return {key: raw[key] for key in keys if key in raw} or None


def audio_snapshot(raw, player_id):
    stream = _mapping(_mapping(raw.get("current_item")).get("streamdetails"))
    chain = _mapping(stream.get("audio_processing"))
    processing = _mapping(chain.get("queue_processing"))
    outputs = chain.get("outputs")
    output = None
    if isinstance(outputs, list):
        for row in outputs[:32]:
            ids = _mapping(row).get("player_ids")
            if isinstance(ids, list) and player_id in ids:
                output = _format(row.get("output_format"))
                break
    flow = raw.get("flow_mode")
    return {"flow": flow if type(flow) is bool else None,
            "source": _format(stream.get("audio_format")),
            "pcm": _format(processing.get("pcm_format")),
            "processing_speed": processing.get("playback_speed"),
            "output": output}
