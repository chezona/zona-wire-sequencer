# UART 8N1 receive on pin 0. 434 core cycles per bit.
# Matches the retained gate-tested receiver image. Reverse the RESULT byte bits for UART.
WAITMATCH count=868 mask=1 value=0
WAIT count=216
SAMPLE
JMATCH mask=1 value=0 target=5
HALT
WAIT count=432
CAPBIT pin=0
WAIT count=433
CAPBIT pin=0
WAIT count=433
CAPBIT pin=0
WAIT count=433
CAPBIT pin=0
WAIT count=433
CAPBIT pin=0
WAIT count=433
CAPBIT pin=0
WAIT count=433
CAPBIT pin=0
WAIT count=433
CAPBIT pin=0
WAIT count=433
SAMPLE
JMATCH mask=1 value=1 target=25
HALT
PUBLISH
HALT
