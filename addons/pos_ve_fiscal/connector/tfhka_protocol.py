"""Minimal TFHKA direct-protocol codec used by the local Windows bridge."""

STX = 0x02
ENQ = 0x05
ETX = 0x03
ACK = 0x06
NAK = 0x15
ETB = 0x17
EOT = 0x04


class ProtocolError(Exception):
    pass


class DeviceRejected(ProtocolError):
    pass


class DeviceTimeout(ProtocolError):
    pass


def encode_data(data, encoding="cp850"):
    if not isinstance(data, str) or not data:
        raise ProtocolError("DATA must be a non-empty string.")
    raw = data.encode(encoding, errors="replace")
    if any(byte in (STX, ETX) for byte in raw):
        raise ProtocolError("DATA contains a reserved framing byte.")
    return raw


def lrc(data):
    value = ETX
    for byte in data:
        value ^= byte
    return value


def frame(data, encoding="cp850"):
    raw = encode_data(data, encoding=encoding)
    return bytes([STX]) + raw + bytes([ETX, lrc(raw)])


def validate_frame(frame_bytes):
    if len(frame_bytes) < 4 or frame_bytes[0] != STX:
        raise ProtocolError("Invalid response frame.")
    try:
        etx_index = frame_bytes.index(ETX, 1)
    except ValueError as error:
        raise ProtocolError("Response frame has no ETX.") from error
    if etx_index != len(frame_bytes) - 2:
        raise ProtocolError("Unexpected bytes after ETX.")
    data = frame_bytes[1:etx_index]
    if frame_bytes[-1] != lrc(data):
        raise ProtocolError("Response LRC mismatch.")
    return data
