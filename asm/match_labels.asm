.org $FC40
LDA $69
CMP #$51
BEQ translated_match_label
CMP #$52
BEQ translated_match_label
JMP $C926
translated_match_label:
JSR $FD00
; Retain the native decoder's flags and source-pointer side effects.
JSR $C926
PHP
PHA
TXA
PHA
TYA
PHA
TXA
SEC
SBC #$08
TAX
LDY #$00
LDA $69
CMP #$51
BEQ match_label_selected
LDY #$10
match_label_selected:
LDA $08
BNE match_label_row_ready
INY
match_label_row_ready:
LDA $FE00,Y
STA $033D,X
INX
INY
INY
TYA
AND #$0E
CMP #$00
BNE match_label_row_ready
PLA
TAY
PLA
TAX
PLA
PLP
RTS

.org $FC90
PHP
PHA
TXA
PHA
TSX
LDA $0104,X
CMP #$8D
BNE native_match_prompt
LDA $0105,X
CMP #$C6
BNE native_match_prompt
LDA $0B
CMP #$F9
BNE native_match_prompt
LDA $0A
CMP #$13
BEQ match_prompt_descriptor
CMP #$41
BEQ match_prompt_descriptor
CMP #$79
BNE native_match_prompt
match_prompt_descriptor:
LDA $0D
BEQ native_match_prompt
CMP #$07
BCS native_match_prompt
LDA $08
CMP #$02
BCS native_match_prompt
PLA
TAX
PLA
PLP
JSR $FD50
JSR $8029
JSR $C65D
PHP
PHA
TXA
PHA
TYA
PHA
LDA $0D
SEC
SBC #$01
ASL A
TAY
LDA $08
BNE match_prompt_row_ready
INY
match_prompt_row_ready:
JSR $FD70
DEX
STA $033D,X
PLA
TAY
PLA
TAX
PLA
PLP
RTS
native_match_prompt:
PLA
TAX
PLA
PLP
JSR $8029
JMP $C65D

.org $FD00
PHP
PHA
TXA
PHA
TYA
PHA
LDA $6F0C
BNE match_font_loaded
LDA #$01
load_match_font:
STA $6F0C
JSR $6C00
LDA #$00
LDX #$05
select_match_font:
STA $A000
DEX
BNE select_match_font
LDA #$20
LDX #$FE
LDY $6F0C
CPY #$02
BNE upload_match_font
LDA #$80
LDX #$FD
upload_match_font:
STA $00
STX $01
LDA $2002
JSR $6440
JMP $6C13
match_font_loaded:
PLA
TAY
PLA
TAX
PLA
PLP
RTS

.org $FD50
; A cold recipient question still needs the shared sidebar font first.
JSR $FD00
PHP
PHA
TXA
PHA
TYA
PHA
LDA $0A
CMP #$41
BEQ pass_prompt_font
LDA #$01
BNE prompt_font_selected
pass_prompt_font:
LDA #$02
prompt_font_selected:
CMP $6F0C
BEQ match_font_loaded
JMP load_match_font

.org $FD70
LDA $6F0C
CMP #$02
BNE howdo_prompt_tile
LDA $FD44,Y
RTS
howdo_prompt_tile:
LDA $FDF0,Y
RTS
