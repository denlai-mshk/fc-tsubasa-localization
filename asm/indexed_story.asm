.org $7000
JSR setup_indexed
LDX #$00
STX $D5
RTS
setup_indexed:
PHP
PHA
TXA
PHA
TYA
PHA
JSR save_indexed_zp
LDA #$00
STA $6F0F
JSR setup_meeting_menu
LDA $6F0F
BEQ find_indexed_start
JMP setup_finished
find_indexed_start:
LDX #$00
find_indexed:
LDA $6709,X
ORA $670A,X
BEQ indexed_not_found
LDA $6709,X
CLC
ADC #$80
STA $00
LDA $670A,X
AND #$07
ADC #$E7
CMP $D4
BNE next_indexed
LDA $00
CMP $D3
BNE next_indexed
LDA $670A,X
LSR A
LSR A
LSR A
CMP #$1F
BEQ indexed_found
CMP $06DC
BEQ indexed_found
next_indexed:
TXA
CLC
ADC #$05
TAX
JMP find_indexed
indexed_not_found:
LDA $6F02
BEQ setup_finished
JSR begin_indexed_upload
LDA #$00
STA $04
STA $6F02
JSR $6100
JSR restore_meeting_menu_overlay
JMP setup_finished
indexed_found:
LDA $D3
STA $6F0D
LDA $D4
STA $6F0E
JSR begin_indexed_upload
LDA $670C,X
STA $00
LDA $670D,X
STA $01
LDA $670B,X
JSR $6103
JSR load_indexed_packet
LDA #$00
STA $D3
STA $6F03
STA $6F04
LDA #$6E
STA $D4
LDA #$01
STA $6F02
setup_finished:
JMP finish_indexed_state

.org $7100
load_indexed_packet:
JSR indexed_byte
STA $6F05
LDX #$00
copy_indexed_pairs:
JSR indexed_byte
STA $6800,X
JSR indexed_byte
STA $6900,X
INX
CPX $6F05
BNE copy_indexed_pairs
JSR indexed_byte
STA $6F06
CMP #$00
BEQ indexed_names_copied
LDX #$00
copy_indexed_names:
JSR indexed_byte
STA $6A00,X
INX
CPX $6F06
BNE copy_indexed_names
indexed_names_copied:
JSR indexed_byte
STA $6F0A
LDX #$00
copy_indexed_stream:
JSR indexed_byte
STA $6E00,X
INX
CPX $6F0A
BNE copy_indexed_stream
JSR indexed_byte
STA $6F09
TAX
LDA #$00
STA $02
LDA #$76
STA $03
copy_font_record:
LDA #$03
STA $05
copy_font_reference:
JSR indexed_byte
STA ($02),Y
INC $02
BNE font_reference_ready
INC $03
font_reference_ready:
DEC $05
BNE copy_font_reference
DEX
BNE copy_font_record
JSR upload_indexed_tiles
RTS

.org $7170
setup_meeting_menu:
LDX #$00
find_meeting_menu:
LDA $75EC,X
CMP $D3
BNE next_meeting_menu
LDA $75ED,X
CMP $D4
BEQ meeting_menu_found
next_meeting_menu:
INX
INX
CPX #$08
BNE find_meeting_menu
RTS
meeting_menu_found:
TXA
LSR A
CLC
ADC #$01
STA $6F0F
LDA $6F02
BEQ meeting_menu_without_indexed_font
JSR begin_indexed_upload
LDA #$00
STA $04
STA $6F02
JSR $6100
JSR load_meeting_menu_font
JMP select_meeting_menu_stream
meeting_menu_without_indexed_font:
LDA $6F07
BNE select_meeting_menu_stream
JSR begin_indexed_upload
JSR load_meeting_menu_font
select_meeting_menu_stream:
LDA $6F0F
SEC
SBC #$01
STA $00
ASL A
ASL A
ASL A
SEC
SBC $00
CLC
ADC #$A0
STA $D3
LDA #$75
STA $D4
RTS

.org $7200
upload_indexed_tiles:
LDA $67F0
JSR $6103
LDA #$00
STA $00
LDX #$05
select_indexed_font:
STA $A000
DEX
BNE select_indexed_font
LDA #$76
STA $01
LDA $6F09
STA $6F0B
LDA $2002
next_indexed_tile:
JSR indexed_byte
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
JSR indexed_byte
STA $02
JSR indexed_byte
STA $03
LDX #$03
scale_pool_offset:
ASL $02
ROL $03
DEX
BNE scale_pool_offset
LDA $02
CLC
ADC $67F1
STA $02
LDA $03
ADC $67F2
STA $03
LDX #$08
LDA #$00
indexed_low_plane:
STA $2007
DEX
BNE indexed_low_plane
LDY #$00
indexed_high_plane:
LDA ($02),Y
STA $2007
INY
CPY #$08
BNE indexed_high_plane
DEC $6F0B
BNE next_indexed_tile
RTS

.org $7270
load_meeting_menu_font:
LDA #$01
STA $6F07
LDA $67F4
STA $00
LDA $67F5
STA $01
LDA $67F3
JSR $6103
JSR indexed_byte
STA $6F09
TAX
LDA #$00
STA $02
LDA #$76
STA $03
JMP copy_font_record

.org $72C0
indexed_byte:
LDY #$00
LDA ($00),Y
INC $00
BNE indexed_byte_ready
INC $01
indexed_byte_ready:
RTS

.org $7300
PHA
LDA $6F0F
BEQ indexed_glyph_context
PLA
TAY
LDA $75D4,Y
PHA
LDA $75BC,Y
TAY
PLA
RTS
indexed_glyph_context:
LDA $6F02
BEQ original_indexed_glyph
PLA
TAY
INC $6F03
LDA $6900,Y
PHA
LDA $6800,Y
TAY
PLA
RTS
original_indexed_glyph:
PLA
JMP $ADB2

.org $7340
JSR $D699
PHA
LDA $6F02
BEQ original_indexed_skip
PLA
LDA #$40
SEC
SBC $6F03
PHA
LDA #$00
STA $6F03
original_indexed_skip:
PLA
JMP $DB14

.org $7380
LDA $6F02
BEQ original_indexed_name
JSR $D6AD
JSR $D5DE
TXA
PHA
LDX $6F04
LDA $6A01,X
STA $D3
LDA #$6E
STA $D4
INX
INX
STX $6F04
PLA
TAX
RTS
original_indexed_name:
JSR $D6AD
JMP $D5DE

.org $73C0
PHP
LDA $6F0F
BEQ indexed_reader_context
LDA $D4
CMP #$75
BEQ read_indexed_byte
LDA #$00
STA $6F0F
indexed_reader_context:
LDA $6F02
BEQ read_indexed_byte
LDA $D4
CMP #$6E
BEQ read_indexed_byte
JSR restore_indexed_font
read_indexed_byte:
PLP
LDY $D5
INC $D5
JMP $D69D

.org $7400
JSR $838F
JSR $6B50
PHP
PHA
LDA $6F02
ORA $6F07
STA $6F02
LDA #$00
STA $6F07
STA $6F0F
PLA
PLP
JMP restore_indexed_font
restore_indexed_font:
PHP
PHA
LDA $6F02
BEQ indexed_font_inactive
TXA
PHA
TYA
PHA
JSR save_indexed_zp
JSR begin_indexed_upload
LDA #$00
STA $04
STA $6F02
JSR $6100
JSR restore_meeting_menu_overlay
JMP finish_indexed_state
indexed_font_inactive:
PLA
PLP
RTS

.org $7480
save_indexed_zp:
LDX #$0A
save_indexed_byte:
LDA $00,X
STA $6F30,X
DEX
BPL save_indexed_byte
LDA #$00
STA $6F08
RTS

.org $74C0
begin_indexed_upload:
LDA #$00
STA $2000
STA $2001
LDA #$01
STA $6F08
RTS

.org $74D0
restore_meeting_menu_overlay:
LDA $6F07
BEQ meeting_menu_overlay_inactive
JMP load_meeting_menu_font
meeting_menu_overlay_inactive:
RTS

.org $7500
finish_indexed_state:
LDA $6F08
BEQ indexed_hardware_restored
LDA $1B
LDX #$05
restore_indexed_chr:
STA $A000
LSR A
DEX
BNE restore_indexed_chr
LDA $1C
JSR $6103
JSR $833A
LDA $18
STA $2001
indexed_hardware_restored:
LDX #$0A
restore_indexed_zp:
LDA $6F30,X
STA $00,X
DEX
BPL restore_indexed_zp
PLA
TAY
PLA
TAX
PLA
PLP
RTS

.org $7530
; Keep the $83C7 entry and cycle-sensitive CHR mapper calls intact.
PHP
PHA
LDA $6F07
BEQ original_meeting_bank_select
LDA $93
BNE original_meeting_bank_select
PLA
PHA
AND #$E0
CMP #$60
BNE original_meeting_bank_select
PLA
PHA
AND #$1F
CMP $1C
BNE original_meeting_bank_select
CMP #$06
BEQ original_meeting_bank_select
CMP #$08
BCS original_meeting_bank_select
LDA $6F02
ORA $6F07
STA $6F02
LDA #$00
STA $6F07
STA $6F0F
JSR restore_indexed_font
original_meeting_bank_select:
PLA
PLP
JMP $83FD
