"""Constructor compatibility for integrations that still pass a raw client."""


def legacy_playback(client):
    from .ma_playback import MusicAssistantPlayback
    return MusicAssistantPlayback(client)
