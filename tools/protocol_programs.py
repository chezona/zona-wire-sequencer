"""Unrolled protocol examples for the generic eight-opcode engine.
Pin7 marks a selected observed response before HALT releases outputs.
"""
from tools.engine_contract import Instruction as I, validate

def spi_program(byte, half=4):
    if not 0<=byte<=255 or half<3:raise ValueError('byte or half-period')
    p=[I('DRIVE',mask=11,direction=11,value=8)]
    for bit in range(7,-1,-1):
        p += [I('DRIVE',mask=11,direction=11,value=((byte>>bit)&1)<<1),
              I('WAIT',count=half-1),I('DRIVE',mask=1,direction=1,value=1),
              I('SAMPLE'),I('WAIT',count=half-2)]
    p += [I('DRIVE',mask=9,direction=9,value=8)]
    branch=len(p)
    p += [I('JMATCH',mask=4,value=4,target=branch+2),I('HALT'),
          I('DRIVE',mask=128,direction=128,value=128),I('HALT')]
    validate(p);return p

def i2c_program(byte, half=6, timeout=128):
    if not 0<=byte<=255 or half<4:raise ValueError('byte or half-period')
    p=[I('OD',mask=3,value=3),I('DRIVE',mask=3,direction=3,value=3),
       I('WAITMATCH',mask=3,value=3,count=timeout),
       I('DRIVE',mask=2,direction=2,value=0),I('WAIT',count=1)]
    for bit in range(7,-1,-1):
        p += [I('DRIVE',mask=3,direction=3,value=((byte>>bit)&1)<<1),
              I('WAIT',count=half-1),I('DRIVE',mask=1,direction=1,value=1),
              I('WAITMATCH',mask=1,value=1,count=timeout),I('WAIT',count=half-2)]
    p += [I('DRIVE',mask=3,direction=3,value=2),I('WAIT',count=half-1),
          I('DRIVE',mask=1,direction=1,value=1),I('WAITMATCH',mask=1,value=1,count=timeout),
          I('SAMPLE'),I('WAIT',count=half-3),I('DRIVE',mask=1,direction=1,value=0),
          I('DRIVE',mask=2,direction=2,value=0),I('WAIT',count=1),
          I('DRIVE',mask=1,direction=1,value=1),I('WAITMATCH',mask=1,value=1,count=timeout),
          I('WAIT',count=half-2),I('DRIVE',mask=2,direction=2,value=2)]
    branch=len(p)
    p += [I('JMATCH',mask=2,value=0,target=branch+2),I('HALT'),
          I('DRIVE',mask=128,direction=128,value=128),I('HALT')]
    validate(p);return p

def i2c_write_program(address, data, half=6, timeout=128):
    """7-bit-address write with STOP on the first NACK; no repeated START.

    Loop register1 starts at 8 for every byte; register0 shifts MSB first.
    Pin7 marks all-ACK completion. WAITMATCH bounds every released clock.
    """
    data=list(data)
    if not 0<=address<128 or half<4 or not data or any(not 0<=byte<=255 for byte in data):
        raise ValueError('address, data or half-period')
    p=[I('OD',mask=3,value=3),
       I('WAITMATCH',mask=3,value=3,count=timeout),
       I('DRIVE',mask=2,direction=2,value=0),I('WAIT',count=half-1)]
    nack_branches=[]
    bytes_to_send=[address<<1]+data
    for index,byte in enumerate(bytes_to_send):
        p += [I('LDI',value=byte),I('LDI',register=1,value=8)]
        loop=len(p)
        p += [I('DRIVE',mask=1,direction=1,value=0),I('SHIFT',pin=1,msb=1),
              I('WAIT',count=half-2),I('DRIVE',mask=1,direction=1,value=1),
              I('WAITMATCH',mask=1,value=1,count=timeout),I('WAIT',count=half-3),
              I('DJNZ',register=1,target=loop),
              I('DRIVE',mask=3,direction=3,value=2),I('WAIT',count=half-1),
              I('DRIVE',mask=1,direction=1,value=1),I('WAITMATCH',mask=1,value=1,count=timeout),
              I('SAMPLE'),I('WAIT',count=half-3),I('DRIVE',mask=1,direction=1,value=0)]
        if index<len(bytes_to_send)-1:
            nack_branches.append(len(p));p.append(I('JMATCH',mask=2,value=2))
    stop=len(p)
    for branch in nack_branches:p[branch]=I('JMATCH',mask=2,value=2,target=stop)
    p += [I('DRIVE',mask=2,direction=2,value=0),I('WAIT',count=half-1),
          I('DRIVE',mask=1,direction=1,value=1),I('WAITMATCH',mask=1,value=1,count=timeout),
          I('WAIT',count=half-2),I('DRIVE',mask=2,direction=2,value=2)]
    branch=len(p)
    p += [I('JMATCH',mask=2,value=2,target=branch+2),
          I('DRIVE',mask=128,direction=128,value=128),I('HALT')]
    validate(p);return p
