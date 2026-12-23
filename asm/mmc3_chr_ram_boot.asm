.org $A200
LDX #$00
copy_chr_loader:
LDA $A300,X
STA $6300,X
INX
BNE copy_chr_loader
JSR $6300
RTS

.org $6300
; PPU address/data writes are not safe during the hardware power-up interval.
BIT $2002
wait_first_vblank:
BIT $2002
BPL wait_first_vblank
wait_second_vblank:
BIT $2002
BPL wait_second_vblank
LDA #$12
STA $00
LDA #$00
STA $01
next_chr_chunk:
LDA #$47
STA $8000
LDA $00
STA $8001
LDX #$40
LDY $01
map_chr_chunk:
STX $8000
STY $8001
INY
CPX #$42
BCS next_chr_register
INY
next_chr_register:
INX
CPX #$46
BNE map_chr_chunk
LDA $2002
LDA #$00
STA $2006
STA $2006
LDA #$00
STA $02
LDA #$A0
STA $03
LDX #$20
LDY #$00
copy_chr_chunk:
LDA ($02),Y
STA $2007
INY
BNE copy_chr_chunk
INC $03
DEX
BNE copy_chr_chunk
LDA $01
CLC
ADC #$08
STA $01
INC $00
LDA $00
CMP #$22
BNE next_chr_chunk
; Return to the bootstrap only after restoring its switchable PRG bank.
LDA #$47
STA $8000
LDA #$10
STA $8001
RTS
