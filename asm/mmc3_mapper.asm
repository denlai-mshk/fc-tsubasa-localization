.org $6260
mapper:
LDX $93
BEQ available
RTS
available:
LDX #$05
STX $93
STA $62FE
TAX
AND #$60
ORA #$9F
STA $9F
TXA
AND #$60
BEQ control
CMP #$20
BNE not_chr0
JMP chr0
not_chr0:
CMP #$40
BNE prg
JMP chr1

prg:
LDA $62FE
AND #$10
BNE unsupported
LDA $62FE
AND #$0F
ASL A
TAY
LDA #$47
STA $8000
STY $8001
INY
LDA #$46
STA $8000
STY $8001
JMP finish

control:
LDA $62FE
AND #$1E
CMP #$1A
BNE unsupported
LDA $62FE
AND #$01
STA $A000
JMP finish

finish:
LDA #$01
STA $93
LDA $62FE
TAX
LDY #$FF
LSR A
LSR A
LSR A
LSR A
LSR A
DEC $93
RTS

unsupported:
LDA #$E1
STA $62FF
failed:
JMP failed

chr0:
LDX #$40
BNE chr
chr1:
LDX #$42
chr:
LDA $62FE
AND #$1F
ASL A
ASL A
TAY
chr_loop:
STX $8000
STY $8001
INY
; R0/R1 advance 2 KiB; R2-R5 advance 1 KiB.
CPX #$42
BCS chr_next_register
INY
chr_next_register:
INX
CPX #$42
BEQ finish
CPX #$46
BNE chr_loop
JMP finish
