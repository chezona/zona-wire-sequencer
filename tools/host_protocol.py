"""Host framing for the candidate sampled mode-0 serial loader."""
def crc8(data):
    crc=0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc=((crc<<1)^0x07 if crc&0x80 else crc<<1)&255
    return crc

def frame(command, payload=b''):
    sizes={1:1,2:5,3:0,4:1,5:0,6:3,7:1}
    if command not in sizes or len(payload)!=sizes[command]:
        raise ValueError('invalid command/payload length')
    request=bytes([command])+bytes(payload)
    response={4:4,5:2,7:2}.get(command,0)
    return request+bytes([crc8(request)])+bytes(response)
