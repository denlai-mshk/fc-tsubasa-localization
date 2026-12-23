; Experimental squad-screen hook. Addresses are for the SHA-1-pinned Japan ROM.
; Two existing 32-byte gaps follow the reset-stub JMP and precede the vectors.
.org $BFDA
PHA
LDA $69
CMP #$01
BEQ $BFE5
PLA
JMP $ADB2
PLA
TYA
ASL A
TAY
LDA $FFE8,Y
STA $033D,X
LDA $FFE2,Y
STA $0349,X
INX
INY
JMP $FFDA

.org $FFDA
LDA $FFE8,Y
PHA
LDA $FFE2,Y
TAY
PLA
RTS
; The builder appends six upper-row and six lower-row tile IDs at $FFE4.
