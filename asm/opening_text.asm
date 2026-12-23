; Bank 5 opening dialogue and bank 1 captions/title share the upload-state helper.
; Interrupts stay disabled while replacing the upper PRG window or CHR data.
.org $6B00
JSR $D6EE
PHP
PHA
TXA
PHA
TYA
PHA
LDA #$01
STA $6F01
JSR save_opening_state
LDA $6707
STA $00
LDA $6708
STA $01
LDA $6706
JSR $6103
LDY #$00
copy_opening_tables:
LDA ($00),Y
STA $6800,Y
INY
BNE copy_opening_tables
INC $01
copy_opening_bottom:
LDA ($00),Y
STA $6900,Y
INY
BNE copy_opening_bottom
INC $01
copy_opening_strings:
LDA ($00),Y
STA $6E00,Y
INY
BNE copy_opening_strings
INC $01
LDA #$00
STA $04
JSR $6106
JMP restore_opening_state

.org $6B50
; The shared screen clear calls this only after removing the old title picture.
PHP
PHA
LDA $6F1B
CMP #$06
BNE title_font_inactive
TXA
PHA
TYA
PHA
JSR save_opening_state
LDA #$1F
STA $04
JSR $6100
JMP restore_opening_state
title_font_inactive:
PLA
PLP
RTS

.org $6B80
; The original exit clears the picture first, then restores its font page.
JSR $8020
PHP
PHA
TXA
PHA
TYA
PHA
LDA $6F01
BEQ opening_not_loaded
JSR save_opening_state
LDA #$00
STA $04
STA $6F01
JSR $6100
JMP restore_opening_state
opening_not_loaded:
PLA
TAY
PLA
TAX
PLA
PLP
RTS

.org $6C40
JSR $8005
PHP
PHA
TXA
PHA
TYA
PHA
JSR save_opening_state
LDA #$1F
STA $04
JSR $6100
JSR load_title_font
JMP restore_opening_state

.org $6C80
JSR intro_byte
STA $05
intro_upload_tile:
JSR intro_byte
PHA
LSR A
LSR A
LSR A
LSR A
STA $2006
PLA
ASL A
ASL A
ASL A
ASL A
STA $2006
LDX #$08
intro_upload_plane:
JSR intro_byte
STA $2007
DEX
BNE intro_upload_plane
LDA $00
SEC
SBC #$08
STA $00
BCS intro_second_plane
DEC $01
intro_second_plane:
LDX #$08
intro_duplicate_plane:
JSR intro_byte
STA $2007
DEX
BNE intro_duplicate_plane
DEC $05
BNE intro_upload_tile
RTS

.org $6CC0
ASL A
TAY
LDA $6E01,Y
PHA
LDA $6E00,Y
TAY
PLA
RTS

.org $6CCC
load_title_font:
LDA $6DF0
STA $00
LDA $6DF1
STA $01
LDA $6DEF
JSR $6103
LDY #$00
copy_title_prefab:
LDA ($00),Y
STA $6E00,Y
INY
BPL copy_title_prefab
LDA $00
CLC
ADC #$80
STA $00
BCC title_prefab_ready
INC $01
title_prefab_ready:
JSR $6440
LDA #$06
STA $6F1B
RTS

.org $6D50
LDX #$00
STX $21
PHP
PHA
TXA
PHA
TYA
PHA
JSR save_opening_state
LDA $1E
CLC
ADC #$01
STA $6F1B
LDA $1E
ASL A
CLC
ADC $1E
TAX
LDA $6DE1,X
STA $00
LDA $6DE2,X
STA $01
LDA $6DE0,X
JSR $6103
LDA #$1F
LDX #$05
intro_select_page:
STA $A000
LSR A
DEX
BNE intro_select_page
LDA $2002
LDA #$08
STA $2006
LDA #$00
STA $2006
LDX #$7F
intro_clear_tile:
LDY #$10
intro_clear_byte:
STA $2007
DEY
BNE intro_clear_byte
DEX
BNE intro_clear_tile
LDY #$00
intro_copy_pairs:
LDA ($00),Y
STA $6E00,Y
INY
BPL intro_copy_pairs
LDA $00
CLC
ADC #$80
STA $00
BCC intro_pairs_ready
INC $01
intro_pairs_ready:
JSR $6C80
JMP restore_opening_state
intro_byte:
LDY #$00
LDA ($00),Y
INC $00
BNE intro_byte_ready
INC $01
intro_byte_ready:
RTS

.org $6D00
JSR $84A3
PHP
PHA
TXA
PHA
TYA
PHA
LDA $A7
CMP #$FD
BNE caption_done
LDA $A6
CMP #$1C
BNE caption_done
LDA $A9
BNE caption_done
LDX $0339
LDY #$00
copy_caption_queue:
LDA $6EE0,Y
STA $033A,X
INX
INY
CPY #$12
BNE copy_caption_queue
STX $0339
LDA #$00
STA $033A,X
caption_done:
PLA
TAY
PLA
TAX
PLA
PLP
RTS

.org $6BC0
; A = lower tile, Y = upper tile, as required by the original queue builder.
PHA
LDA $A7
CMP #$FD
BNE original_opening_glyph
LDA $A6
CMP #$1C
BNE original_opening_glyph
PLA
TAY
LDA $6900,Y
PHA
LDA $6800,Y
TAY
PLA
RTS
original_opening_glyph:
PLA
JMP $ADB2

.org $6C00
save_opening_state:
LDA #$00
STA $2000
STA $2001
LDX #$0A
save_opening_zp:
LDA $00,X
STA $6F20,X
DEX
BPL save_opening_zp
RTS
restore_opening_state:
LDA $1B
LDX #$05
restore_opening_chr:
STA $A000
LSR A
DEX
BNE restore_opening_chr
LDA $1C
JSR $6103
LDX #$0A
restore_opening_zp:
LDA $6F20,X
STA $00,X
DEX
BPL restore_opening_zp
JSR $833A
LDA $18
STA $2001
PLA
TAY
PLA
TAX
PLA
PLP
RTS
