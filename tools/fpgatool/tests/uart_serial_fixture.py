"""Production-divisor stimulus and bit-exact serial checks, shared by native and HDL tests."""
DIVISOR = 868
LEGACY_PAYLOAD = bytes((0x41, 0x41, 0x00, 0xff, 0xa5))
PAYLOAD = LEGACY_PAYLOAD + b'ANANA!'


def frame(value, stop=1):
    return [0] + [(value >> bit) & 1 for bit in range(8)] + [stop]


def stimulus(payload=PAYLOAD):
    segments = [(1, DIVISOR), (0, DIVISOR // 4), (1, 2 * DIVISOR)]
    segments.extend((level, DIVISOR) for level in frame(0x42, stop=0))
    segments.append((1, 12 * DIVISOR))
    for value in payload:
        segments.extend((level, DIVISOR) for level in frame(value))
    segments.append((1, 12 * DIVISOR))
    return segments


def verify_echo(samples, payload=PAYLOAD):
    """Consume every sample, requiring idle-high outside complete frames."""
    assert samples and samples[0] == 1, 'TX must start idle-high'
    starts = []
    i = 0
    while i < len(samples):
        if samples[i] == 1:
            i += 1
            continue
        assert samples[i] == 0, f'invalid TX level at cycle {i}'
        assert len(starts) < len(payload), f'unexpected TX activity at cycle {i}'
        expected = [level for level in frame(payload[len(starts)]) for _ in range(DIVISOR)]
        assert i + len(expected) <= len(samples), f'incomplete frame at cycle {i}'
        assert samples[i:i+len(expected)] == expected, f'frame {len(starts)} has incorrect value or bit timing'
        starts.append(i)
        i += len(expected)
    assert len(starts) == len(payload), (starts, payload)
    assert all(b-a == 10*DIVISOR+1 for a,b in zip(starts, starts[1:])), starts
    end = starts[-1] + 10*DIVISOR if starts else 0
    assert len(samples) - end >= DIVISOR, 'insufficient trailing idle observation'
    return starts
