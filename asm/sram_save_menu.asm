; Bank 13 Full-Screen Traditional Chinese 3-Slot Battery SRAM Save & Load Menu.
; Lives at Bank 13 $C000-$C5FF; constant tables & encoded UI strings at $C600-$C6FF.
; Persistent 3 save slots live in battery-backed WRAM $60A0-$60FF (3 x 32 bytes):
;   +0..+3 : Magic 'C','T','1','!' ($43,$54,$31,$21)
;   +4     : stage_id ($064F & $0F, 0..15 -> displayed as 01..16)
;   +5     : opp_team_id ($06DC, $02..$16 -> +$3A indexes Bank 0 $BC8B team names)
;   +6     : reserved ($00)
;   +7     : rolling CRC8 over +0..+6 and +8..+31 (seed $A5, acc = (acc + b) ^ $5A)
;   +8..+31: exact 24-byte packed password ($0620-$0637 from Bank 6 $C72C)
;
; Constant tables built by build_full_hk.py at Bank 13 $C600-$C6FF:
;   $C600-$C619 : 13 x 2B little-endian pointers to length-prefixed encoded UI strings
;   $C6E0-$C6E4 : 5 cursor OAM Y positions ($57,$67,$77,$8F,$9F)
;   $C6E5-$C6E7 : 3 slot nametable top-row hi bytes ($21,$21,$21)
;   $C6E8-$C6EA : 3 slot nametable top-row lo bytes at col 7 ($47,$87,$C7)
;   $C6EB-$C6ED : 3 slot SRAM base lo bytes ($A0,$C0,$E0 -> $60A0,$60C0,$60E0)
;   $C6EE-$C6F1 : 4 magic bytes ($43,$54,$31,$21)
;   $C6F2-$C6F5 : 4 palette bytes ($0F,$10,$30,$30)
;
; Shared WRAM variables ($73E0-$73FF, never touched by game or engine):
;   $73E0-$73F7 : 24B packed password snapshot from Bank 6 $C72C
;   $73F8       : saved caller PRG bank (5 or 6)
;   $73F9       : menu mode (0=Save Menu, 1=Load Menu)
;   $73FA       : cursor index (0..4)
;   $73FB       : slot loop index (0..2)
;   $73FC       : PPU target hi
;   $73FD       : PPU target lo
;   $73FE       : temp1 / return value
;   $73FF       : temp2
;
; Menu-only scratch ($7800-$783F, safe after JSR $8020 restores CHR0):
;   $7800-$780F : cached static tiles for str 2 (slot label)
;   $7810-$781F : cached static tiles for str 3 (empty label)
;   $7820-$782F : cached static tiles for str 4 (stage prefix)
;   $7830-$783F : cached static tiles for str 5 (stage suffix)

.org $C000
sram_menu_main:
LDA $00
PHA
LDA $01
PHA
LDA $02
PHA
LDA $03
PHA

; Clear nametables, reset pools, restore clean CHR0, clear OAM sprites.
JSR $8020
JSR $801D

; Force CHR page 0 on both $0000 and $1000, scroll 0,0, cancel queued PPU writes.
LDA #$00
STA $0305
STA $1A
STA $1B
STA $16
STA $17
STA $73FA
LDX #$05
sm_chr0_lp:
STA $A000
STA $C000
DEX
BNE sm_chr0_lp
LDA #$10
STA $19

; Write clean black-bg / pure-white-text palette to $3F00-$3F1F while PPU is off.
JSR load_menu_palette

; Draw title box (rows 3..6) and main menu box (rows 8..21) with inner divider (row 16).
JSR draw_menu_boxes

; Render static labels in Pool C-Static ($6D00 = 2).
LDA #$02
STA $6D00

; Cache 4 shared slot strings: str 2, str 3, str 4, str 5 into $7800/$7810/$7820/$7830.
LDA #$02
LDX #$00
JSR cache_static_str
LDA #$03
LDX #$10
JSR cache_static_str
LDA #$04
LDX #$20
JSR cache_static_str
LDA #$05
LDX #$30
JSR cache_static_str

; Draw Title at row 4..5, col 13 ($208D): str 0 (Save) or str 1 (Load).
LDA #$20
STA $73FC
LDA #$8D
STA $73FD
LDA $73F9
JSR render_and_draw_str

; Draw Item 3 at row 17..18, col 7 ($2227): str 6 (View JP PW) or str 7 (Manual PW).
LDA #$22
STA $73FC
LDA #$27
STA $73FD
LDA #$06
CLC
ADC $73F9
JSR render_and_draw_str

; Draw Item 4 at row 19..20, col 7 ($2267): str 8 (Back) or str 9 (Back Title).
LDA #$22
STA $73FC
LDA #$67
STA $73FD
LDA #$08
CLC
ADC $73F9
JSR render_and_draw_str

; Draw all 3 save slots + footer in Pool C-Dynamic ($6D00 = 4) so Pool C-Static stays <= 62/80!
JSR draw_all_slots

; Position cursor sprite 1 ($0204..$0207) and turn rendering + NMI ON.
JSR update_cursor_oam
JSR finish_ppu_enable

; Absorb 2 frames so held A/Start from previous screen cannot immediately trigger.
JSR $8005
JSR $8005

; --- Main Menu Input Loop ---
menu_loop:
JSR $8005

; Check Down ($04) or Select ($20)
LDA #$24
JSR $803E
BEQ chk_up
INC $73FA
LDA $73FA
CMP #$05
BCC cur_moved
LDA #$00
STA $73FA
JMP cur_moved

chk_up:
LDA #$08
JSR $803E
BEQ chk_b
DEC $73FA
BPL cur_moved
LDA #$04
STA $73FA

cur_moved:
LDA #$2B
JSR $8059
JSR update_cursor_oam
JMP menu_loop

chk_b:
LDA #$40
JSR $803E
BEQ chk_a
JMP do_cancel

chk_a:
LDA #$90
JSR $803E
BEQ menu_loop

; Dispatch selected item ($73FA = 0..4)
LDA $73FA
CMP #$04
BEQ do_cancel
CMP #$03
BEQ do_fallback_jp

; Selected Save Slot 0, 1, or 2!
STA $73FB
LDA $73F9
BNE do_load_slot

; --- Save Mode: write 32-byte slot from $73E0-$73F7 + stage + opp_team + CRC8 ---
LDA $73FB
JSR write_sram_slot
LDA #$2B
JSR $8059
; Redraw slots + show Saved status (str 10)
LDA #$0A
JSR redraw_slots_and_status
LDX #$20
JSR $8008
JMP menu_loop

; --- Load Mode: validate slot & copy 24B to $0620-$0637 ---
do_load_slot:
LDA $73FB
JSR validate_sram_slot
BEQ load_slot_ok
; Empty or corrupt slot -> show No Save status (str 11)
LDA #$0B
JSR redraw_slots_and_status
JMP menu_loop

load_slot_ok:
LDA $73FB
JSR copy_slot_to_0620
LDA #$2B
JSR $8059
LDA #$00
JMP sram_exit_a

do_fallback_jp:
LDA #$2B
JSR $8059
LDA #$01
JMP sram_exit_a

do_cancel:
LDA $73F9
BEQ cancel_save_mode
; Load mode cancel -> return to Title Screen (A = 2)
LDA #$02
JMP sram_exit_a
cancel_save_mode:
; Save mode cancel -> return to Meeting Menu (A = 0)
LDA #$00

sram_exit_a:
STA $73FE
JSR $8020
JSR $801D
JSR $8014
PLA
STA $03
PLA
STA $02
PLA
STA $01
PLA
STA $00
LDA $73FE
RTS

; ---------------------------------------------------------------------------
; Enable rendering cleanly at scroll (0,0) with BG+Sprites+NMI ON.
; ---------------------------------------------------------------------------
finish_ppu_enable:
LDA $2002
LDA #$00
STA $2005
STA $2005
STA $16
STA $17
LDA #$1E
STA $18
LDA #$90
STA $19
JMP $8014

; ---------------------------------------------------------------------------
; Update OAM Sprite 1 ($0204..$0207) to draw white arrow $17 at cursor row.
; ---------------------------------------------------------------------------
update_cursor_oam:
LDX $73FA
LDA $C6E0,X
STA $0204
LDA #$17
STA $0205
LDA #$00
STA $0206
LDA #$28
STA $0207
RTS

; ---------------------------------------------------------------------------
; Load clean black-bg / white-text palette ($C6F2..$C6F5 repeated x 8).
; ---------------------------------------------------------------------------
load_menu_palette:
LDA $2002
LDA #$3F
STA $2006
LDA #$00
STA $2006
LDY #$08
lmp_outer:
LDX #$00
lmp_inner:
LDA $C6F2,X
STA $2007
INX
CPX #$04
BNE lmp_inner
DEY
BNE lmp_outer
RTS

; ---------------------------------------------------------------------------
; Draw Title Box (rows 3..6) and Main Box (rows 8..21) with divider at row 16.
; ---------------------------------------------------------------------------
draw_menu_boxes:
; Row 3 ($2063): top of title box
LDA #$20
STA $73FC
LDA #$63
STA $73FD
LDA #$18
LDX #$04
LDY #$19
JSR draw_box_row
; Row 4 ($2083) and Row 5 ($20A3)
LDA #$83
STA $73FD
JSR draw_box_mid_row
LDA #$A3
STA $73FD
JSR draw_box_mid_row
; Row 6 ($20C3): bottom of title box
LDA #$C3
STA $73FD
LDA #$1A
LDX #$05
LDY #$1B
JSR draw_box_row

; Row 8 ($2103): top of main menu box
LDA #$21
STA $73FC
LDA #$03
STA $73FD
LDA #$18
LDX #$04
LDY #$19
JSR draw_box_row

; Rows 9..20 (12 rows, row index 0..11; row 7 = screen row 16 is divider!)
LDA #$00
STA $73FE
dmb_rows:
LDA $73FD
CLC
ADC #$20
STA $73FD
BCC dmb_nc
INC $73FC
dmb_nc:
LDA $73FE
CMP #$07
BEQ dmb_div
JSR draw_box_mid_row
JMP dmb_next
dmb_div:
JSR draw_box_div_row
dmb_next:
INC $73FE
LDA $73FE
CMP #$0C
BNE dmb_rows

; Row 21 ($22A3): bottom of main menu box
LDA #$22
STA $73FC
LDA #$A3
STA $73FD
LDA #$1A
LDX #$05
LDY #$1B
JMP draw_box_row

draw_box_mid_row:
LDA #$06
LDX #$00
LDY #$07

; Draw 26 tiles at ($73FC,$73FD): A=left, X=mid (x24), Y=right.
draw_box_row:
STA $02
STX $03
STY $73FF
LDA $2002
LDA $73FC
STA $2006
LDA $73FD
STA $2006
LDA $02
STA $2007
LDX #$18
LDA $03
dbr_lp:
STA $2007
DEX
BNE dbr_lp
LDA $73FF
STA $2007
RTS

; Row 16 inner horizontal divider: $06, $00, $04 x 22, $00, $07.
draw_box_div_row:
LDA $2002
LDA $73FC
STA $2006
LDA $73FD
STA $2006
LDA #$06
STA $2007
LDA #$00
STA $2007
LDX #$16
LDA #$04
dbd_lp:
STA $2007
DEX
BNE dbd_lp
LDA #$00
STA $2007
LDA #$07
STA $2007
RTS

; ---------------------------------------------------------------------------
; Render Bank 13 string ID (in A) via render_len_str ($626C) and draw at ($73FC,$73FD).
; ---------------------------------------------------------------------------
render_str_by_id:
ASL A
TAX
LDA $C600,X
STA $6D09
LDA $C601,X
STA $6D0A
LDA #$14
STA $6D0D
JMP $626C

render_and_draw_str:
JSR render_str_by_id
JMP draw_rendered_at

; Render str ID (in A) and cache len + top[0..5] + bot[0..5] at $7800,X (X=$00/$10/$20/$30).
cache_static_str:
STX $73FF
JSR render_str_by_id
LDX $73FF
LDA $6D08
STA $7800,X
INX
LDY #$00
css_top:
LDA $6D60,Y
STA $7800,X
INX
INY
CPY #$06
BNE css_top
LDY #$00
css_bot:
LDA $6D80,Y
STA $7800,X
INX
INY
CPY #$06
BNE css_bot
RTS

; Stamp cached label at $7800,X to ($73FC,$73FD) and advance $73FD by len.
draw_cached_label:
STX $73FF
LDA $7800,X
BEQ dcl_done
STA $02
; Top row
LDA $2002
LDA $73FC
STA $2006
LDA $73FD
STA $2006
LDX $73FF
INX
LDY $02
dcl_t:
LDA $7800,X
STA $2007
INX
DEY
BNE dcl_t
; Bottom row ($73FC,$73FD + $20)
LDA $73FD
CLC
ADC #$20
STA $03
LDA $73FC
ADC #$00
LDX $2002
STA $2006
LDA $03
STA $2006
LDA $73FF
CLC
ADC #$07
TAX
LDY $02
dcl_b:
LDA $7800,X
STA $2007
INX
DEY
BNE dcl_b
; Advance column
LDA $73FD
CLC
ADC $02
STA $73FD
dcl_done:
RTS

; Write OUT_TOP ($6D60) and OUT_BOT ($6D80) of length $6D08 at ($73FC,$73FD).
draw_rendered_at:
LDA $6D08
BEQ dra_done
LDA $2002
LDA $73FC
STA $2006
LDA $73FD
STA $2006
LDX #$00
dra_t:
LDA $6D60,X
STA $2007
INX
CPX $6D08
BNE dra_t
LDA $73FD
CLC
ADC #$20
STA $03
LDA $73FC
ADC #$00
LDX $2002
STA $2006
LDA $03
STA $2006
LDX #$00
dra_b:
LDA $6D80,X
STA $2007
INX
CPX $6D08
BNE dra_b
dra_done:
RTS

; ---------------------------------------------------------------------------
; Redraw all 3 slots + status message (string ID in A) cleanly with PPU OFF.
; ---------------------------------------------------------------------------
redraw_slots_and_status:
PHA
JSR $8005
JSR $8011
JSR draw_all_slots
; Clear status row 23..24 cols 8..24 ($22E8, $2308)
LDA #$22
STA $73FC
LDA #$E8
STA $73FD
LDA #$10
JSR clear_two_rows
; Draw status string at row 23..24 col 12 ($22EC) in Pool C-Dynamic
LDA #$04
STA $6D00
LDA #$22
STA $73FC
LDA #$EC
STA $73FD
PLA
JSR render_and_draw_str
JMP finish_ppu_enable

; Clear A columns on two stacked nametable rows at ($73FC,$73FD).
clear_two_rows:
STA $02
LDA $2002
LDA $73FC
STA $2006
LDA $73FD
STA $2006
LDX $02
LDA #$00
c2r_t:
STA $2007
DEX
BNE c2r_t
LDA $73FD
CLC
ADC #$20
STA $03
LDA $73FC
ADC #$00
LDX $2002
STA $2006
LDA $03
STA $2006
LDX $02
LDA #$00
c2r_b:
STA $2007
DEX
BNE c2r_b
RTS

; ---------------------------------------------------------------------------
; Draw all 3 Save Slots + Footer (resets Pool C-Dynamic $6D1F=0 so it never wraps or touches Pool C-Static!).
; ---------------------------------------------------------------------------
draw_all_slots:
LDA #$00
STA $6D1F
STA $73FB
das_loop:
JSR draw_one_slot
INC $73FB
LDA $73FB
CMP #$03
BNE das_loop
; Draw Footer at row 25..26, col 11 ($232B): str 12 (A confirm / B back) in Pool C-Dynamic.
LDA #$04
STA $6D00
LDA #$23
STA $73FC
LDA #$2B
STA $73FD
LDA #$0C
JMP render_and_draw_str

draw_one_slot:
LDX $73FB
LDA $C6E5,X
STA $73FC
LDA $C6E8,X
STA $73FD
; Clear cols 7..27 (21 cols) on both rows
LDA #$15
JSR clear_two_rows
; Stamp cached slot prefix at col 7..9 (advances $73FD -> col 10)
LDX #$00
JSR draw_cached_label
; Write slot digit '1'/'2'/'3' ($65 + slot) at bottom row col 10
LDA $73FD
CLC
ADC #$20
STA $03
LDA $73FC
ADC #$00
LDX $2002
STA $2006
LDA $03
STA $2006
LDA #$65
CLC
ADC $73FB
STA $2007
; Advance past digit + 1 blank col (col 12)
LDA $73FD
CLC
ADC #$02
STA $73FD

; Validate this slot in SRAM
LDA $73FB
JSR validate_sram_slot
BEQ dos_valid
; Empty slot: stamp cached empty label ($10)
LDX #$10
JMP draw_cached_label

dos_valid:
; Stamp cached stage prefix ($20) at col 12..13
LDX #$20
JSR draw_cached_label
; Compute 1-based stage (01..16) from slot+4
LDA $73FB
JSR set_slot_ptr
LDY #$04
LDA ($00),Y
AND #$0F
CLC
ADC #$01
CMP #$0A
BCC dos_lt10
SEC
SBC #$0A
CLC
ADC #$64
STA $03
LDA #$65
STA $02
JMP dos_wr_num
dos_lt10:
CLC
ADC #$64
STA $03
LDA #$64
STA $02
dos_wr_num:
; Write tens ($02) and ones ($03) on bottom row at cols 14..15
LDA $73FD
CLC
ADC #$20
STA $73FF
LDA $73FC
ADC #$00
LDX $2002
STA $2006
LDA $73FF
STA $2006
LDA $02
STA $2007
LDA $03
STA $2007
; Advance 2 cols -> col 16
LDA $73FD
CLC
ADC #$02
STA $73FD
; Stamp cached stage suffix ($30) at col 16..17 -> advances to col 18 (right 4px of col 17 is natural gap!)
LDX #$30
JSR draw_cached_label

; Read opponent team ID from slot+5 and render Bank 0 $BC8B team name!
LDA $73FB
JSR set_slot_ptr
LDY #$05
LDA ($00),Y
CMP #$16
BNE dos_chk_rng
LDA #$09
dos_chk_rng:
CMP #$02
BCC dos_fb_team
CMP #$16
BCC dos_team_ok
dos_fb_team:
LDA #$02
dos_team_ok:
CLC
ADC #$3A
ASL A
TAX
LDA $BC8B,X
STA $6D09
LDA $BC8C,X
STA $6D0A
LDA #$04
STA $6D00
LDA #$08
STA $6D0D
JSR $626C
JMP draw_rendered_at

; ---------------------------------------------------------------------------
; SRAM Slot Helpers ($60A0, $60C0, $60E0).
; ---------------------------------------------------------------------------
set_slot_ptr:
TAX
LDA $C6EB,X
STA $00
LDA #$60
STA $01
RTS

; Calculate rolling CRC8 for slot in A (returns CRC8 in A).
calc_sram_crc:
JSR set_slot_ptr
LDA #$A5
STA $73FE
LDY #$00
crc_lp:
CPY #$07
BEQ crc_skip
LDA $73FE
CLC
ADC ($00),Y
EOR #$5A
STA $73FE
crc_skip:
INY
CPY #$20
BNE crc_lp
LDA $73FE
RTS

; Validate slot in A: returns A=0 (Z=1) if valid, A=1 (Z=0) if empty/corrupt.
validate_sram_slot:
PHA
JSR set_slot_ptr
LDY #$00
vss_mag:
LDA ($00),Y
CMP $C6EE,Y
BNE vss_bad
INY
CPY #$04
BNE vss_mag
PLA
JSR calc_sram_crc
LDY #$07
CMP ($00),Y
BNE vss_bad_nopla
LDA #$00
RTS
vss_bad:
PLA
vss_bad_nopla:
LDA #$01
RTS

; Write current game snapshot ($73E0-$73F7, $064F, $06DC) to slot in A.
write_sram_slot:
PHA
JSR set_slot_ptr
LDY #$00
wss_mag:
LDA $C6EE,Y
STA ($00),Y
INY
CPY #$04
BNE wss_mag
LDA $064F
AND #$0F
LDY #$04
STA ($00),Y
LDA $06DC
LDY #$05
STA ($00),Y
LDA #$00
LDY #$06
STA ($00),Y
LDX #$00
LDY #$08
wss_pay:
LDA $73E0,X
STA ($00),Y
INX
INY
CPX #$18
BNE wss_pay
PLA
JSR calc_sram_crc
LDY #$07
STA ($00),Y
RTS

; Copy 24-byte packed password from slot (in A) +8..+31 -> $0620..$0637.
copy_slot_to_0620:
JSR set_slot_ptr
LDX #$00
LDY #$08
cs_lp:
LDA ($00),Y
STA $0620,X
INX
INY
CPX #$18
BNE cs_lp
RTS

; ---------------------------------------------------------------------------
; Bank 6 Save Menu hook stub ($ECF1-$ED08, 17 bytes).
; Hooked from Bank 6 $C5B6 (replaces INC $E2 / LDA #$07).
; ---------------------------------------------------------------------------
.org $ECF1
hook_b6_save:
LDA #$00
JSR $6082
PHA
LDA #$05
JSR $DB1E
PLA
BNE hb6_show_jp
JMP $C97E
hb6_show_jp:
INC $E2
LDA #$07
JMP $C5BA

; ---------------------------------------------------------------------------
; Bank 5 Load Menu hook stub ($FF3B-$FFBF, 32 bytes).
; Hooked from Bank 5 $DDE7 (replaces JSR $D6EE).
; ---------------------------------------------------------------------------
.org $FF3B
hook_b5_load:
LDA #$01
JSR $6082
BEQ hb5_loaded
CMP #$01
BEQ hb5_manual
LDA #$00
STA $0655
STA $03CA
STA $03CF
STA $7A
LDA #$1E
STA $1B
LDA #$1F
STA $1A
LDA #$05
STA $03CB
RTS
hb5_manual:
JSR $D6EE
JMP $DDEA
hb5_loaded:
JMP $E13B

; ---------------------------------------------------------------------------
; Bank 5 Miss-kick handler ($FF70-$FFA5, relocated from WRAM to Bank 5 slack).
; Hooked from Bank 5 $E455 via WRAM jump table $628A -> JMP $FF70.
; ---------------------------------------------------------------------------
.org $FF70
hook_b5_miss:
LDA $A6
BNE b5m_emit
LDA #$02
STA $6D00
LDA #$12
STA $6D0D
LDA #$69
STA $6D09
LDA #$E4
STA $6D0A
JSR $626C
LDA $6D08
STA $6D17
LDY #$11
b5m_cp:
LDA $6D60,Y
STA $6EC0,Y
LDA $6D80,Y
STA $6EE0,Y
DEY
BPL b5m_cp
b5m_emit:
LDX $A6
CPX $6D17
BCS b5m_blank
LDA $6EC0,X
STA $0341
LDA $6EE0,X
STA $0345
RTS
b5m_blank:
LDA #$00
STA $0341
STA $0345
RTS
