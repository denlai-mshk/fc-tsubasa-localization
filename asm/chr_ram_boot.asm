; Experimental MMC1/NES 2.0 graphics-RAM loader, not the final MMC3 migration.
; Original bank-0 reset entry is $809B; the verified gap starts at $BFDA.
.org $BFDA
LDA #$08
LDX #$05
select_boot_bank:
STA $E000
LSR A
DEX
BNE select_boot_bank
JMP $C000

; This segment lives at the beginning of added PRG bank 8.
.org $C000
LDA #$00
STA $2000
STA $2001
LDX #$00
copy_loader:
LDA $C100,X
STA $6000,X
LDA $C200,X
STA $6100,X
LDA $C300,X
STA $6200,X
LDA $C400,X
STA $6300,X
LDA $C500,X
STA $6400,X
LDA $C600,X
STA $6500,X
LDA $C700,X
STA $6600,X
LDA $C800,X
STA $6700,X
LDA $C900,X
STA $6B00,X
LDA $CA00,X
STA $6C00,X
LDA $CB00,X
STA $6D00,X
LDA $CC00,X
STA $7000,X
LDA $CD00,X
STA $7100,X
LDA $CE00,X
STA $7200,X
LDA $CF00,X
STA $7300,X
LDA $D000,X
STA $7400,X
LDA $D100,X
STA $7500,X
INX
BNE copy_loader
JMP $6000

; The loader executes in added WRAM while switching the upper PRG window.
; $6200 contains 32 (PRG bank, pointer low, pointer high) descriptors.
.org $6000
LDA #$00
STA $04
boot_next_page:
JSR upload_page
INC $04
LDA $04
CMP #$20
BNE boot_next_page
LDA #$00
LDX #$1B
clear_font_flags:
STA $6F00,X
DEX
BPL clear_font_flags
LDX #$05
restore_chr:
STA $A000
STA $C000
DEX
BNE restore_chr
JSR select_prg
JMP $809B
upload_page:
LDA $04
ASL A
CLC
ADC $04
TAX
LDA $6201,X
STA $00
LDA $6202,X
STA $01
LDA $6200,X
JSR select_prg
upload_stream:
LDA $04
BNE keep_match_font_cache
STA $6F0C
keep_match_font_cache:
CMP #$1F
BNE keep_intro_font_cache
LDA #$00
STA $6F1B
LDA $04
keep_intro_font_cache:
LDX #$05
select_chr_page:
STA $A000
LSR A
DEX
BNE select_chr_page
LDA $2002
LDA #$00
STA $2006
STA $2006
TAY
STA $05
STA $06
LDA #$78
STA $07
JMP next_flags
select_prg:
LDX #$05
select_prg_bit:
STA $E000
LSR A
DEX
BNE select_prg_bit
RTS

.org $6100
JMP upload_page
JMP select_prg
JMP upload_stream

; The last 2 KiB of WRAM is a circular history buffer, not executable code.
.org $6120
next_flags:
JSR read_source
STA $03
LDX #$08
next_token:
LSR $03
BCS reference
JSR read_source
JSR emit_byte
JMP token_finished
reference:
JSR read_source
STA $08
JSR read_source
STA $0A
AND #$07
STA $09
LDA $06
CLC
SBC $08
STA $08
LDA $07
SBC $09
AND #$07
ORA #$78
STA $09
LDA $0A
LSR A
LSR A
LSR A
CMP #$1F
BNE short_reference
JSR read_source
CLC
ADC #$22
JMP length_ready
short_reference:
CLC
ADC #$03
length_ready:
STA $02
copy_reference:
LDA ($08),Y
JSR emit_byte
INC $08
BNE reference_pointer_ready
INC $09
LDA $09
CMP #$80
BNE reference_pointer_ready
LDA #$78
STA $09
reference_pointer_ready:
DEC $02
BNE copy_reference
token_finished:
LDA $05
CMP #$02
BEQ graphics_done
DEX
BNE next_token
JMP next_flags
graphics_done:
RTS
read_source:
LDA ($00),Y
INC $00
BNE source_ready
INC $01
source_ready:
RTS
emit_byte:
STA $2007
STA ($06),Y
INC $06
BNE emitted
INC $07
LDA $07
CMP #$80
BNE emitted
LDA #$78
STA $07
INC $05
emitted:
RTS
