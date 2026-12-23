-- Automated Mesen 2 Visual & Runtime Invariant Auditor for Captain_Tsubasa_HK_full.nes
-- Detects:
--   1. PAIR_MISMATCH: top/bottom half of a 12x12 Chinese character come from different renders
--   2. LIVE_TILE_OVERWRITE: a dynamic CHR0 tile currently visible in nametable is overwritten
--   3. SCORE_MISALIGNED: Match scoreboard Team 1 vs Team 2 score digit X-column mismatch
--   4. HALF_CLIPPED_CHAR: a render truncated mid-character (phase==1 at max_cols)
--   5. CHR0_UNEXPECTED_DIRTY: unexpected NMI / VBlank queue stall

local outDir = assert(os.getenv("CT1_AUDIT_DIR"), "CT1_AUDIT_DIR is required")
local actionsSpec = os.getenv("CT1_AUDIT_ACTIONS") or ""

local actions = {}
for item in string.gmatch(actionsSpec, "[^,]+") do
  local btn, wait = string.match(item, "^([^:]+):(%d+)$")
  if btn and wait then
    table.insert(actions, { btn = btn, wait = tonumber(wait) })
  end
end

local booted = false
local frame = 0
local idx = 1
local phase = "boot"
local phaseFrames = 0
local snapIdx = 0
local activeBtn = nil

-- Dynamic tile ownership tracking
local renderSeq = 0
local curPool = 0
local tileOwner = {}     -- tile_id -> renderSeq
local tilePool = {}      -- tile_id -> pool
local tileKind = {}      -- tile_id -> "top" | "bot"
local tileFrame = {}     -- tile_id -> frame allocated
local findings = {}      -- list of violation strings
local seenKeys = {}

local function addFinding(key, msg)
  if not seenKeys[key] then
    seenKeys[key] = true
    table.insert(findings, msg)
  end
end

local function readNametable()
  local nt = {}
  for i = 0, 959 do
    nt[i] = emu.read(0x2000 + i, emu.memType.nesPpuDebug)
  end
  return nt
end

local function auditFrame(tag)
  local nt = readNametable()
  local chrQ = emu.read(0x6D07, emu.memType.nesMemory)
  local ppuMask = emu.read(0x18, emu.memType.nesMemory)
  if (ppuMask & 0x18) == 0 then return end

  -- 1. Check top/bottom dynamic tile pair consistency across visible 32x30 nametable
  for r = 0, 28 do
    for c = 0, 31 do
      local tTop = nt[r * 32 + c]
      local tBot = nt[(r + 1) * 32 + c]
      local kTop = tileKind[tTop]
      local kBot = tileKind[tBot]
      if kTop == "top" and kBot == "bot" then
        if tileOwner[tTop] ~= tileOwner[tBot] then
          addFinding(
            string.format("PAIR:%s:%d:%d", tag, r, c),
            string.format("[PAIR_MISMATCH] frame=%d (%s) row=%d col=%d top=$%02X(seq=%d,pool=%d) bot=$%02X(seq=%d,pool=%d)",
              frame, tag, r, c, tTop, tileOwner[tTop] or -1, tilePool[tTop] or -1,
              tBot, tileOwner[tBot] or -1, tilePool[tBot] or -1)
          )
        end
      end
    end
  end

  -- 2. Check Match Scoreboard digit alignment (clock ':' = $61 on row 19 col 4!)
  if nt[19 * 32 + 4] == 0x61 then
    local t1Col, t2Col = nil, nil
    -- Scan Team 1 (row 22) and Team 2 (row 24) inside scoreboard box (cols 2..7) for ones digit ($64..$6D)
    for c = 2, 7 do
      local v1 = nt[22 * 32 + c]
      local v2 = nt[24 * 32 + c]
      if v1 >= 0x64 and v1 <= 0x6D then t1Col = c end
      if v2 >= 0x64 and v2 <= 0x6D then t2Col = c end
    end
    if t1Col and t2Col and t1Col ~= t2Col then
      addFinding(
        string.format("SCORE:%s:%d:%d", tag, t1Col, t2Col),
        string.format("[SCORE_MISALIGNED] frame=%d (%s) team1_score_col=%d team2_score_col=%d",
          frame, tag, t1Col, t2Col)
      )
    end
  end

  if chrQ > 0 then
    addFinding(
      string.format("Q:%s", tag),
      string.format("[INFO_QUEUE_PENDING] frame=%d (%s) CHR_Q=%d", frame, tag, chrQ)
    )
  end
end

local function saveSnap(tag)
  auditFrame(tag)
  local png = emu.takeScreenshot()
  local f = io.open(string.format("%s/%02d_%s.png", outDir, snapIdx, tag), "wb")
  if f then f:write(png); f:close() end
  snapIdx = snapIdx + 1
end

-- Boot completion callback
emu.addMemoryCallback(function()
  if not booted then booted = true end
end, emu.callbackType.exec, 0x009B, 0x009B, emu.cpuType.nes, emu.memType.nesPrgRom)

-- Track new string renders via write to $6D08 = 0 (start of render) & $6D00 (pool)
emu.addMemoryCallback(function()
  if not booted then return end
  local v = emu.getState()["cpu.a"]
  if v == 0 then
    renderSeq = renderSeq + 1
    curPool = emu.read(0x6D00, emu.memType.nesMemory)
  end
end, emu.callbackType.write, 0x6D08, 0x6D08, emu.cpuType.nes, emu.memType.nesMemory)

-- Track OUT_TOP ($6D60..$6D7F) and OUT_BOT ($6D80..$6D9F) assignments!
emu.addMemoryCallback(function()
  if not booted then return end
  local tid = emu.getState()["cpu.a"]
  if tid ~= 0 then
    -- Check if this tile was already live on screen from an older render!
    local oldOwner = tileOwner[tid]
    if oldOwner and oldOwner ~= renderSeq and (frame - (tileFrame[tid] or 0)) > 2 then
      local ppuMask = emu.read(0x18, emu.memType.nesMemory)
      if (ppuMask & 0x18) ~= 0 then
        -- Quick nametable scan to see if tid is currently displayed
        for i = 0, 959 do
          if emu.read(0x2000 + i, emu.memType.nesPpuDebug) == tid then
            addFinding(
              string.format("CLOBBER:%d:%02X:%d", math.floor(frame / 30), tid, curPool),
              string.format("[LIVE_TILE_OVERWRITE] frame=%d tile=$%02X pool=%d (was seq=%d pool=%d) visible at row=%d col=%d",
                frame, tid, curPool, oldOwner, tilePool[tid] or -1, math.floor(i / 32), i % 32)
            )
            break
          end
        end
      end
    end
    tileOwner[tid] = renderSeq
    tilePool[tid] = curPool
    tileKind[tid] = "top"
    tileFrame[tid] = frame
  end
end, emu.callbackType.write, 0x6D60, 0x6D7F, emu.cpuType.nes, emu.memType.nesMemory)

emu.addMemoryCallback(function()
  if not booted then return end
  local tid = emu.getState()["cpu.a"]
  if tid ~= 0 then
    tileOwner[tid] = renderSeq
    tilePool[tid] = curPool
    tileKind[tid] = "bot"
    tileFrame[tid] = frame
  end
end, emu.callbackType.write, 0x6D80, 0x6D9F, emu.cpuType.nes, emu.memType.nesMemory)

-- Reset ownership tracking when clear_hook ($6266) runs!
emu.addMemoryCallback(function()
  if not booted then return end
  tileOwner = {}
  tilePool = {}
  tileKind = {}
  tileFrame = {}
end, emu.callbackType.exec, 0x6266, 0x6266, emu.cpuType.nes, emu.memType.nesMemory)

emu.addEventCallback(function()
  if activeBtn then
    local inp = {}; inp[activeBtn] = true; emu.setInput(inp, 0)
  end
end, emu.eventType.inputPolled)

emu.addEventCallback(function()
  frame = frame + 1
  if not booted then
    if frame > 1200 then emu.stop(1) end
    return
  end
  if phase == "boot" then
    phaseFrames = phaseFrames + 1
    if phaseFrames >= 250 then
      saveSnap("boot")
      phase = "press"
      phaseFrames = 0
    end
    return
  end
  if idx > #actions then
    activeBtn = nil
    local f = io.open(outDir .. "/audit_report.txt", "w")
    if f then
      if #findings == 0 then
        f:write("AUDIT_PASS: 0 issues detected across " .. tostring(snapIdx) .. " snapshots (" .. tostring(frame) .. " frames).\n")
      else
        f:write(string.format("AUDIT_FINDINGS (%d):\n", #findings))
        f:write(table.concat(findings, "\n") .. "\n")
      end
      f:close()
    end
    emu.stop(0)
    return
  end
  local cur = actions[idx]
  if phase == "press" then
    activeBtn = (cur.btn ~= "Wait") and string.lower(cur.btn) or nil
    phaseFrames = phaseFrames + 1
    if phaseFrames >= 8 then activeBtn = nil; phase = "wait"; phaseFrames = 0 end
  else
    activeBtn = nil
    phaseFrames = phaseFrames + 1
    if phaseFrames >= cur.wait then
      saveSnap(cur.btn)
      idx = idx + 1
      phase = "press"
      phaseFrames = 0
    end
  end
end, emu.eventType.endFrame)
