; Unified Full-Game HK MMC1/NES 2.0 CHR-RAM boot loader.
; Original bank-0 reset entry is $809B; verified gap starts at $BFDA.
.org $BFDA
LDA #$08
LDX #$05
select_boot_bank:
STA $E000
LSR A
DEX
BNE select_boot_bank
JMP $C000

; Lives at Bank 8 $C000. Copies resident engine & tables into WRAM.
.org $C000
LDA #$00
STA $2000
STA $2001
LDX #$00
copy_loader:
CPX #$A0
BCS skip_p60
LDA $C100,X
STA $6000,X
skip_p60:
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
STA $6800,X
LDA $CA00,X
STA $6900,X
LDA $CB00,X
STA $6A00,X
LDA $CC00,X
STA $6B00,X
LDA $CD00,X
STA $6C00,X
LDA $CE00,X
STA $7300,X
LDA $CF00,X
STA $7400,X
LDA $D000,X
STA $7500,X
LDA $D100,X
STA $7600,X
LDA $D200,X
STA $7700,X
LDA $D300,X
STA $7200,X
LDA $D400,X
STA $7000,X
INX
BNE copy_loader
JMP $6000

; Resident boot + LZSS CHR page uploader in WRAM $6000-$61FF.
; $6200-$625F holds 32 (bank, ptr_lo, ptr_hi) CHR page descriptors.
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
TAX
clear_state:
STA $6D00,X
STA $6E00,X
STA $6F00,X
INX
BNE clear_state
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
BNE keep_chr0_flag
STA $6D0E
keep_chr0_flag:
CMP #$1F
BNE keep_intro_flag
LDA #$00
STA $6F1B
LDA $04
keep_intro_flag:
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

; Bank 13 SRAM save/load menu trampoline ($6082-$609E, strictly before $60A0 save slots!).
; Input: A = mode (0=Save Menu, 1=Load Menu). Preserves $1C; returns menu result in A (Z set!).
.org $6082
call_b13_menu:
STA $73F9
LDA $1C
STA $73F8
LDA #$0D
STA $1C
JSR select_prg
JSR $C000
PHA
LDA $73F8
STA $1C
JSR select_prg
PLA
RTS

.org $6100
JMP upload_page
JMP select_prg
JMP upload_stream

; Snapshot 24-byte packed password ($0620-$0637) to $73E0-$73F7 before Hiragana conversion.
; Hooked from Bank 6 $C72C (replaces LDA #$00 / STA $07).
.org $6109
sram_snap_pw:
LDX #$17
ssp_lp:
LDA $0620,X
STA $73E0,X
DEX
BPL ssp_lp
LDA #$00
STA $07
RTS

; LZSS decompressor using $7800-$7FFF circular history ring.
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
