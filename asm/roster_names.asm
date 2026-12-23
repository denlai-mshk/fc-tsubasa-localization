; The squad initializer disables rendering before replacing physical font page 0.
; Its sole Start-button exit restores the original page before returning.
.org $6300
JSR $8020
LDA #$01
STA $6F00
JSR $6340
JMP $C875

.org $6310
PLA
PLA
PHP
PHA
LDA #$00
STA $6F00
JSR $6340
PLA
PLP
RTS

.org $6328
JSR $82FF
PHP
PHA
LDA $6F0C
BEQ match_font_inactive
LDA #$00
STA $6F0C
JSR $6340
match_font_inactive:
PLA
PLP
JMP $8392

.org $6340
PHP
PHA
TXA
PHA
TYA
PHA
LDA #$00
STA $2000
STA $2001
LDX #$0A
save_zero_page:
LDA $00,X
STA $6F10,X
DEX
BPL save_zero_page
LDA #$00
STA $04
JSR $6100
LDA $6F00
BNE load_packet
JMP restore_hardware
load_packet:
LDX #$00
LDA $06DE
BEQ profile_selected
LDX #$03
profile_selected:
LDA $6701,X
STA $00
LDA $6702,X
STA $01
LDA $6700,X
JSR $6103
LDA #$00
STA $02
LDA #$68
STA $03
LDX #$03
LDY #$00
copy_name_page:
LDA ($00),Y
STA ($02),Y
INY
BNE copy_name_page
INC $01
INC $03
DEX
BNE copy_name_page
JSR upload_font
LDA $6F00
CMP #$02
BNE restore_hardware
JSR load_lineup_labels
restore_hardware:
LDA $1B
LDX #$05
restore_chr_bit:
STA $A000
LSR A
DEX
BNE restore_chr_bit
LDA $1C
JSR $6103
LDX #$0A
restore_zero_page:
LDA $6F10,X
STA $00,X
DEX
BPL restore_zero_page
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
get_byte:
LDY #$00
LDA ($00),Y
INC $00
BNE byte_ready
INC $01
byte_ready:
RTS

; The lineup initializer runs again after returning from the status preview.
.org $6410
PHP
PHA
LDA #$02
STA $6F00
JSR $6340
PLA
PLP
JMP $CCC0

.org $6440
upload_font:
JSR get_byte
STA $05
upload_tile:
JSR get_byte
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
LDX #$10
upload_tile_byte:
JSR get_byte
STA $2007
DEX
BNE upload_tile_byte
DEC $05
BNE upload_tile
RTS

.org $6480
load_lineup_labels:
LDA $75F5
STA $00
LDA $75F6
STA $01
LDA $75F4
JSR $6103
JSR upload_font
JSR get_byte
STA $05
LDX #$00
copy_lineup_queue:
JSR get_byte
STA $6F40,X
INX
DEC $05
BNE copy_lineup_queue
RTS

; A full-height Chinese glyph has no room for the original moving underline.
; Keep the original cursor state machine, but display one mark in the margin.
.org $6500
LDX #$08
LDA $05DF
JSR $C820
PHP
PHA
TXA
PHA
TYA
PHA
LDA $6F00
BEQ cursor_finished
LDA $05DF
LDX #$00
CMP #$0B
BCC cursor_column_ready
SBC #$0B
LDX #$50
cursor_column_ready:
STX $0203
ASL A
ASL A
ASL A
ASL A
CLC
ADC #$35
STA $0200
LDA #$F8
STA $0204
STA $0208
STA $020C
cursor_finished:
PLA
TAY
PLA
TAX
PLA
PLP
RTS

.org $6600
PHA
LDA $6F00
BNE translated_context
PLA
JSR $AD9A
JMP $C9BC
translated_context:
PLA
JSR $AD9A
LDY $69
LDA $6A80,Y
BNE translated_name
JMP $C9BC
translated_name:
STA $66
LDA $6A00,Y
STA $65
LDY #$00
write_name:
LDA ($65),Y
STA $0349,X
INY
LDA ($65),Y
STA $033D,X
INY
INX
CPY #$0A
BNE write_name
; Preserve the queue cursor advance without overwriting the stamina column.
INX
LDY $68
INY
STY $67
LDA #$00
STA $68
TAY
RTS

; Lineup queues have role prefixes and different row spacing from squad status.
.org $6680
PHP
LDA $6F00
CMP #$02
BNE original_lineup_name
LDY $69
LDA $6A80,Y
BEQ original_lineup_name
PLP
STA $66
LDA $6A00,Y
STA $65
LDY #$00
write_lineup_name:
LDA ($65),Y
STA $034B,X
INY
LDA ($65),Y
STA $0340,X
INY
INX
CPY #$0A
BNE write_lineup_name
LDY $68
INY
STY $67
LDA #$00
STA $68
JMP $CE17
original_lineup_name:
PLP
LDY $67
LDA ($65),Y
JMP $CE06
