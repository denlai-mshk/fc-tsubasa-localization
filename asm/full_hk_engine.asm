; Unified Full-Game Hong Kong Traditional Chinese 12x12 Dynamic Engine.
; Resident in WRAM $6260-$6CFF and $7400-$77FF.
;
; Entry jump table at $6260:
;   $6260: nmi_hook          (Bank 0 $80F7)
;   $6263: chr_flush_wait    (drain CHR_Q via NMI or direct PPU)
;   $6266: clear_hook        (Bank 0 $838F)
;   $6269: restore_chr0_safe (restore original Japanese CHR page 0)
;   $626C: render_len_str    (render length-prefixed at $6D09/$6D0A)
;   $626F: render_ff_chunk   (render $FF/ctrl chunk at $6D09/$6D0A)
;   $6272: hook_b1_roster    (Bank 1 $C9B9 roster & PK player names)
;   $6275: hook_b1_lineup    (Bank 1 $CE02 lineup player names)
;   $6278: hook_b0_mname     (Bank 0 $A41A match popup name)
;   $627B: hook_b2_name      (Bank 2 $C926 match sidebar/names/18 shots)
;   $627E: hook_b2_prompt    (Bank 2 $C68B match literal prompts)
;   $6281: hook_b0_b7_line   (Bank 0 $B6C3 Bank 7 commentary line loop)
;   $6284: hook_b0_b7_char   (Bank 0 $8080 Bank 7 control-expanded char)
;   $6287: hook_b5_line      (Bank 5 $E567 cutscene/adventure dialogue)
;   $628A: hook_b5_miss      (Bank 5 $E455 miss-kick line)
;   $628D: hook_b5_pw_kbd    (Bank 5 $E0AC password keyboard kana restore)
;   $6290: hook_b5_pw_disp   (Bank 5 $E4B5 password display kana restore)
;   $6293: hook_b6_tw        (Bank 6 $D51F typewriter dialogue)
;   $6296: hook_b6_f9        (Bank 6 $D6A7 newline $F9 alignment)
;   $6299: hook_b6_init      (Bank 6 $D690 string init)
;   $629C: hook_b6_queued    (Bank 6 $DA2C 2-pass queued strings/menus)
;   $629F: hook_b4_ending       (Bank 4 $C7AC ending dialogue typewriter)
;   $62A2: hook_b4_credits      (Bank 4 $F907 credits/cast row renderer)
;   $62A5: hook_intro_load      (Bank 1 $C3E3 boot intro CHR-31 captions)
;   $62A8: hook_intro_glyph     (Bank 1 $C421 boot intro glyph lookup)
;   $62AB: hook_title_load      (Bank 1 $C122 title logo + menus in CHR-31)
;   $62AE: hook_lineup_labels   (Bank 1 $CCA0 lineup headings/buttons)
;   $62B1: hook_opening_caption (Bank 5 $E5B2 opening booth caption)
;   $62B4: hook_b2_score        (Bank 2 $C88F scoreboard team name + exact col alignment)
;   $62B7: hook_b2_pname        (Bank 2 $C90D match sidebar player name - isolated Pool A1P)
;   $62BA: hook_b2_stat         (Bank 2 $C8B9 match sidebar stat labels - isolated Pool A1S)
;   $62BD: hook_b0_spr0         (Bank 0 $8800 match Sprite-0 split guard - 0 missed splits!)
;   $62C0: hook_wait_nmi        (Bank 0 $8314 wait-for-NMI match/Bank 6 Sprite-0 guard)
;   $62C3: hook_b6_spr0         (Bank 6 $DB90 Sprite-0 split guard - 0 NMI suppression!)
;   $62C6: hook_mmc1_wr         (Bank 0 $83FD MMC1 exit - immediate CHR1/CHR0 recovery if NMI interrupted!)
;   $62C9: hook_nmi_exit        (Bank 0 $812A NMI exit - arms $6FE1=1 past sl=-1, 0 clr-spin traps!)

.org $6260
JMP nmi_hook
JMP chr_flush_wait
JMP clear_hook
JMP restore_chr0_safe
JMP render_len_str
JMP render_ff_chunk
JMP hook_b1_roster
JMP hook_b1_lineup
JMP hook_b0_mname
JMP hook_b2_name
JMP hook_b2_prompt
JMP hook_b0_b7_line
JMP hook_b0_b7_char
JMP hook_b5_line
JMP hook_b5_miss
JMP hook_b5_pw_kbd
JMP hook_b5_pw_disp
JMP hook_b6_tw
JMP hook_b6_f9
JMP hook_b6_init
JMP hook_b6_queued
JMP hook_b4_ending
JMP hook_b4_credits
JMP hook_intro_load
JMP hook_intro_glyph
JMP hook_title_load
JMP hook_lineup_labels
JMP hook_opening_caption
JMP hook_b2_score
JMP hook_b2_pname
JMP hook_b2_stat
JMP hook_b0_spr0
JMP hook_wait_nmi
JMP hook_b6_spr0
JMP hook_mmc1_wr
JMP hook_nmi_exit

; ---------------------------------------------------------------------------
; NMI CHR-RAM tile uploader: drains up to 4 plane-1 tiles per VBlank (~800 cyc)
; and immediately restores MMC1 CHR0 ($A000 = $1B) well inside VBlank!
; Resets $6FE1=0 (unarmed until pre-render clears $2002 bit 6) every frame.
; If NMI fires while $93 != 0 (inside render_glyph), sets $6FE2=1 so render_glyph
; immediately restores $1A (CHR1) & $1B (CHR0) upon exit, preventing stuck CHR1=0!
; ---------------------------------------------------------------------------
nmi_hook:
LDA #$00
STA $6FE1
LDA $93
BEQ nmi_not_busy
LDA #$01
STA $6FE2
LDA $6D07
BNE nmi_skip_both
JMP $812F
nmi_not_busy:
LDA $6D07
BEQ nmi_run_orig
LDA $19
AND #$FB
STA $2000
LDA #$00
STA $A000
STA $A000
STA $A000
STA $A000
STA $A000
LDA #$03
STA $6F18
nmi_drain_loop:
LDA $6D07
BEQ nmi_drain_done
JSR upload_one_queued_tile
DEC $6F18
BNE nmi_drain_loop
nmi_drain_done:
LDA $1B
LDX #$05
nmi_chr_rest:
STA $A000
LSR A
DEX
BNE nmi_chr_rest
nmi_skip_both:
JMP $833A
nmi_run_orig:
JMP $812F

hook_nmi_exit:
LDA $2002
AND #$40
BNE hne_done
LDA #$01
STA $6FE1
hne_done:
PLA
RTI

upload_one_queued_tile:
LDX $6D05
LDA $7000,X
TAY
LSR A
LSR A
LSR A
LSR A
STA $6F19
TYA
ASL A
ASL A
ASL A
ASL A
STA $6F1A
LDA $2002
LDA $6F19
STA $2006
LDA $6F1A
STA $2006
LDA #$00
STA $2007
STA $2007
STA $2007
STA $2007
STA $2007
STA $2007
STA $2007
STA $2007
TXA
ASL A
ASL A
ASL A
TAX
LDA $7100,X
STA $2007
LDA $7101,X
STA $2007
LDA $7102,X
STA $2007
LDA $7103,X
STA $2007
LDA $7104,X
STA $2007
LDA $7105,X
STA $2007
LDA $7106,X
STA $2007
LDA $7107,X
STA $2007
INC $6D05
LDA $6D05
AND #$1F
STA $6D05
DEC $6D07
RTS

; ---------------------------------------------------------------------------
; Flush CHR_Q: direct PPU write if rendering disabled, else wait for NMI.
; ---------------------------------------------------------------------------
chr_flush_wait:
PHA
TXA
PHA
TYA
PHA
LDA $6D07
BEQ cfw_done
LDA $18
AND #$18
BEQ cfw_direct
LDA $19
BPL cfw_direct
cfw_wait_nmi:
LDA $6D07
BEQ cfw_done
JSR $8005
JMP cfw_wait_nmi
cfw_direct:
LDA #$01
STA $93
LDA $19
AND #$FB
STA $2000
LDA #$00
STA $A000
STA $A000
STA $A000
STA $A000
STA $A000
cfw_dir_loop:
LDA $6D07
BEQ cfw_dir_rest
JSR upload_one_queued_tile
JMP cfw_dir_loop
cfw_dir_rest:
LDA $1B
LDX #$05
cfw_chr_loop:
STA $A000
LSR A
DEX
BNE cfw_chr_loop
LDA #$00
STA $93
cfw_done:
PLA
TAY
PLA
TAX
PLA
RTS

; ---------------------------------------------------------------------------
; Screen-clear hook ($838F): runs original $82FF then resets pools & flags.
; ---------------------------------------------------------------------------
clear_hook:
JSR $82FF
LDA #$00
STA $6D01
STA $6D02
STA $6D03
STA $6D04
STA $6D15
STA $6D16
STA $6D17
STA $6D18
STA $6D1A
STA $6D1C
STA $6D14
STA $6D1F
STA $6F14
STA $6F15
STA $6F16
STA $6F1D
STA $6F1E
STA $6F1F
STA $6FCF
STA $6FE0
LDA #$01
STA $6F17
LDA $6D0E
BEQ ch_chk_intro
LDA #$00
STA $6F1C
JSR restore_chr0_safe
ch_chk_intro:
LDA $6F1B
CMP #$06
BNE ch_done
JSR restore_chr31_safe
ch_done:
JMP $8392

; ---------------------------------------------------------------------------
; Safely restore original CHR page 0 (for Password / Score Memo Kana screen).
; Preserves A, X, Y strictly (PHA BEFORE LDA $6D0E so A is never clobbered!).
; ---------------------------------------------------------------------------
restore_chr0_safe:
PHA
LDA $6D0E
BEQ r0_skip
TXA
PHA
TYA
PHA
JSR save_zp0_a
LDA #$01
STA $93
LDA #$00
STA $2000
STA $2001
STA $04
JSR $6100
LDA $1C
JSR $6103
LDA $1B
LDX #$05
r0_chr:
STA $A000
LSR A
DEX
BNE r0_chr
LDA #$00
STA $6D01
STA $6D02
STA $6D03
STA $6D05
STA $6D06
STA $6D07
STA $6D1C
STA $93
LDA $18
STA $2001
LDA $19
STA $2000
JSR restore_zp0_a
PLA
TAY
PLA
TAX
r0_skip:
PLA
RTS

restore_chr31_safe:
PHA
TXA
PHA
TYA
PHA
JSR save_zp0_a
LDA #$01
STA $93
LDA #$00
STA $2000
STA $2001
STA $6F1B
LDA #$1F
STA $04
JSR $6100
LDA $1C
JSR $6103
LDA $1B
LDX #$05
r31_chr:
STA $A000
LSR A
DEX
BNE r31_chr
LDA #$00
STA $93
LDA $18
STA $2001
LDA $19
STA $2000
JSR restore_zp0_a
PLA
TAY
PLA
TAX
PLA
RTS

save_zp0_a:
LDX #$0A
sz_loop:
LDA $00,X
STA $6F00,X
DEX
BPL sz_loop
RTS

restore_zp0_a:
LDX #$0A
rz_loop:
LDA $6F00,X
STA $00,X
DEX
BPL rz_loop
RTS

; ---------------------------------------------------------------------------
; Dynamic Tile Pool Allocator (116 pure-text slots $7300..$7373 in Match!):
;   $6D00=5: Pool A0  (0..13,   14 slots) - Match scoreboard (team names + top border)
;   $6D00=7: Pool A1S (14..43,  30 slots) - Match sidebar stat labels (5 x 6-slot buckets, PERSISTENT across commentary!)
;   $6D00=6: Pool A1P (44..59,  16 slots) - Match sidebar active player name (double-buffered ring!)
;   $6D00=8: Pool A2P (60..75,  16 slots) - Match middle prompt (double-buffered ring!)
;   $6D00=0: Pool A2M (76..115, 40 slots) - Match middle pass list / actions / 18 shots
;   $6D00=1: Pool B   (44..115, 72 slots) - Match commentary (NEVER clobbers Pool A0 scoreboard or Pool A1S stats!)
;   $6D00=2: Pool C-Static  (0..79,  80 slots) - Roster left, Lineup, Meeting menu, Tournament
;   $6D00=4: Pool C-Dynamic (80..150 + 52..79) - Roster right / Meeting typewriter (71/99 slots)
;   $6D00=3: Pool D   (0..179, 180 slots) - Bank 5 Opening only (sets $6F1C=1)
; ---------------------------------------------------------------------------
alloc_tile:
LDA $6D00
BEQ alloc_a
CMP #$07
BEQ alloc_a1s_j
CMP #$06
BEQ alloc_a1p_j
CMP #$08
BEQ alloc_a2p_j
CMP #$01
BEQ alloc_b
CMP #$03
BEQ alloc_d
CMP #$04
BEQ alloc_cdyn_j
CMP #$05
BEQ alloc_a0
; Pool C-Static: 0..79 (80 pure-text tiles)
LDX $6D03
LDA $7300,X
INX
CPX #$50
BCC alloc_c_ok
LDX #$00
alloc_c_ok:
STX $6D03
RTS
alloc_cdyn_j:
JMP alloc_cdyn
alloc_a1p_j:
JMP alloc_a1p
alloc_a1s_j:
JMP alloc_a1s
alloc_a2p_j:
JMP alloc_a2p
alloc_a:
; Pool A2M: 76..115 (40 pure-text tiles for Match middle pass list/actions/18 shots!)
LDX $6D01
LDA $734C,X
INX
CPX #$28
BCC alloc_a_ok
LDX #$00
alloc_a_ok:
STX $6D01
RTS
alloc_b:
; Pool B: 44..115 (72 pure-text tiles = 4 full lines for Match commentary!)
; Leaves Pool A0 (0..13 scoreboard) and Pool A1S (14..43 stat labels) 100% intact & cached!
LDA #$00
STA $6F1F
STA $6FCF
STA $6D1C
STA $6D18
STA $6D1A
STA $6D01
LDX $6D02
LDA $732C,X
INX
CPX #$48
BCC alloc_b_ok
LDX #$00
alloc_b_ok:
STX $6D02
RTS
alloc_d:
; Pool D: 0..179 (Opening 5-line cutscene only; marks $6F1C=1 for CHR0 auto-restore!)
LDA #$01
STA $6F1C
LDX $6D03
LDA $7300,X
INX
CPX #$B4
BCC alloc_d_ok
LDX #$00
alloc_d_ok:
STX $6D03
RTS
alloc_a0:
; Pool A0: 0..13 (14 pure-text tiles for Match scoreboard: 6 tiles Team 1 + up to 8 tiles Team 2)
LDX $6F1D
LDA $7300,X
INX
CPX #$0E
BCC alloc_a0_ok
LDX #$00
alloc_a0_ok:
STX $6F1D
RTS
alloc_a1p:
; Pool A1P: 44..59 (16 pure-text tiles, double-buffered ring for Match sidebar active player!)
LDX $6F15
LDA $732C,X
INX
CPX #$10
BCC alloc_a1p_ok
LDX #$00
alloc_a1p_ok:
STX $6F15
RTS
alloc_a1s:
; Pool A1S: 14..43 (30 pure-text tiles = 5 fixed 6-tile buckets for Match sidebar stats, persistent!)
; Uses BNE #$1E so PK header ($66) can start at $6F16=$78 ($7386..$738F = 10 unused radar tiles)!
LDX $6F16
LDA $730E,X
INX
CPX #$1E
BNE alloc_a1s_ok
LDX #$00
alloc_a1s_ok:
STX $6F16
RTS
alloc_a2p:
; Pool A2P: 60..75 (16 pure-text tiles, double-buffered ring for Match middle box prompt!)
LDX $6F14
LDA $733C,X
INX
CPX #$10
BCC alloc_a2p_ok
LDX #$00
alloc_a2p_ok:
STX $6F14
RTS
alloc_cdyn:
; Pool C-Dynamic:
;   X = 0..70   -> SLOT_TABLE[80..150] ($7350+X, 71 slots: Katakana $94+ & radar)
;   X = 71..122 -> SLOT_TABLE[28..79]  ($72D5+X, 52 extra slots when $6D03 < 28, e.g. Meeting!)
; Total 123 slots on Meeting so 4-line briefings + speaker header NEVER wrap!
LDX $6D1F
CPX #$47
BCC alloc_cd_hi
LDA $72D5,X
JMP alloc_cd_got
alloc_cd_hi:
LDA $7350,X
alloc_cd_got:
PHA
CPX #$24
BCC alloc_cd_ok0
CPX #$47
BCS alloc_cd_ok0
LDA #$01
STA $6F1C
alloc_cd_ok0:
INX
CPX #$47
BCC alloc_cd_ok
LDA $6D03
CMP #$1C
BCS alloc_cd_wrap
CPX #$7B
BCC alloc_cd_ok
alloc_cd_wrap:
LDX #$00
alloc_cd_ok:
STX $6D1F
PLA
RTS

; ---------------------------------------------------------------------------
; Fast unrolled CHR_Q tile emitters for COL_TMP_T ($6D38..$6D3F) & COL_TMP_B ($6D40..$6D47).
; Saves ~2,000+ CPU cycles per 3-char string so Match/Pass Sprite-0 Hit NEVER misses!
; ---------------------------------------------------------------------------
emit_prep_slot:
JSR check_match_spr0
LDA $6D07
CMP #$1C
BCC eps_ok
JSR chr_flush_wait
eps_ok:
JSR alloc_tile
STA $6D1D
LDA #$01
STA $6D0E
LDX $6D06
LDA $6D1D
STA $7000,X
TXA
ASL A
ASL A
ASL A
TAY
INX
TXA
AND #$1F
STA $6D06
TYA
TAX
; NOTE: Do NOT INC $6D07 here! Commit INC $6D07 ONLY AFTER all 8 bitmap bytes
; are written to $7100,X..$7107,X so NMI can NEVER upload stale ring-buffer pixels!
RTS

emit_top_tile:
LDA $6D38
ORA $6D39
ORA $6D3A
ORA $6D3B
ORA $6D3C
ORA $6D3D
ORA $6D3E
ORA $6D3F
BEQ ett_zero
JSR emit_prep_slot
LDA $6D38
STA $7100,X
LDA $6D39
STA $7101,X
LDA $6D3A
STA $7102,X
LDA $6D3B
STA $7103,X
LDA $6D3C
STA $7104,X
LDA $6D3D
STA $7105,X
LDA $6D3E
STA $7106,X
LDA $6D3F
STA $7107,X
INC $6D07
LDA $6D1D
ett_zero:
RTS

emit_bot_tile:
LDA $6D40
ORA $6D41
ORA $6D42
ORA $6D43
ORA $6D44
ORA $6D45
ORA $6D46
ORA $6D47
BEQ ebt_zero
JSR emit_prep_slot
LDA $6D40
STA $7100,X
LDA $6D41
STA $7101,X
LDA $6D42
STA $7102,X
LDA $6D43
STA $7103,X
LDA $6D44
STA $7104,X
LDA $6D45
STA $7105,X
LDA $6D46
STA $7106,X
LDA $6D47
STA $7107,X
INC $6D07
LDA $6D1D
ebt_zero:
RTS

commit_tmp_col:
LDA $6D08
CMP $6D0D
BCS ctc_full
; Scoreboard (Pool A0, $6D00=5): shift glyph DOWN 2px to align with score digits '0'
; AND composite native top white border (tile $04: rows 1..2 = $FF) onto Team 1 ($6FE0=0)!
LDA $6D00
CMP #$05
BNE ctc_emit
LDX #$0B
ctc_sh:
LDA $6D3A,X
STA $6D3C,X
DEX
BPL ctc_sh
LDA #$00
STA $6D3A
STA $6D3B
ctc_bdr_emit:
LDA $6FE0
BNE ctc_emit
LDA $03E5
CMP #$04
BEQ ctc_emit
LDA #$FF
STA $6D39
STA $6D3A
ctc_emit:
JSR emit_top_tile
LDX $6D08
STA $6D60,X
JSR emit_bot_tile
LDX $6D08
STA $6D80,X
INC $6D08
ctc_full:
RTS

flush_phase:
LDA $6D04
BEQ fp_done
LDA #$00
STA $6D38
STA $6D39
STA $6D46
STA $6D47
LDX #$0B
fp_copy:
LDA $6D4A,X
STA $6D3A,X
DEX
BPL fp_copy
JSR commit_tmp_col
LDA #$00
STA $6D04
fp_done:
RTS

; ---------------------------------------------------------------------------
; Render 1 glyph ID ($6D0F=lo, $6D10=hi) via 2-phase 12px compositing.
; ---------------------------------------------------------------------------
render_glyph:
LDA $6D0F
ORA $6D10
BNE rg_nonspace
LDA $6D04
BEQ rg_blank_col
JMP flush_phase
rg_blank_col:
LDA $6D08
CMP $6D0D
BCS rg_done_sp
TAX
LDA #$00
STA $6D60,X
STA $6D80,X
INC $6D08
rg_done_sp:
RTS

rg_nonspace:
LDA $6D08
CMP #$02
BCC rgn_go
JSR wait_match_spr0_end
rgn_go:
LDA $00
STA $6D58
LDA $01
STA $6D59
; Compare gid against 704 ($02C0): 0..703 in Bank 14, 704+ in Bank 15.
; Both Bank 14 & Bank 15 carry identical $C000..$CAFF lookup tables + rg_composite_b13!
LDA $6D10
CMP #$02
BCC rg_bank14
BNE rg_bank15
LDA $6D0F
CMP #$C0
BCC rg_bank14
rg_bank15:
LDA $6D0F
SEC
SBC #$C0
TAX
LDA $6D10
SBC #$02
TAY
LDA #$0F
JMP rg_run_direct
rg_bank14:
LDX $6D0F
LDY $6D10
LDA #$0E
rg_run_direct:
PHA
LDA #$01
STA $93
PLA
STA $E000
LSR A
STA $E000
LSR A
STA $E000
LSR A
STA $E000
LSR A
STA $E000
; Call direct unrolled compositor in Bank 14/15: X=idx_lo, Y=idx_hi (0..2)
JSR rg_composite_b13
JSR restore_prg_and_chr
JSR check_match_spr0
LDA $6D04
BNE rg_do_p1
LDA #$01
STA $6D04
JMP commit_tmp_col
rg_do_p1:
JSR commit_tmp_col
JMP flush_phase

restore_prg_and_chr:
LDA $1C
JSR $6103
LDA #$00
STA $93
LDA $6D58
STA $00
LDA $6D59
STA $01
; If NMI fired while $93 != 0, NMI skipped $8104/$8109 CHR restore! Recover immediately!
rpc_chk_6fe2:
LDA $6FE2
BEQ rpc_ok
LDA #$00
STA $6FE2
LDA $1A
JSR $83CF
LDA $1B
JSR $83D7
rpc_ok:
RTS

fbs_exit:
PHP
JSR restore_prg_and_chr
PLP
RTS

; ---------------------------------------------------------------------------
; Feed single stream byte (in A) into 1B/2B glyph decoder + render_glyph.
; Uses $6D11 as saved 2-byte lead byte ($B0..$B7, 0 if none).
; ---------------------------------------------------------------------------
feed_stream_byte:
LDX $6D11
BNE fsb_second
CMP #$B0
BCC fsb_one_byte
STA $6D11
RTS
fsb_one_byte:
SEC
SBC #$01
STA $6D0F
LDA #$00
STA $6D10
JMP render_glyph
fsb_second:
PHA
TXA
SEC
SBC #$B0
STA $6D10
LDA #$00
STA $6D11
PLA
SEC
SBC #$01
LSR $6D10
BCC fsb_nobit7
ORA #$80
fsb_nobit7:
CLC
ADC #$AF
STA $6D0F
LDA $6D10
ADC #$00
STA $6D10
JMP render_glyph

; ---------------------------------------------------------------------------
; Read 1 byte from ZSRC ($6D09/$6D0A) with $E0 redirect support.
; Preserves $00/$01 via $6D5C/$6D5D.
; ---------------------------------------------------------------------------
read_zsrc_raw:
LDA $00
STA $6D5C
LDA $01
STA $6D5D
LDA $6D09
STA $00
LDA $6D0A
STA $01
LDY #$00
LDA ($00),Y
INC $6D09
BNE rzr_ok
INC $6D0A
rzr_ok:
LDY $6D5C
STY $00
LDY $6D5D
STY $01
RTS

; Render length-prefixed string: ZSRC=$6D09/$6D0A points to length byte!
; Input: $6D00=pool, $6D0D=max_cols. Outputs OUT_TOP ($6D60), OUT_BOT ($6D80), OUT_LEN ($6D08).
render_len_str:
JSR render_len_str_nowait
JMP chr_flush_wait

render_len_str_nowait:
LDA $00
STA $6D5C
LDA $01
STA $6D5D
LDA $6D09
STA $00
LDA $6D0A
STA $01
LDA #$00
STA $6D08
STA $6D04
STA $6D11
LDY #$00
LDA ($00),Y
STA $6D0B
INY
STY $6D0C
rls_loop:
LDA $6D0B
BEQ rls_done
DEC $6D0B
LDY $6D0C
LDA ($00),Y
INC $6D0C
; Fast-path for space ($01) when not in 2-byte lead and phase==0!
CMP #$01
BNE rls_feed
LDX $6D11
BNE rls_feed
LDX $6D04
BNE rls_feed
LDX $6D08
CPX $6D0D
BCS rls_loop
LDA #$00
STA $6D60,X
STA $6D80,X
INC $6D08
JMP rls_loop
rls_feed:
JSR feed_stream_byte
JMP rls_loop
rls_done:
LDA $6D5C
STA $00
LDA $6D5D
STA $01
JSR flush_phase
JMP check_match_spr0

; Render $FF/control-delimited chunk at ZSRC ($6D09/$6D0A) until byte >= $EE.
; Leaves control byte in A (and ZSRC pointing AFTER the control byte).
render_ff_chunk:
JSR render_ff_chunk_nowait
PHA
JSR chr_flush_wait
PLA
RTS

render_ff_chunk_nowait:
LDA #$00
STA $6D08
STA $6D04
STA $6D11
rfc_loop:
JSR read_zsrc_raw
CMP #$E0
BNE rfc_not_redir
JSR read_zsrc_raw
STA $6D1E
JSR read_zsrc_raw
STA $6D0A
LDA $6D1E
STA $6D09
JMP rfc_loop
rfc_not_redir:
CMP #$EE
BCS rfc_stop
JSR feed_stream_byte
JMP rfc_loop
rfc_stop:
PHA
JSR flush_phase
PLA
RTS

; ===========================================================================
; CALLSITE ADAPTERS (Part 1 continues in $67BF-$6CFF!)
; ===========================================================================

; (Match Sprite-0 helpers live in .org $7020; hook_wait_nmi below handles BOTH Match & Bank 6!)
hook_wait_nmi:
LDA #$00
STA $0300
hwn_loop:
LDA $0300
BNE hwn_done
LDA $6FE1
BMI hwn_loop
LDA $18
AND #$18
BEQ hwn_loop
; Never poll BIT $2002 if Sprite-0 is off-screen (Y >= 240), preventing 2C02 NMI suppression!
LDA $0200
CMP #$F0
BCS hwn_loop
; Mode 1: Match split-screen ($05EF & $02 != 0)
LDA $05EF
AND #$02
BNE hwn_do_match
; Mode 2: Bank 6 split-screen ($1C == 6 and $E0 != 0: Meeting / Halftime / Talk menu!)
LDA $1C
CMP #$06
BNE hwn_loop
LDA $E0
BEQ hwn_loop
PHA
TXA
PHA
TYA
PHA
LDA $6FE1
BNE hwn_b6_wait
hwn_b6_clr:
LDA $0300
BNE hwn_abort
BIT $2002
BVS hwn_b6_clr
LDA #$01
STA $6FE1
hwn_b6_wait:
LDA $0300
BNE hwn_abort
BIT $2002
BVC hwn_b6_wait
JSR $DB9A
LDA #$80
STA $6FE1
JMP hwn_abort
hwn_do_match:
PHA
TXA
PHA
TYA
PHA
LDA $6FE1
BNE hwn_wait
hwn_clr:
LDA $0300
BNE hwn_abort
BIT $2002
BVS hwn_clr
LDA #$01
STA $6FE1
hwn_wait:
LDA $0300
BNE hwn_abort
BIT $2002
BVC hwn_wait
JSR cms_split_body
hwn_abort:
PLA
TAY
PLA
TAX
PLA
JMP hwn_loop
hwn_done:
RTS

; Bank 6 Sprite-0 split guard ($DB90 -> $62C3):
; Sets $6FE1=$80 so hook_wait_nmi NEVER polls BIT $2002 across sl=241 (0 NMI suppression!)
; and skips redundant split if hook_wait_nmi already split this frame!
hook_b6_spr0:
LDA $6FE1
BMI b6s0_done
BNE b6s0_wait
b6s0_clr:
BIT $2002
BVS b6s0_clr
b6s0_wait:
BIT $2002
BVC b6s0_wait
LDA #$80
STA $6FE1
JMP $DB9A
b6s0_done:
RTS

; --- 1. Bank 1 Roster & PK names ($C9B9) ---
; Input: A=name_id, X=queue start offset (0 or 3). Max 5 columns ($033D,X bot, $0349,X top).
; Routing:
;   X == 3 ($C71B selected player on right): resets Pool C-Dynamic ($6D1F=0) & uses Pool C-Dynamic (4)
;   A in $50..$5C ($C770 right stat labels): uses Pool C-Dynamic (4)
;   Otherwise ($C927 left 11 player names & PK list): uses Pool C-Static (2) -> NEVER overwritten!
hook_b1_roster:
STX $6F0B
PHA
CPX #$03
BNE b1r_chk_stat
; Do NOT reset $6D1F=0 on cursor move: 71-slot ring double-buffers right panel with 0 flash!
LDA #$04
JMP b1r_set_pool
b1r_chk_stat:
AND #$7F
CMP #$27
BCC b1r_static
LDA #$04
JMP b1r_set_pool
b1r_static:
LDA #$02
b1r_set_pool:
STA $6D00
PLA
JSR $8056
LDA #$05
STA $6D0D
LDA $65
STA $6D09
LDA $66
STA $6D0A
JSR render_len_str
LDX $6F0B
LDY #$00
b1r_loop:
CPY $6D08
BCS b1r_pad
LDA $6D80,Y
STA $033D,X
LDA $6D60,Y
STA $0349,X
JMP b1r_next
b1r_pad:
LDA #$00
STA $033D,X
STA $0349,X
b1r_next:
INX
INY
CPY #$05
BNE b1r_loop
RTS

; --- 2. Bank 1 Lineup names ($CE02) ---
; Input: $65/$66 already selected by $8056, X=queue offset. Max 5 cols ($0340,X bot, $034B,X top).
hook_b1_lineup:
STX $6F0B
LDA #$02
STA $6D00
LDA #$05
STA $6D0D
LDA $65
STA $6D09
LDA $66
STA $6D0A
JSR render_len_str
LDX $6F0B
LDY #$00
b1l_loop:
CPY $6D08
BCS b1l_pad
LDA $6D80,Y
STA $0340,X
LDA $6D60,Y
STA $034B,X
JMP b1l_next
b1l_pad:
LDA #$00
STA $0340,X
STA $034B,X
b1l_next:
INX
INY
CPY #$05
BNE b1l_loop
JMP $CE17

; --- 3. Bank 0 Match Dynamic Name ($A41A) + Shared 6-Entry Pool A2M Cache ---
; First reuses already-cached Pool A1S tiles ($51..$56) for all 6 core actions ($27..$32)
; with ZERO Pool A2M allocations! Remaining actions ($57/$58/$59/$33/$34) & defenders share
; a 6-entry static ROM cache at $6DA0..$6DFF (16B x 6) so Pool A2M NEVER wraps live menus!
hook_b0_mname:
JSR b0m_try_a1s
BCS b0m_emit
JSR $AD9A
LDA $01
JSR a2m_get
b0m_emit:
LDY #$00
b0m_loop:
CPY $6D1B
BCS b0m_done
LDX $02
LDA $6EA0,Y
STA $033D,X
TXA
SEC
SBC #$03
SBC $01
TAX
LDA $6E80,Y
STA $033D,X
INC $02
INY
JMP b0m_loop
b0m_done:
JMP $A43C

b0m_try_a1s:
PHA
LDX #$05
bta_map:
CMP $73D4,X
BEQ bta_mapped
DEX
BPL bta_map
PLA
CLC
RTS
bta_mapped:
LDA $73DA,X
JSR $AD9A
LDX #$14
LDA #$00
STA $6D1E
bta_scan:
LDA $6D1E
CMP $6F1E
BCS bta_miss
LDA $6F20,X
CMP $65
BNE bta_nxt
LDA $6F21,X
CMP $66
BEQ bta_hit
bta_nxt:
TXA
CLC
ADC #$14
TAX
INC $6D1E
JMP bta_scan
bta_hit:
LDY #$00
bta_cp:
LDA $6F23,X
STA $6E80,Y
LDA $6F2B,X
STA $6EA0,Y
INX
INY
CPY #$03
BNE bta_cp
STY $6D1B
PLA
SEC
RTS
bta_miss:
PLA
CLC
RTS

; --- 4..5. Bank 2 Match HUD hooks live in Bank 2 slack .org $FC48 (see bottom of file) ---

; --- 6. Bank 0 / Bank 7 Match Commentary ($B6C3 & $8080) ---
hook_b0_b7_line:
LDA #$01
STA $6D00
LDA #$00
STA $6D08
STA $6D04
STA $6D11
LDA $06
CLC
ADC #$0E
STA $6D0D
LDA $00
STA $6D09
LDA $01
STA $6D0A
b7_loop:
JSR read_zsrc_raw
CMP #$E0
BNE b7_not_redir
JSR read_zsrc_raw
STA $6D1E
JSR read_zsrc_raw
STA $6D0A
LDA $6D1E
STA $6D09
JMP b7_loop
b7_not_redir:
CMP #$EE
BCS b7_ctrl
JSR feed_stream_byte
JMP b7_loop
b7_ctrl:
CMP #$FF
BEQ b7_done
; Save control opcode ($EE..$FE)
PHA
JSR flush_phase
LDA #$00
STA $6D11
PLA
SEC
SBC #$EE
STA $08
CMP #$10
BNE b7_no_op
; $FE has 1-byte operand! Read it into $09.
JSR read_zsrc_raw
STA $09
b7_no_op:
; Save ZSRC & $00/$01 across Bank 5 control handler ($8295 X=$58)
LDA $6D09
PHA
LDA $6D0A
PHA
LDX #$58
JSR $8295
PLA
STA $6D0A
PLA
STA $6D09
JSR flush_phase
LDA #$00
STA $6D11
JMP b7_loop
b7_done:
JSR flush_phase
; Do NOT block Sprite-0 Hit on live Match frames! Direct-flush only if rendering is OFF.
LDA $18
AND #$18
BNE b7_skip_flush
JSR chr_flush_wait
b7_skip_flush:
; Copy OUT_TOP to $033D+$04 and OUT_BOT to $033D+$05
LDY #$00
b7_emit:
CPY $6D08
BCS b7_finish
LDX $04
LDA $6D60,Y
STA $033D,X
LDX $05
LDA $6D80,Y
STA $033D,X
INC $04
INC $05
INY
JMP b7_emit
b7_finish:
JSR wait_match_spr0_end
JMP $B6DB

; Bank 0 $8080 (called by Bank 5 $C0BA commentary controls to emit expanded name/shot/digit)
hook_b0_b7_char:
PHA
TXA
PHA
TYA
PHA
TSX
LDA $0103,X
JSR feed_stream_byte
PLA
TAY
PLA
TAX
PLA
RTS

; --- 7. Bank 5 Cutscenes & Paris Adventure ($E567) ---
hook_b5_line:
LDA #$02
; Use 180-slot Pool D for 5-line Opening ($A6/$A7 == $FD1C)
LDX $A7
CPX #$FD
BNE b5_use_c
LDX $A6
CPX #$1C
BNE b5_use_c
LDA #$03
b5_use_c:
STA $6D00
LDA #$1A
STA $6D0D
LDA $00
STA $6D09
LDA $01
STA $6D0A
JSR render_len_str
LDA $6D08
BNE b5_nonempty
LDA #$01
STA $6D08
LDA #$00
STA $6D60
STA $6D80
b5_nonempty:
STA $033A
TAX
STA $033D,X
LDY #$00
b5_fill:
CPY $6D08
BCS b5_go
LDA $6D80,Y
STA $033D,Y
TYA
CLC
ADC $033A
TAX
LDA $6D60,Y
STA $0340,X
INY
JMP b5_fill
b5_go:
JMP $E595

; --- 8. Bank 5 Miss-kick ($E455) & Password Kana Restore ($E0AC / $E4B5) ---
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
JSR render_len_str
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

hook_b5_pw_kbd:
JSR restore_chr0_safe
JMP $8029

hook_b5_pw_disp:
JSR restore_chr0_safe
JMP $8029

hook_intro_glyph:
ASL A
TAY
LDA $6E01,Y
PHA
LDA $6E00,Y
TAY
PLA
RTS

hook_lineup_labels:
PHA
TXA
PHA
TYA
PHA
JSR pkt_enter
LDA $73CF
STA $00
LDA $73D0
STA $01
LDA $73CE
JSR $6103
LDA #$00
JSR pkt_sel_chr
LDA $2002
JSR upload_2plane_tiles
JSR pkt_read_byte
STA $05
LDX #$00
hll_q:
JSR pkt_read_byte
STA $6E00,X
INX
DEC $05
BNE hll_q
LDA #$01
STA $6F1C
JSR pkt_exit
PLA
TAY
PLA
TAX
PLA
JMP $CCC0

; ===========================================================================
; CALLSITE ADAPTERS (Part 3 in $7200-$72FF: Intro/Title/Opening!)
; ===========================================================================
.org $7200

; --- 11. Opening Booth Caption ($E5B2: replaces JSR $802F) ---
hook_opening_caption:
JSR $802F
LDA $A7
CMP #$FD
BNE hoc_done
LDA $A6
CMP #$1C
BNE hoc_done
LDA $A9
BNE hoc_done
PHA
TXA
PHA
TYA
PHA
LDA #$03
STA $6D00
LDA #$06
STA $6D0D
LDA #$C6
STA $6D09
LDA #$73
STA $6D0A
JSR render_len_str
LDA #$06
STA $033A
STA $0343
LDA #$AD
STA $033B
LDA #$CD
STA $0344
LDA #$20
STA $033C
STA $0345
LDY #$00
hoc_fill:
CPY $6D08
BCS hoc_pad
LDA $6D60,Y
STA $033D,Y
LDA $6D80,Y
STA $0346,Y
JMP hoc_next
hoc_pad:
LDA #$00
STA $033D,Y
STA $0346,Y
hoc_next:
INY
CPY #$06
BNE hoc_fill
LDA #$00
STA $034C
LDA #$12
JSR $802F
PLA
TAY
PLA
TAX
PLA
hoc_done:
RTS

hook_title_load:
JSR $8005
PHA
TXA
PHA
TYA
PHA
JSR pkt_enter
LDA #$1F
STA $04
JSR $6100
LDA $73C4
STA $00
LDA $73C5
STA $01
LDA $73C3
JSR $6103
LDA #$1F
JSR pkt_sel_chr
LDY #$00
htl_cp:
LDA ($00),Y
STA $6E00,Y
INY
BPL htl_cp
LDA $00
CLC
ADC #$80
STA $00
BCC htl_up
INC $01
htl_up:
LDA $2002
JSR upload_2plane_tiles
; Clear Nametable $2240..$229F (Rows 18..20) before Title prefabs draw so natural
; Intro->Title transition leaves ZERO leftover Intro Scene 4 top-row Chinese tiles!
LDA $2002
LDA #$22
STA $2006
LDA #$40
STA $2006
LDA #$00
LDX #$60
htl_clr:
STA $2007
DEX
BNE htl_clr
LDA #$06
STA $6F1B
JSR pkt_exit
PLA
TAY
PLA
TAX
PLA
RTS

hook_b0_spr0:
LDA $6FE1
BPL b0s0_chk
JMP $8832
b0s0_chk:
BNE b0s0_wait
b0s0_clr:
BIT $2002
BVS b0s0_clr
b0s0_wait:
BIT $2002
BVC b0s0_wait
LDA #$80
STA $6FE1
JMP $880A

; ===========================================================================
; CALLSITE ADAPTERS (Part 2 in $7400-$77FF, well below $7800 LZSS ring!)
; ===========================================================================
.org $7400

; --- 9. Bank 6 Pre-match / Meeting / Halftime / Menus ---
hook_b6_init:
LDA #$00
STA $6D15
STA $6D16
STA $6D14
STA $6D1A
STA $6D1C
LDX #$00
STX $D5
INX
STX $0692
RTS

hook_b6_f9:
JSR $D699
LDA #$40
SEC
SBC $6D14
LDX #$00
STX $6D14
JMP $DB14

hook_b6_tw:
; If NMI is still draining CHR_Q, return immediately so Sprite-0 portrait split stays rock-solid!
LDA $6D07
BEQ b6t_nmi_ready
RTS
b6t_nmi_ready:
; If buffered columns remain in TW_TOP/TW_BOT, emit next column!
LDX $6D16
CPX $6D15
BCS b6t_read
JMP b6t_emit
; Buffer empty: read next byte via $D699
b6t_read:
JSR $D699
CMP #$E0
BNE b6t_not_redir
JSR $D699
PHA
JSR $D699
STA $D4
PLA
STA $D3
LDA #$00
STA $D5
JMP b6t_read
b6t_not_redir:
CMP #$F0
BCC b6t_text
; Control code $F6..$FF -> jump to original Bank 6 dispatcher at $D526!
JMP $D526
b6t_text:
; If reading from RAM ($D4 < $80) and NOT $0723 Chinese name substring, it is
; Sanae's raw Japanese Hiragana Score Memo password! Because clear_hook already
; restored CHR0 on screen entry and Pool C-Dynamic only uses Katakana $94+,
; all 52 Hiragana tiles ($26..$59) are already pristine AND 'Sanae' stays crisp Chinese!
BIT $D4
BMI b6t_zh_text
BIT $0723
BMI b6t_zh_text
JMP $D53F
b6t_zh_text:
; Render chunk until byte >= $F0 into Pool C-Dynamic (4) -> TW_TOP/TW_BOT (max 32 cols)
PHA
LDA #$04
STA $6D00
LDA #$20
STA $6D0D
LDA #$00
STA $6D08
STA $6D04
STA $6D11
PLA
JSR feed_stream_byte
b6t_chunk_loop:
; Cap each typewriter chunk to 2 Chinese chars (3 cols, phase==0) so every frame stays < 35 scanlines
; and Sprite-0 portrait/blackboard split NEVER glitches!
LDA $6D04
BNE b6t_next_b
LDA $6D11
BNE b6t_next_b
LDA $6D08
CMP #$03
BCS b6t_chunk_fin
b6t_next_b:
JSR $D699
CMP #$E0
BNE b6t_chk_ctrl
JSR $D699
PHA
JSR $D699
STA $D4
PLA
STA $D3
LDA #$00
STA $D5
JMP b6t_chunk_loop
b6t_chk_ctrl:
CMP #$F0
BCS b6t_chunk_end
JSR feed_stream_byte
JMP b6t_chunk_loop
b6t_chunk_end:
; Put control byte back by decrementing $D5 so next tick processes it!
DEC $D5
JSR flush_phase
b6t_chunk_fin:
LDA $6D08
STA $6D15
LDA #$00
STA $6D16
LDY #$1F
b6t_cp:
LDA $6D60,Y
STA $6DA0,Y
LDA $6D80,Y
STA $6DD0,Y
DEY
BPL b6t_cp
; Wait for NMI to drain CHR_Q asynchronously without blocking Sprite-0 Hit!
LDA $6D07
BEQ b6t_chk_nonempty
RTS
b6t_chk_nonempty:
LDX #$00
CPX $6D15
BCC b6t_emit
JMP b6t_read
b6t_emit:
; Emit column X from TW_TOP ($6DA0) / TW_BOT ($6DD0) via original $D540 setup!
LDA #$01
STA $06D3
STA $06D7
LDA $DE
STA $06D4
LDA $DF
STA $06D5
JSR $DB09
STA $06D8
STX $06D9
LDX $6D16
LDA $6DA0,X
STA $06D6
LDA $6DD0,X
STA $06DA
INC $6D16
INC $6D14
JMP $D571

; Bank 6 Queued 2-pass ($DA2C): $0693=0 top row, $0693=1 bottom row.
hook_b6_queued:
LDA $0693
BEQ b6q_pass1
JMP b6q_emit
b6q_pass1:
; Pass 1: render ($D3/$D4) until $FF (expanding $FA..$FE via original Bank 6 handlers!)
; Right menu column ($DE & $1F >= 20, e.g. meeting menu) uses Pool C-Static (2);
; Left speech-bubble headers/lines use Pool C-Dynamic (4) so menus are NEVER overwritten!
LDA $DE
AND #$1F
CMP #$14
BCS b6q_static_pool
LDA #$04
JMP b6q_set_pool
b6q_static_pool:
LDA #$02
b6q_set_pool:
STA $6D00
LDA #$1C
STA $6D0D
LDA #$00
STA $6D08
STA $6D04
STA $6D11
b6q_loop:
JSR $D699
CMP #$E0
BNE b6q_not_redir
JSR $D699
PHA
JSR $D699
STA $D4
PLA
STA $D3
LDA #$00
STA $D5
JMP b6q_loop
b6q_not_redir:
CMP #$FF
BEQ b6q_end_str
CMP #$F0
BCC b6q_char
; Handle $FA..$FE inside queued strings via original Bank 6 handlers!
CMP #$FA
BNE b6q_chk_fb
JSR $DAAD
JMP b6q_loop
b6q_chk_fb:
CMP #$FB
BNE b6q_chk_fc
JSR $DAB6
JMP b6q_loop
b6q_chk_fc:
CMP #$FC
BNE b6q_chk_fd
JSR $DAC5
JMP b6q_loop
b6q_chk_fd:
CMP #$FD
BNE b6q_chk_fe
JSR $DAF2
JMP b6q_loop
b6q_chk_fe:
CMP #$FE
BNE b6q_loop
JSR $D5C8
JMP b6q_loop
b6q_char:
JSR feed_stream_byte
JMP b6q_loop
b6q_end_str:
; If returning from $0723 substring, pop back to main string via $D6B7!
BIT $0723
BPL b6q_done_render
LDA #$00
STA $0723
JSR $D6B7
JMP b6q_loop
b6q_done_render:
JSR flush_phase
JSR chr_flush_wait
LDA $6D08
STA $6D1B
LDY #$1B
b6q_cp:
LDA $6D60,Y
STA $6E80,Y
LDA $6D80,Y
STA $6EA0,Y
DEY
BPL b6q_cp
b6q_emit:
LDY #$00
b6q_out:
CPY $6D1B
BCS b6q_fin
LDA $0693
BNE b6q_bot
LDA $6E80,Y
JMP b6q_store
b6q_bot:
LDA $6EA0,Y
b6q_store:
LDX $C8
INC $C8
STA $033A,X
INC $0694
INY
JMP b6q_out
b6q_fin:
JMP $DA69

; --- 10. Shared Pool A2M 6-entry ROM cache + 1-entry RAM/wide cache + Pool A1S action reuse ---
; (Bank 4 Ending & Credits hooks moved cleanly to Bank 4 zero slack .org $F300!)
a2m_get:
STA $6D0D
LDA #$00
STA $6D00
BIT $66
BPL a2m_last_chk
LDX #$00
STA $6D1E
a2m_scan:
LDA $6D1E
CMP $6D1C
BCS a2m_last_chk
LDA $6DA0,X
CMP $65
BNE a2m_nxt
LDA $6DA1,X
CMP $66
BEQ a2m_hit
a2m_nxt:
TXA
CLC
ADC #$10
TAX
INC $6D1E
JMP a2m_scan
a2m_hit:
LDA $6DA2,X
STA $6D1B
LDY #$00
a2m_hcp:
LDA $6DA3,X
STA $6E80,Y
LDA $6DA9,X
STA $6EA0,Y
INX
INY
CPY #$06
BNE a2m_hcp
a2m_ret:
RTS
a2m_last_chk:
LDA $08
BNE a2m_render
LDA $65
CMP $6D19
BNE a2m_render
LDA $66
CMP $6D1A
BEQ a2m_ret
a2m_render:
LDA $65
STA $6D09
STA $6D19
LDA $66
STA $6D0A
STA $6D1A
JSR render_len_str_nowait
LDA $6D08
STA $6D1B
LDY #$0B
a2m_mcp:
LDA $6D60,Y
STA $6E80,Y
LDA $6D80,Y
STA $6EA0,Y
DEY
BPL a2m_mcp
BIT $66
BPL a2m_done_wait
LDA $6D08
CMP #$07
BCS a2m_done_wait
LDA $6D1C
CMP #$06
BCS a2m_ev
INC $6D1C
JMP a2m_gs
a2m_ev:
LDA $6D18
INC $6D18
LDY $6D18
CPY #$06
BCC a2m_gs
LDY #$00
STY $6D18
a2m_gs:
ASL A
ASL A
ASL A
ASL A
TAX
LDA $65
STA $6DA0,X
LDA $66
STA $6DA1,X
LDA $6D08
STA $6DA2,X
LDY #$00
a2m_scp:
LDA $6D60,Y
STA $6DA3,X
LDA $6D80,Y
STA $6DA9,X
INX
INY
CPY #$06
BNE a2m_scp
a2m_done_wait:
JMP wait_match_spr0_end

; --- 12. Boot Intro ($C3E3/$C421), Title ($C122), and Lineup Labels ($CCA0) ---
; Shared packet helper: disables PPU, saves ZP $00..$0A, sets $93=1.
pkt_enter:
JSR save_zp0_a
LDA #$01
STA $93
LDA #$00
STA $2000
STA $2001
RTS

pkt_exit:
LDA $1C
JSR $6103
LDA $1B
JSR pkt_sel_chr
LDA #$00
STA $93
LDA $18
STA $2001
LDA $19
STA $2000
JSR restore_zp0_a
RTS

pkt_sel_chr:
LDX #$05
psc_loop:
STA $A000
LSR A
DEX
BNE psc_loop
RTS

pkt_read_byte:
LDY #$00
LDA ($00),Y
INC $00
BNE prb_ok
INC $01
prb_ok:
RTS

upload_2plane_tiles:
JSR pkt_read_byte
STA $05
u2p_tile:
JSR pkt_read_byte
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
u2p_byte:
JSR pkt_read_byte
STA $2007
DEX
BNE u2p_byte
DEC $05
BNE u2p_tile
RTS

hook_intro_load:
LDX #$00
STX $21
PHA
TXA
PHA
TYA
PHA
JSR pkt_enter
LDA $1E
CLC
ADC #$01
STA $6F1B
LDA $1E
ASL A
CLC
ADC $1E
TAX
LDA $73B5,X
STA $00
LDA $73B6,X
STA $01
LDA $73B4,X
JSR $6103
LDA #$1F
JSR pkt_sel_chr
LDA $2002
LDA #$08
STA $2006
LDA #$00
STA $2006
LDX #$7F
hil_clr:
LDY #$10
hil_clrb:
STA $2007
DEY
BNE hil_clrb
DEX
BNE hil_clr
LDY #$00
hil_cp:
LDA ($00),Y
STA $6E00,Y
INY
BPL hil_cp
LDA $00
CLC
ADC #$80
STA $00
BCC hil_up
INC $01
hil_up:
JSR pkt_read_byte
STA $05
hil_tile:
JSR pkt_read_byte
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
hil_p0:
JSR pkt_read_byte
STA $2007
DEX
BNE hil_p0
LDA $00
SEC
SBC #$08
STA $00
BCS hil_p1s
DEC $01
hil_p1s:
LDX #$08
hil_p1:
JSR pkt_read_byte
STA $2007
DEX
BNE hil_p1
DEC $05
BNE hil_tile
JSR pkt_exit
PLA
TAY
PLA
TAX
PLA
RTS

; Bank 0 $83FD wrapper: runs original $8401..$8417 MMC1 shift loop; if NMI fired mid-write
; ($93 != 0 -> $6FE2=1) and skipped $8104/$8109, immediately restores CHR1 ($1A) & CHR0 ($1B)
; right here (still inside VBlank!) so top-half Stadium BG is NEVER stuck on CHR0!
hook_mmc1_wr:
LDX $93
BNE hmw_ret
JSR $8401
LDA $6FE2
BEQ hmw_ret
PHA
TXA
PHA
TYA
PHA
JSR rpc_chk_6fe2
PLA
TAY
PLA
TAX
PLA
hmw_ret:
RTS

; ===========================================================================
; MATCH SPRITE-0 GUARD SUITE (Part 4 in $7020-$70FF spare tail of CHR_Q page!)
; Uses 3-state $6FE1 (0=VBlank/unarmed, 1=armed past sl=-1, $80=split done) so
; stale VBlank $2002 bit 6 at sl=256..260 can NEVER false-split the top half!
; ===========================================================================
.org $7020

cms_do_split:
PHA
TXA
PHA
TYA
PHA
cms_split_now:
JSR cms_split_body
PLA
TAY
PLA
TAX
PLA
RTS

cms_split_body:
LDA #$40
JSR $83FD
LDA #$22
STA $2006
LDA #$00
STA $2006
LDA $19
AND #$FD
STA $2000
LDA $2002
LDA #$00
STA $2005
STA $2005
LDA $18
AND #$FE
STA $2001
LDA #$80
STA $6FE1
RTS

wait_match_spr0_end:
LDA $6FE1
BMI wmse_done
LDA $93
BNE wmse_done
LDA $18
AND #$18
BEQ wmse_done
LDA $05EF
AND #$02
BEQ wmse_done
LDA $0200
CMP #$F0
BCS wmse_done
PHA
TXA
PHA
TYA
PHA
LDA $6FE1
BNE wmse_wait
wmse_clr:
BIT $2002
BVS wmse_clr
wmse_wait:
BIT $2002
BVC wmse_wait
JMP cms_split_now
wmse_done:
RTS

check_match_spr0:
LDA $6FE1
BMI cms_done
LDA $93
BNE cms_done
LDA $18
AND #$18
BEQ cms_done
LDA $05EF
AND #$02
BEQ cms_done
BIT $2002
BVS cms_hi
LDA #$01
STA $6FE1
RTS
cms_hi:
LDA $6FE1
BEQ cms_done
JMP cms_do_split
cms_done:
RTS

; Fetch pre-rendered 4-col scoreboard bitmap (64 B) from Bank 13 SB_TBL into $6E40..$6E7F.
; Caller saves $00/$01 to $6D58/$6D59 and loads $73D2/$73D3 into $00/$01 before calling.
; Returns C=1 on hit, C=0 on miss; restores PRG bank $1C, $93=0, $00/$01, and CHR via fbs_exit!
fetch_b13_scoreboard:
LDA #$01
STA $93
LDA $73D1
JSR $6103
LDY #$00
fbs_scan:
LDA ($00),Y
BEQ fbs_miss
INY
CMP $66
BNE fbs_nxt
LDA ($00),Y
CMP $65
BEQ fbs_hit
fbs_nxt:
INY
INY
INY
BNE fbs_scan
fbs_hit:
INY
LDA ($00),Y
TAX
INY
LDA ($00),Y
STX $00
STA $01
LDY #$3F
fbs_cp:
LDA ($00),Y
STA $6E40,Y
DEY
BPL fbs_cp
SEC
BCS fbs_go
fbs_miss:
CLC
fbs_go:
JMP fbs_exit

; ===========================================================================
; BANK 4 ENDING & CREDITS ADAPTERS (lives in Bank 4 zero slack $F300-$F7FF: 1,280 B!)
; Safe because Bank 4 is ALWAYS mapped when Bank 4 calls $C7AC/$F907,
; and render_glyph always restores PRG bank $1C (Bank 4) before returning!
; ===========================================================================
.org $F300

hook_b4_ending:
LDA $A8
BNE b4e_emit
LDA #$02
STA $6D00
LDA #$1D
STA $6D0D
LDA #$00
STA $6D08
STA $6D04
STA $6D11
LDA $AB
STA $6D09
LDA $AC
STA $6D0A
JSR read_zsrc_raw
AND #$1F
STA $6D0B
b4e_rloop:
LDA $6D0B
BEQ b4e_rdone
DEC $6D0B
JSR read_zsrc_raw
CMP #$F0
BNE b4e_char
DEC $6D0B
JSR read_zsrc_raw
STA $A9
JMP b4e_rloop
b4e_char:
JSR feed_stream_byte
JMP b4e_rloop
b4e_rdone:
JSR flush_phase
JSR chr_flush_wait
LDA $6D08
BNE b4e_non0
LDA #$01
STA $6D08
LDA #$00
STA $6D60
STA $6D80
b4e_non0:
STA $6D17
LDY #$1D
b4e_cp:
LDA $6D60,Y
STA $6EC0,Y
LDA $6D80,Y
STA $6EE0,Y
DEY
BPL b4e_cp
b4e_emit:
LDX $A8
LDA $6EE0,X
STA $0640
LDA $6EC0,X
STA $0644
JMP $C7CA

hook_b4_credits:
STX $6F0B
LDA #$02
STA $6D00
LDA #$1C
STA $6D0D
LDA #$00
STA $6D08
STA $6D04
STA $6D11
b4c_loop:
LDY $01
INC $01
LDA ($6C),Y
CMP #$FF
BEQ b4c_done
CMP #$F0
BEQ b4c_name
CMP #$F1
BEQ b4c_rawtiles
JSR feed_stream_byte
JMP b4c_loop
b4c_name:
LDY $01
LDA ($6C),Y
INC $01
JSR $8056
b4c_nloop:
LDY $67
LDA ($65),Y
JSR feed_stream_byte
INC $67
DEC $68
BNE b4c_nloop
JMP b4c_loop
b4c_rawtiles:
JSR flush_phase
JSR chr_flush_wait
LDX $6F0B
LDY #$00
b4c_rflush:
CPY $6D08
BCS b4c_rt_go
LDA $6D80,Y
STA $0360,X
LDA $6D60,Y
STA $033D,X
INX
INY
JMP b4c_rflush
b4c_rt_go:
STX $6F0B
LDA #$00
STA $6D08
JSR $F94C
STX $6F0B
JMP b4c_loop
b4c_done:
JSR flush_phase
JSR chr_flush_wait
LDX $6F0B
LDY #$00
b4c_emit:
CPY $6D08
BCS b4c_exit
LDA $6D80,Y
STA $0360,X
LDA $6D60,Y
STA $033D,X
INX
INY
JMP b4c_emit
b4c_exit:
RTS

; ===========================================================================
; BANK 2 MATCH HUD ADAPTERS (lives in Bank 2 unused slack $FC48-$FFBF: 888 B!)
; Safe because Bank 2 is ALWAYS mapped when Bank 2 HUD calls $C68B/$C8B9/$C90D/$C926,
; and render_glyph/fetch_b13_scoreboard always restore PRG bank $1C (Bank 2)!
; ===========================================================================
.org $FC48

; --- 4. Bank 2 Match Middle Box / Pass List / 18 Shots ($C926) ---
; Isolated to Pool A2M ($6D00=0, slots 76..115 = 40 slots) + 6-entry ROM cache $6DA0..$6DFF!
hook_b2_name:
STX $6F0B
LDA #$0C
JSR a2m_get
b2n_emit:
LDX $6F0B
LDY #$00
b2n_out:
CPY $6D1B
BCS b2n_done
LDA $08
BNE b2n_top
LDA $6EA0,Y
STA $033D,X
JMP b2n_next
b2n_top:
LDA $6E80,Y
BEQ b2n_next
STA $033D,X
b2n_next:
INX
INY
JMP b2n_out
b2n_done:
JMP check_match_spr0

; --- 4b. Bank 2 Sidebar Player Name ($C90D) & Stat Labels ($C8B9) ---
; Shared 20-byte cache at $6F20 + i*20: [ptr_lo, ptr_hi, len, top[8], bot[8], pad]
;   i = 0      ($6F20): Sidebar Player Name (Pool A1P: slots 14..25, valid in $6F1F)
;   i = 1..5   ($6F34..$6F97): Sidebar Stat Labels (Pool A1S: 5 fixed 6-slot buckets 26..55)
hook_b2_pname:
STX $6F0B
LDA $6F1F
BEQ b2pn_miss
LDA $6F20
CMP $65
BNE b2pn_miss
LDA $6F21
CMP $66
BNE b2pn_miss
LDA $08
BEQ b2pn_hit
BIT $66
BPL b2pn_miss
b2pn_hit:
LDX #$00
JMP emit_cached_20
b2pn_miss:
LDA #$06
STA $6D00
LDA #$06
STA $6D0D
LDA $65
STA $6D09
LDA $66
STA $6D0A
JSR render_len_str_nowait
LDA #$01
STA $6F1F
LDX #$00
JSR store_cached_20
JSR wait_match_spr0_end
LDX #$00
JMP emit_cached_20

hook_b2_stat:
; $66 (PK header): persistent 5-col header in 10 unused radar tiles ($7386..$738F)!
; $50..$56 (sidebar stats): 6-tile Pool A1S buckets.
; Other overlay strings ($62..$65, etc.): route to Pool A2M (hook_b2_name)!
LDA $69
CMP #$66
BEQ b2st_pk_hdr
CMP #$57
BCC b2st_is_stat
JMP hook_b2_name
b2st_pk_hdr:
STX $6F0B
LDA $08
BEQ b2pk_to_emit
LDA #$01
STA $6F1C
LDA #$78
STA $6F16
LDA #$07
STA $6D00
LDA #$05
STA $6D0D
LDA $65
STA $6D09
LDA $66
STA $6D0A
JSR render_len_str_nowait
LDA $6D08
STA $6D1B
LDY #$04
b2pk_cp:
LDA $6D60,Y
STA $6E80,Y
LDA $6D80,Y
STA $6EA0,Y
DEY
BPL b2pk_cp
JSR wait_match_spr0_end
b2pk_to_emit:
JMP b2n_emit
b2st_is_stat:
STX $6F0B
LDX #$14
LDA #$00
STA $6D1E
b2st_scan:
LDA $6D1E
CMP $6F1E
BCS b2st_miss
LDA $6F20,X
CMP $65
BNE b2st_next
LDA $6F21,X
CMP $66
BEQ emit_cached_20
b2st_next:
TXA
CLC
ADC #$14
TAX
INC $6D1E
JMP b2st_scan
b2st_miss:
; Choose bucket b in 0..4 (pin bucket 0 = Stamina forever once filled; roll 1..4!)
LDA $6F1E
CMP #$05
BCS b2st_evict
TAX
INC $6F1E
JMP b2st_got_b
b2st_evict:
LDX $6F17
INC $6F17
LDA $6F17
CMP #$05
BCC b2st_got_b
LDA #$01
STA $6F17
b2st_got_b:
; Save bucket b (0..4) on stack because render_glyph uses $6D1E as temp scratch!
TXA
PHA
; $6F16 = b * 6 (each bucket owns 6 fixed tiles in Pool A1S slots 26..55!)
STA $6D1E
ASL A
CLC
ADC $6D1E
ASL A
STA $6F16
LDA #$07
STA $6D00
LDA #$08
STA $6D0D
LDA $65
STA $6D09
LDA $66
STA $6D0A
JSR render_len_str_nowait
; Cache offset X = (b + 1) * 20
PLA
TAX
INX
TXA
ASL A
ASL A
STA $6D1E
ASL A
ASL A
CLC
ADC $6D1E
TAX
PHA
JSR store_cached_20
JSR wait_match_spr0_end
PLA
TAX
emit_cached_20:
LDA $6F22,X
STA $6D1D
BEQ ec20_zero
LDY $6F0B
LDA $08
BNE ec20_top_lp
ec20_bot_lp:
LDA $6F2B,X
STA $033D,Y
INX
INY
DEC $6D1D
BNE ec20_bot_lp
TYA
TAX
JMP check_match_spr0
ec20_top_lp:
LDA $6F23,X
BEQ ec20_top_sk
STA $033D,Y
ec20_top_sk:
INX
INY
DEC $6D1D
BNE ec20_top_lp
TYA
TAX
JMP check_match_spr0
ec20_zero:
LDX $6F0B
JMP check_match_spr0

store_cached_20:
LDA $65
STA $6F20,X
LDA $66
STA $6F21,X
LDA $6D08
STA $6F22,X
LDY #$00
sc20_lp:
LDA $6D60,Y
STA $6F23,X
LDA $6D80,Y
STA $6F2B,X
INX
INY
CPY #$08
BNE sc20_lp
RTS

; --- 5. Bank 2 Match Prompts ($C68B: $F913, $F941, $F979) ---
; Isolated to Pool A2P ($6D00=8, slots 56..65 = 10 slots) + private buffer $6FC0..$6FCF!
hook_b2_prompt:
PHA
LDA $0B
CMP #$F9
BNE b2p_orig
LDA $0A
CMP #$13
BEQ b2p_yes
CMP #$41
BEQ b2p_yes
CMP #$79
BEQ b2p_yes
b2p_orig:
PLA
JMP $C65A
b2p_yes:
PLA
STX $6F0B
LDA $0D
CMP #$01
BNE b2p_emit
LDA $08
BEQ b2p_emit
LDA $6FCF
BEQ b2p_render
LDA $6FCD
CMP $0A
BNE b2p_render
LDA $6FCE
CMP $0B
BEQ b2p_emit
b2p_render:
LDA #$08
STA $6D00
LDA #$06
STA $6D0D
LDA $0A
STA $6FCD
CLC
ADC #$01
STA $6D09
LDA $0B
STA $6FCE
ADC #$00
STA $6D0A
JSR render_ff_chunk_nowait
LDA #$01
STA $6FCF
LDA $6D08
STA $6FC0
LDY #$05
b2p_cp:
LDA $6D60,Y
STA $6FC1,Y
LDA $6D80,Y
STA $6FC7,Y
DEY
BPL b2p_cp
JSR wait_match_spr0_end
b2p_emit:
LDX $6F0B
LDY $0D
DEY
CPY $6FC0
BCS b2p_blank
LDA $08
BNE b2p_top
LDA $6FC7,Y
STA $033D,X
INX
RTS
b2p_top:
LDA $6FC1,Y
BEQ b2p_skip
STA $033D,X
b2p_skip:
INX
RTS
b2p_blank:
LDA $08
BNE b2p_skip
LDA #$00
STA $033D,X
INX
JMP check_match_spr0

; --- 5b. Bank 2 Match Scoreboard Team Name ($C88F -> $62B4) ---
; 2-entry cache at $6FA0 (Slot 0) & $6FAA (Slot 1): [ptr_lo, ptr_hi, top[4], bot[4]].
; 13 special teams (12 three-char 10px + $48 Malaysia -> DaMa 12px) load pre-rendered
; 4-col bitmaps from Bank 13 into Pool A0 (0..13); 2-char teams render dynamically at 12px.
hook_b2_score:
STX $6F0B
LDA $6FE0
BEQ b2s_miss
LDA $6FA0
CMP $65
BNE b2s_chk1
LDA $6FA1
CMP $66
BNE b2s_chk1
LDX #$00
JMP b2s_emit_slot
b2s_chk1:
LDA $6FE0
CMP #$02
BCC b2s_miss
LDA $6FAA
CMP $65
BNE b2s_miss
LDA $6FAB
CMP $66
BNE b2s_miss
LDX #$0A
JMP b2s_emit_slot
b2s_miss:
LDA $6FE0
CMP #$02
BCC b2s_pool_ok
LDA #$00
STA $6FE0
STA $6F1D
b2s_pool_ok:
LDA #$05
STA $6D00
LDA $00
STA $6D58
LDA $01
STA $6D59
LDA $73D2
STA $00
LDA $73D3
STA $01
JSR fetch_b13_scoreboard
BCC b2s_dyn
JSR emit_b13_scoreboard
JMP b2s_store
b2s_dyn:
LDA #$03
STA $6D0D
LDA $65
STA $6D09
LDA $66
STA $6D0A
JSR render_len_str_nowait
LDA #$00
STA $6D63
STA $6D83
b2s_store:
LDX #$00
LDA $6FE0
BEQ b2s_slot_ok
LDX #$0A
b2s_slot_ok:
INC $6FE0
LDA $65
STA $6FA0,X
LDA $66
STA $6FA1,X
LDY #$00
b2s_st_lp:
LDA $6D60,Y
STA $6FA2,X
LDA $6D80,Y
STA $6FA6,X
INX
INY
CPY #$04
BNE b2s_st_lp
TXA
SEC
SBC #$04
TAX
b2s_emit_slot:
STX $6D1E
LDY $6F0B
LDA #$04
STA $6D1D
b2s_loop:
LDX $6D1E
LDA $08
BNE b2s_top
LDA $6FA6,X
STA $033D,Y
JMP b2s_nxt
b2s_top:
LDA $6FA2,X
BEQ b2s_nxt
STA $033D,Y
b2s_nxt:
INC $6D1E
INY
DEC $6D1D
BNE b2s_loop
TYA
TAX
JMP check_match_spr0

emit_b13_scoreboard:
LDA #$00
STA $6D08
ebs_col:
LDA $6D08
ASL A
ASL A
ASL A
ASL A
TAX
LDY #$00
ebs_cp:
LDA $6E40,X
STA $6D38,Y
INX
INY
CPY #$10
BNE ebs_cp
JSR ctc_bdr_emit
LDA $6D08
CMP #$04
BNE ebs_col
RTS

; ===========================================================================
; BANK 14 & BANK 15 DIRECT UNROLLED GLYPH COMPOSITOR (.org $C200)
; Duplicated identically at $C000..$CAFF in BOTH Bank 14 (0..703) & Bank 15 (704+):
;   $C000: NIBBLE_LO (x >> 4)
;   $C100: NIBBLE_HI ((x & $0F) << 4)
;   $C200: rg_composite_b13 (X=idx_lo, Y=idx_hi 0..2; reads ($00),Y directly!)
;   $C500/$C600/$C700: GLYPH_LO for idx 0..255, 256..511, 512..703
;   $C800/$C900/$CA00: GLYPH_HI for idx 0..255, 256..511, 512..703
;   $CB00+: 18-byte packed 1bpp glyph bitmaps!
; Zero multiply, zero 18-byte WRAM copy, zero second PRG bank switch!
; ===========================================================================
.org $C200

rg_composite_b13:
TYA
BNE rgb_hi_nz
LDA $C500,X
STA $00
LDA $C800,X
STA $01
JMP rgb_go
rgb_hi_nz:
CMP #$01
BNE rgb_hi_2
LDA $C600,X
STA $00
LDA $C900,X
STA $01
JMP rgb_go
rgb_hi_2:
LDA $C700,X
STA $00
LDA $CA00,X
STA $01
rgb_go:
LDA #$00
STA $6D38
STA $6D39
STA $6D46
STA $6D47
STA $6D48
STA $6D49
STA $6D56
STA $6D57
LDY #$00
LDA $6D04
BEQ rgb13_p0
JMP rgb13_p1

rgb13_p0:
; Col A ($6D3A..$6D45) = L0..L11 directly from ($00),Y!
LDA ($00),Y
STA $6D3A
INY
LDA ($00),Y
STA $6D3B
INY
LDA ($00),Y
STA $6D3C
INY
LDA ($00),Y
STA $6D3D
INY
LDA ($00),Y
STA $6D3E
INY
LDA ($00),Y
STA $6D3F
INY
LDA ($00),Y
STA $6D40
INY
LDA ($00),Y
STA $6D41
INY
LDA ($00),Y
STA $6D42
INY
LDA ($00),Y
STA $6D43
INY
LDA ($00),Y
STA $6D44
INY
LDA ($00),Y
STA $6D45
INY
; CUR_COL ($6D4A..$6D55) = unpacked R0..R11 (high nibble) from P0..P5 directly!
LDA ($00),Y
TAX
AND #$F0
STA $6D4A
LDA $C100,X
STA $6D4B
INY
LDA ($00),Y
TAX
AND #$F0
STA $6D4C
LDA $C100,X
STA $6D4D
INY
LDA ($00),Y
TAX
AND #$F0
STA $6D4E
LDA $C100,X
STA $6D4F
INY
LDA ($00),Y
TAX
AND #$F0
STA $6D50
LDA $C100,X
STA $6D51
INY
LDA ($00),Y
TAX
AND #$F0
STA $6D52
LDA $C100,X
STA $6D53
INY
LDA ($00),Y
TAX
AND #$F0
STA $6D54
LDA $C100,X
STA $6D55
RTS

rgb13_p1:
; One-pass L0..L11: Col B = old CUR_COL | NIBBLE_LO[L], start Col C = NIBBLE_HI[L]!
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4A
STA $6D3A
LDA $C100,X
STA $6D4A
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4B
STA $6D3B
LDA $C100,X
STA $6D4B
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4C
STA $6D3C
LDA $C100,X
STA $6D4C
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4D
STA $6D3D
LDA $C100,X
STA $6D4D
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4E
STA $6D3E
LDA $C100,X
STA $6D4E
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4F
STA $6D3F
LDA $C100,X
STA $6D4F
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D50
STA $6D40
LDA $C100,X
STA $6D50
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D51
STA $6D41
LDA $C100,X
STA $6D51
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D52
STA $6D42
LDA $C100,X
STA $6D52
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D53
STA $6D43
LDA $C100,X
STA $6D53
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D54
STA $6D44
LDA $C100,X
STA $6D54
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D55
STA $6D45
LDA $C100,X
STA $6D55
INY
; Finish Col C ($6D4A..$6D55) |= (R0..R11 >> 4) directly from P0..P5!
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4A
STA $6D4A
TXA
AND #$0F
ORA $6D4B
STA $6D4B
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4C
STA $6D4C
TXA
AND #$0F
ORA $6D4D
STA $6D4D
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D4E
STA $6D4E
TXA
AND #$0F
ORA $6D4F
STA $6D4F
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D50
STA $6D50
TXA
AND #$0F
ORA $6D51
STA $6D51
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D52
STA $6D52
TXA
AND #$0F
ORA $6D53
STA $6D53
INY
LDA ($00),Y
TAX
LDA $C000,X
ORA $6D54
STA $6D54
TXA
AND #$0F
ORA $6D55
STA $6D55
RTS
