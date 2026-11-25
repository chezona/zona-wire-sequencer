# Mode 0 SPI controller. Byte 0xA5, SCK pin 0, MOSI pin 1, MISO pin 2, CS pin 3.
DRIVE mask=11 direction=11 value=8
DRIVE mask=11 direction=11 value=2
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=11 direction=11 value=0
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=11 direction=11 value=2
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=11 direction=11 value=0
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=11 direction=11 value=0
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=11 direction=11 value=2
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=11 direction=11 value=0
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=11 direction=11 value=2
WAIT count=3
DRIVE mask=1 direction=1 value=1
SAMPLE
WAIT count=2
DRIVE mask=9 direction=9 value=8
JMATCH mask=4 value=4 target=44
HALT
DRIVE mask=128 direction=128 value=128
HALT
