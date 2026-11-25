# I2C write to 0x52 with bytes 0x12 and 0x37. SCL pin 0, SDA pin 1. External pull-ups required.
OD mask=3 value=3
WAITMATCH count=128 mask=3 value=3
DRIVE mask=2 direction=2 value=0
WAIT count=249
LDI register=0 value=164
LDI register=1 value=8
DRIVE mask=1 direction=1 value=0
SHIFT register=0 pin=1 msb=1
WAIT count=248
DRIVE mask=1 direction=1 value=1
WAITMATCH count=128 mask=1 value=1
WAIT count=247
DJNZ register=1 target=6
DRIVE mask=3 direction=3 value=2
WAIT count=249
DRIVE mask=1 direction=1 value=1
WAITMATCH count=128 mask=1 value=1
SAMPLE
WAIT count=247
DRIVE mask=1 direction=1 value=0
JMATCH mask=2 value=2 target=54
LDI register=0 value=18
LDI register=1 value=8
DRIVE mask=1 direction=1 value=0
SHIFT register=0 pin=1 msb=1
WAIT count=248
DRIVE mask=1 direction=1 value=1
WAITMATCH count=128 mask=1 value=1
WAIT count=247
DJNZ register=1 target=23
DRIVE mask=3 direction=3 value=2
WAIT count=249
DRIVE mask=1 direction=1 value=1
WAITMATCH count=128 mask=1 value=1
SAMPLE
WAIT count=247
DRIVE mask=1 direction=1 value=0
JMATCH mask=2 value=2 target=54
LDI register=0 value=55
LDI register=1 value=8
DRIVE mask=1 direction=1 value=0
SHIFT register=0 pin=1 msb=1
WAIT count=248
DRIVE mask=1 direction=1 value=1
WAITMATCH count=128 mask=1 value=1
WAIT count=247
DJNZ register=1 target=40
DRIVE mask=3 direction=3 value=2
WAIT count=249
DRIVE mask=1 direction=1 value=1
WAITMATCH count=128 mask=1 value=1
SAMPLE
WAIT count=247
DRIVE mask=1 direction=1 value=0
DRIVE mask=2 direction=2 value=0
WAIT count=249
DRIVE mask=1 direction=1 value=1
WAITMATCH count=128 mask=1 value=1
WAIT count=248
DRIVE mask=2 direction=2 value=2
JMATCH mask=2 value=2 target=62
DRIVE mask=128 direction=128 value=128
HALT
