local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local actions = {}
for action in string.gmatch(os.getenv("CT1_TRACE_ACTIONS") or "Start:180,Start:180,A:180", "[^,]+") do
    local name, delay = string.match(action, "^(%a+):(%d+)$")
    assert(name and delay, "Expected Button:frames")
    actions[#actions + 1] = {name = name, delay = tonumber(delay)}
end

local frame = 0
local step = 0
local nextFrame = 250
local waitForGameBoot = os.getenv("CT1_WAIT_FOR_GAME_BOOT") == "1"
if waitForGameBoot then nextFrame = nil end
local button = nil
local releaseFrame = 0
local reads = {}
local readKeys = {}
local mapperCalls = {}
local wramAccess = {}
local mask = 0
local nameCalls = {}
local cursorOam = nil
local renderedMatchMemory = nil
local ppuWrites = {}
local textRendererCalls = {}
local textRamWrites = {}
local textStreamReads = {}
local textSourceReads = {}
local textGlyphReads = {}
local textTableReads = {}
local matchTextSources = {}
local traceMatch = os.getenv("CT1_TRACE_MATCH") == "1"
local matchCalls = {}
local matchPaddingAccess = {}
local matchScreenClears = {}
local matchCalibrationReads = 0
local matchCounterStart = nil
local matchCounterTotals = {}
local matchMemoryType = emu.memType.nesChrRom
if os.getenv("CT1_DUMP_CHR_RAM") == "1" then
    matchMemoryType = assert(emu.memType.nesChrRam)
end
local matchBank = 0
local matchFontSeen = false
local matchFlagWrites = {}
local function matchCounterSnapshot()
    local totals = {}
    for tile = 0, 255 do
        totals[tile] = matchCounterTotals[tile] or 0
    end
    if matchCounterStart then
        local counters = emu.getAccessCounters(matchMemoryType, emu.counterType.readCount)
        for address = 0, 4095 do
            local tile = address // 16
            totals[tile] = totals[tile] + assert(counters[address]) - matchCounterStart[address]
        end
    end
    return totals
end
local briefingMessage = tonumber(os.getenv("CT1_BRIEFING_MESSAGE") or "-1")
local briefingOpponent = tonumber(os.getenv("CT1_BRIEFING_OPPONENT") or "-1")
local briefingFixture = briefingMessage >= 0 and briefingOpponent >= 0
local briefingInjected = false
local briefingRestored = false
local originalOpponent = nil

if briefingFixture then
    local entry = 0x1A000 + briefingMessage * 4
    local sourcePointer = emu.read(entry, emu.memType.nesPrgRom)
        | (emu.read(entry + 1, emu.memType.nesPrgRom) << 8)
    emu.addMemoryCallback(function()
        if briefingInjected then return end
        local pointer = emu.read(0xD3, emu.memType.nesDebug)
            | (emu.read(0xD4, emu.memType.nesDebug) << 8)
        if pointer ~= 0xEB03 then return end
        originalOpponent = emu.read(0x06DC, emu.memType.nesDebug)
        emu.write(0x06DC, briefingOpponent - 0x3A, emu.memType.nesDebug)
        emu.write(0xD3, sourcePointer & 0xFF, emu.memType.nesDebug)
        emu.write(0xD4, sourcePointer >> 8, emu.memType.nesDebug)
        briefingInjected = true
    end, emu.callbackType.exec, 0x19690, 0x19690, emu.cpuType.nes, emu.memType.nesPrgRom)
    emu.addMemoryCallback(function()
        if not briefingInjected or briefingRestored then return end
        local value = emu.getState()["cpu.a"]
        local bank = value & 0x0F
        if (value & 0x60) ~= 0x60 or bank == 6 or bank >= 8
            or emu.read(0x1C, emu.memType.nesDebug) ~= bank then return end
        emu.write(0x06DC, assert(originalOpponent), emu.memType.nesDebug)
        briefingRestored = true
    end, emu.callbackType.exec, 0x03FD, 0x03FD, emu.cpuType.nes, emu.memType.nesPrgRom)
end

if os.getenv("CT1_TRACE_TEXT") == "1" then
    local seen = {}
    local function traceTextCall(address)
        if #textRendererCalls >= 500 then return end
        local state = emu.getState()
        local low = emu.read(0x12, emu.memType.nesDebug)
        local high = emu.read(0x13, emu.memType.nesDebug)
        local pointer = low | (high << 8)
        local returnLow = emu.read(0x100 + ((state["cpu.sp"] + 1) & 0xFF), emu.memType.nesDebug)
        local returnHigh = emu.read(0x100 + ((state["cpu.sp"] + 2) & 0xFF), emu.memType.nesDebug)
        local returnAddress = (returnLow | (returnHigh << 8)) - 2
        local key = string.format("%04X:%04X:%04X:%04X", address, frame, pointer, returnAddress)
        if seen[key] then return end
        seen[key] = true
        local bytes = {}
        for offset = 0, 47 do
            bytes[#bytes + 1] = string.format("%02X", emu.read(pointer + offset, emu.memType.nesDebug))
        end
        textRendererCalls[#textRendererCalls + 1] = string.format(
            "frame=%d pc=%04X caller=%04X A=%02X X=%02X Y=%02X sp=%02X ptr=%04X data=%s",
            frame, address, returnAddress, state["cpu.a"], state["cpu.x"], state["cpu.y"], state["cpu.sp"],
            pointer, table.concat(bytes, " "))
    end
    for _, address in ipairs({0x018D}) do
        emu.addMemoryCallback(function()
            traceTextCall(address)
        end, emu.callbackType.exec, address, address, emu.cpuType.nes, emu.memType.nesPrgRom)
    end
    local function traceTextStreamRead()
        if #textStreamReads >= 10000 then return end
        local state = emu.getState()
        local low = emu.read(0xD3, emu.memType.nesDebug)
        local high = emu.read(0xD4, emu.memType.nesDebug)
        local pointer = low | (high << 8)
        local offset = state["cpu.y"]
        local address = (pointer + offset) & 0xFFFF
        local returnLow = emu.read(0x100 + ((state["cpu.sp"] + 1) & 0xFF), emu.memType.nesDebug)
        local returnHigh = emu.read(0x100 + ((state["cpu.sp"] + 2) & 0xFF), emu.memType.nesDebug)
        local returnAddress = (returnLow | (returnHigh << 8)) - 2
        textStreamReads[#textStreamReads + 1] = string.format(
            "frame=%d pc=%04X caller=%04X bank=%02X ptr=%04X offset=%02X address=%04X value=%02X",
            frame, 0xD69D, returnAddress, emu.read(0x1C, emu.memType.nesDebug),
            pointer, offset, address, emu.read(address, emu.memType.nesDebug))
    end
    for bank = 0, 7 do
        local prgOffset = bank * 0x4000 + 0x169D
        emu.addMemoryCallback(traceTextStreamRead, emu.callbackType.exec,
            prgOffset, prgOffset, emu.cpuType.nes, emu.memType.nesPrgRom)
    end
    emu.addMemoryCallback(function(address, value)
        if #textTableReads >= 10000 then return end
        local state = emu.getState()
        textTableReads[#textTableReads + 1] = string.format(
            "frame=%d pc=%04X bank=%02X prg=%05X value=%02X",
            frame, state["cpu.pc"], emu.read(0x1C, emu.memType.nesDebug), address, value)
    end, emu.callbackType.read, 0x1A000, 0x1A0AF, emu.cpuType.nes, emu.memType.nesPrgRom)
    emu.addMemoryCallback(function()
        if #textSourceReads >= 10000 then return end
        local state = emu.getState()
        local sourcePointer = emu.read(0x65, emu.memType.nesDebug)
            | (emu.read(0x66, emu.memType.nesDebug) << 8)
        local sourceAddress = (sourcePointer + state["cpu.y"]) & 0xFFFF
        textSourceReads[#textSourceReads + 1] = string.format(
            "frame=%d pc=%04X bank=%02X ptr=%04X index=%02X address=%04X value=%02X",
            frame, state["cpu.pc"], emu.read(0x1C, emu.memType.nesDebug),
            sourcePointer, state["cpu.y"], sourceAddress,
            emu.read(sourceAddress, emu.memType.nesDebug))
    end, emu.callbackType.exec, 0x8928, 0x8928, emu.cpuType.nes, emu.memType.nesPrgRom)
    emu.addMemoryCallback(function()
        if #textGlyphReads >= 10000 then return end
        local state = emu.getState()
        local returnLow = emu.read(0x100 + ((state["cpu.sp"] + 1) & 0xFF), emu.memType.nesDebug)
        local returnHigh = emu.read(0x100 + ((state["cpu.sp"] + 2) & 0xFF), emu.memType.nesDebug)
        local returnAddress = (returnLow | (returnHigh << 8)) - 2
        local outerLow = emu.read(0x100 + ((state["cpu.sp"] + 3) & 0xFF), emu.memType.nesDebug)
        local outerHigh = emu.read(0x100 + ((state["cpu.sp"] + 4) & 0xFF), emu.memType.nesDebug)
        local outerAddress = (outerLow | (outerHigh << 8)) - 2
        textGlyphReads[#textGlyphReads + 1] = string.format(
            "frame=%d pc=%04X caller=%04X outer=%04X bank=%02X value=%02X ptrD3D4=%02X%02X d5=%02X",
            frame, 0xADB2, returnAddress, outerAddress,
            emu.read(0x1C, emu.memType.nesDebug), state["cpu.a"], emu.read(0xD4, emu.memType.nesDebug),
            emu.read(0xD3, emu.memType.nesDebug), emu.read(0xD5, emu.memType.nesDebug))
    end, emu.callbackType.exec, 0x2DB2, 0x2DB2, emu.cpuType.nes, emu.memType.nesPrgRom)
    emu.addMemoryCallback(function(address, value)
        if address < 0x0315 or emu.getState()["cpu.pc"] == 0x80B8 or #textRamWrites >= 10000 then return end
        local state = emu.getState()
        local returnLow = emu.read(0x100 + ((state["cpu.sp"] + 1) & 0xFF), emu.memType.nesDebug)
        local returnHigh = emu.read(0x100 + ((state["cpu.sp"] + 2) & 0xFF), emu.memType.nesDebug)
        local returnAddress = (returnLow | (returnHigh << 8)) - 2
        textRamWrites[#textRamWrites + 1] = string.format(
            "frame=%d pc=%04X caller=%04X bank=%02X address=%04X value=%02X A=%02X X=%02X Y=%02X ptr00=%02X%02X ptr12=%02X%02X ptrd3=%02X%02X idxd5=%02X",
            frame, state["cpu.pc"], returnAddress, emu.read(0x1C, emu.memType.nesDebug), address, value,
            state["cpu.a"], state["cpu.x"], state["cpu.y"],
            emu.read(0x01, emu.memType.nesDebug), emu.read(0x00, emu.memType.nesDebug),
            emu.read(0x13, emu.memType.nesDebug), emu.read(0x12, emu.memType.nesDebug),
            emu.read(0xD4, emu.memType.nesDebug), emu.read(0xD3, emu.memType.nesDebug),
            emu.read(0xD5, emu.memType.nesDebug))
    end, emu.callbackType.write, 0x0300, 0x03FF, emu.cpuType.nes)
    local function traceMatchTextSource()
        if #matchTextSources >= 5000 then return end
        local state = emu.getState()
        local descriptor = emu.read(0x0A, emu.memType.nesDebug)
            | (emu.read(0x0B, emu.memType.nesDebug) << 8)
        local index = emu.read(0x0D, emu.memType.nesDebug)
        local source = descriptor + index
        if state["cpu.pc"] == 0xC65A
            and not (source >= 0xF914 and source <= 0xF919
                or source >= 0xF942 and source <= 0xF947
                or source >= 0xF97A and source <= 0xF97F) then return end
        local pointer = emu.read(0x65, emu.memType.nesDebug)
            | (emu.read(0x66, emu.memType.nesDebug) << 8)
        local buffer = {}
        for offset = 0, 12 do
            buffer[#buffer + 1] = string.format("%02X", emu.read(0x0681 + offset, emu.memType.nesDebug))
        end
        matchTextSources[#matchTextSources + 1] = string.format(
            "frame=%d pc=%04X source=%04X byte=%02X X=%02X row=%02X descriptor=%04X index=%02X popup=%04X move=%02X length=%02X source65=%04X buffer=%s",
            frame, state["cpu.pc"], source, state["cpu.a"], state["cpu.x"],
            emu.read(0x08, emu.memType.nesDebug), descriptor, index,
            emu.read(0x02, emu.memType.nesDebug) | (emu.read(0x03, emu.memType.nesDebug) << 8),
            emu.read(0x0699, emu.memType.nesDebug), emu.read(0x68, emu.memType.nesDebug),
            pointer, table.concat(buffer, " "))
    end
    for _, address in ipairs({0x865A, 0x87D7}) do
        emu.addMemoryCallback(traceMatchTextSource, emu.callbackType.exec,
            address, address, emu.cpuType.nes, emu.memType.nesPrgRom)
    end
end

if os.getenv("CT1_TRACE_PPU_WRITES") == "1" then
    emu.addMemoryCallback(function(address, value)
        if address ~= 0x2007 then return end
        local state = emu.getState()
        local ppuAddress = state["ppu.videoRamAddr"] or 0
        local pc = state["cpu.pc"]
        ppuWrites[#ppuWrites + 1] = string.format(
            "frame=%d pc=%04X ppu=%04X value=%02X",
            frame, pc, ppuAddress, value)
    end, emu.callbackType.write, 0x2000, 0x2007, emu.cpuType.nes)
end

if os.getenv("CT1_ALL_JAPAN_SQUAD") == "1" then
    emu.addMemoryCallback(function()
        emu.write(0x06DE, 1, emu.memType.nesDebug)
        emu.write(0x06DC, 0x15, emu.memType.nesDebug)
        emu.write(0x0650, 7, emu.memType.nesDebug)
    end, emu.callbackType.exec, 0x4872, 0x4872, emu.cpuType.nes, emu.memType.nesPrgRom)
end
emu.addMemoryCallback(function()
    local id = emu.getState()["cpu.a"]
    nameCalls[id] = (nameCalls[id] or 0) + 1
end, emu.callbackType.exec, 0x49B9, 0x49B9, emu.cpuType.nes, emu.memType.nesPrgRom)

if os.getenv("CT1_TRACE_ENGINE") == "1" then
    emu.addMemoryCallback(function(_, value)
        mask = value
    end, emu.callbackType.write, 0x2001, 0x2001, emu.cpuType.nes)
    emu.addMemoryCallback(function()
        local state = emu.getState()
        mapperCalls[#mapperCalls + 1] = string.format(
            "frame=%d A=%02X prg=%02X chr0=%02X chr1=%02X mask=%02X lock=%02X",
            frame, state["cpu.a"], emu.read(0x1C, emu.memType.nesDebug),
            emu.read(0x1B, emu.memType.nesDebug), emu.read(0x1A, emu.memType.nesDebug),
            mask, emu.read(0x93, emu.memType.nesDebug))
    end, emu.callbackType.exec, 0x3FD, 0x3FD, emu.cpuType.nes, emu.memType.nesPrgRom)
    for _, kind in ipairs({emu.callbackType.read, emu.callbackType.write, emu.callbackType.exec}) do
        emu.addMemoryCallback(function(address)
            local key = string.format("kind=%d address=%04X", kind, address)
            wramAccess[key] = (wramAccess[key] or 0) + 1
        end, kind, 0x6000, 0x7FFF, emu.cpuType.nes)
    end
end

if traceMatch then
    emu.addMemoryCallback(function()
        if matchFontSeen then
            matchScreenClears[#matchScreenClears + 1] = string.format("frame=%d", frame)
            matchCounterTotals = matchCounterSnapshot()
            matchCounterStart = nil
        end
        matchFontSeen = false
    end, emu.callbackType.exec, 0x038F, 0x038F, emu.cpuType.nes, emu.memType.nesPrgRom)
    emu.addMemoryCallback(function(_, value)
        if #matchFlagWrites >= 1000 then return end
        local state = emu.getState()
        local stack = {}
        for i = 1, 8 do
            stack[#stack + 1] = string.format("%02X",
                emu.read(0x100 + ((state["cpu.sp"] + i) & 0xFF), emu.memType.nesDebug))
        end
        matchFlagWrites[#matchFlagWrites + 1] = string.format(
            "frame=%d pc=%04X bank=%02X value=%02X stack=%s", frame, state["cpu.pc"],
            matchBank, value, table.concat(stack, " "))
    end, emu.callbackType.write, 0x6F0C, 0x6F0C, emu.cpuType.nes)
    emu.addMemoryCallback(function(_, value)
        matchBank = value
    end, emu.callbackType.write, 0x1C, 0x1C, emu.cpuType.nes)
    local function traceMatchCall()
        local state = emu.getState()
        local name = emu.read(0x69, emu.memType.nesDebug)
        if state["cpu.pc"] == 0xC8B9 and name >= 0x50 and name <= 0x56 then
            if not matchFontSeen then
                local counters = emu.getAccessCounters(matchMemoryType, emu.counterType.readCount)
                matchCounterStart = {}
                for address = 0, 4095 do
                    matchCounterStart[address] = assert(counters[address])
                end
            end
            matchFontSeen = true
        end
        if #matchCalls >= 2000 then return end
        if state["cpu.pc"] ~= 0xC8B9
            and emu.read(0x3C, emu.memType.nesDebug) ~= 0x80 then return end
        matchCalls[#matchCalls + 1] = string.format(
            "frame=%d pc=%04X A=%02X X=%02X Y=%02X name=%02X row=%02X mask=%02X state=%02X",
            frame, state["cpu.pc"], state["cpu.a"], state["cpu.x"], state["cpu.y"],
            emu.read(0x69, emu.memType.nesDebug), emu.read(0x08, emu.memType.nesDebug),
            emu.read(0x18, emu.memType.nesDebug), emu.read(0x3C, emu.memType.nesDebug))
    end
    for offset = 0, 0x1B, 3 do
        emu.addMemoryCallback(traceMatchCall, emu.callbackType.exec,
            0x8000 + offset, 0x8000 + offset, emu.cpuType.nes, emu.memType.nesPrgRom)
    end
    emu.addMemoryCallback(traceMatchCall, emu.callbackType.exec,
        0x88B9, 0x88B9, emu.cpuType.nes, emu.memType.nesPrgRom)
    for _, kind in ipairs({emu.callbackType.read, emu.callbackType.exec}) do
        emu.addMemoryCallback(function(address)
            local key = string.format("kind=%d prg=%05X", kind, address)
            matchPaddingAccess[key] = (matchPaddingAccess[key] or 0) + 1
        end, kind, 0xBC40, 0xBFBF, emu.cpuType.nes, emu.memType.nesPrgRom)
    end
    -- Calibrate native counters without running Lua for every font-page fetch.
    emu.addMemoryCallback(function()
        if matchFontSeen then matchCalibrationReads = matchCalibrationReads + 1 end
    end, emu.callbackType.read, 0x640, 0x64F, emu.cpuType.nes, matchMemoryType)
end

emu.addMemoryCallback(function(address, value)
    local state = emu.getState()
    local pc = state["cpu.pc"]
    local key = string.format("%04X:%04X", pc, address)
    if readKeys[key] then return end
    readKeys[key] = true
    local stack = {}
    for i = 1, 12 do
        stack[#stack + 1] = string.format("%02X", emu.read(0x100 + ((state["cpu.sp"] + i) % 256), emu.memType.nesDebug))
    end
    reads[#reads + 1] = string.format(
        "frame=%d pc=%04X address=%04X value=%02X A=%02X X=%02X Y=%02X stack=%s",
        frame, pc, address, value, state["cpu.a"], state["cpu.x"], state["cpu.y"], table.concat(stack, " "))
end, emu.callbackType.read, 0x3D65, 0x3D68, emu.cpuType.nes, emu.memType.nesPrgRom)

local tileReads = {}
emu.addMemoryCallback(function(address)
    local tile = (address & 0xFFF) // 16
    if not tileReads[tile] then
        tileReads[tile] = {first = frame, count = 0}
    end
    tileReads[tile].count = tileReads[tile].count + 1
end, emu.callbackType.read, 0x000, 0xFFF, emu.cpuType.nes, emu.memType.nesChrRom)

local paddingReads = 0
emu.addMemoryCallback(function()
    paddingReads = paddingReads + 1
end, emu.callbackType.read, 0x7FDA, 0x7FF9, emu.cpuType.nes, emu.memType.nesPrgRom)

local function writeFile(name, bytes)
    local file = assert(io.open(out .. "\\" .. name, "wb"))
    assert(file:write(bytes))
    file:close()
end

if waitForGameBoot then
    local bootSeen = false
    emu.addMemoryCallback(function()
        if bootSeen then return end
        bootSeen = true
        nextFrame = frame + 250
        writeFile("game-boot.txt", string.format("entry=809B frame=%d first_input_frame=%d\n", frame, nextFrame))
    end, emu.callbackType.exec, 0x009B, 0x009B, emu.cpuType.nes, emu.memType.nesPrgRom)
end

local function memoryBytes(kind, size, start)
    assert(size % 4 == 0, "Memory dump size must be divisible by four")
    local bytes = {}
    for address = 0, size - 1, 4 do
        bytes[#bytes + 1] = string.pack("<I4", emu.read32((start or 0) + address, kind))
    end
    return table.concat(bytes)
end

local function dumpMemory(name, kind, size, start)
    writeFile(name, memoryBytes(kind, size, start))
end

local function snapshot(label, renderedCursorOam)
    writeFile(label .. ".png", emu.takeScreenshot())
    if traceMatch then
        local rendered = assert(renderedMatchMemory, "Missing preceding rendered-frame memory")
        writeFile(label .. ".rendered.ppu", rendered.ppu)
        writeFile(label .. ".rendered.font-chr", rendered.font)
        writeFile(label .. ".rendered.wram", rendered.wram)
    end
    writeFile(label .. ".cursor-oam", assert(renderedCursorOam))
    if os.getenv("CT1_TRACE_PPU_WRITES") == "1" then
        writeFile(label .. ".vram-writes.txt", table.concat(ppuWrites, "\n"))
        ppuWrites = {}
    end
    dumpMemory(label .. ".ram", emu.memType.nesInternalRam, 0x800)
    dumpMemory(label .. ".ppu", emu.memType.nesPpuDebug, 0x4000)
    dumpMemory(label .. ".wram", emu.memType.nesDebug, 0x2000, 0x6000)
    dumpMemory(label .. ".oam", emu.memType.nesSpriteRam, 0x100)
    if os.getenv("CT1_DUMP_CHR_RAM") == "1" then
        dumpMemory(label .. ".font-chr", assert(emu.memType.nesChrRam), 0x1000)
    end
    local lines = {}
    for key, value in pairs(emu.getState()) do
        lines[#lines + 1] = key .. "=" .. tostring(value)
    end
    for key, value in pairs(emu.getInput(0)) do
        lines[#lines + 1] = "input." .. key .. "=" .. tostring(value)
    end
    table.sort(lines)
    writeFile(label .. ".state", table.concat(lines, "\n"))
    if os.getenv("CT1_TRACE_TEXT") == "1" then
        writeFile("text-renderers.txt", table.concat(textRendererCalls, "\n"))
        writeFile("text-ram-writes.txt", table.concat(textRamWrites, "\n"))
        writeFile("text-stream-reads.txt", table.concat(textStreamReads, "\n"))
        writeFile("text-source-reads.txt", table.concat(textSourceReads, "\n"))
        writeFile("text-glyph-reads.txt", table.concat(textGlyphReads, "\n"))
        writeFile("text-table-reads.txt", table.concat(textTableReads, "\n"))
        writeFile("match-text-sources.txt", table.concat(matchTextSources, "\n"))
    end
    writeFile("name_reads.txt", table.concat(reads, "\n"))
    local calls = {}
    for id, count in pairs(nameCalls) do
        calls[#calls + 1] = string.format("id=%02X calls=%d", id, count)
    end
    table.sort(calls)
    writeFile("name_calls.txt", table.concat(calls, "\n"))
    local usage = {"padding_reads=" .. paddingReads}
    for tile, counts in pairs(tileReads) do
        usage[#usage + 1] = string.format("tile=%02X first_frame=%d reads=%d", tile, counts.first, counts.count)
    end
    table.sort(usage)
    writeFile("glyph_usage.txt", table.concat(usage, "\n"))
    if traceMatch then
        writeFile("match_calls.txt", table.concat(matchCalls, "\n"))
        writeFile("match_flag_writes.txt", table.concat(matchFlagWrites, "\n"))
        writeFile("match_screen_clears.txt", table.concat(matchScreenClears, "\n"))
        local padding = {}
        for key, count in pairs(matchPaddingAccess) do
            padding[#padding + 1] = key .. " count=" .. count
        end
        table.sort(padding)
        writeFile("match_padding_access.txt", table.concat(padding, "\n"))
        local tiles = {}
        local totals = matchCounterSnapshot()
        assert(totals[0x64] == matchCalibrationReads, "CHR access-counter calibration failed")
        for tile = 0, 255 do
            if totals[tile] > 0 then
                tiles[#tiles + 1] = string.format("tile=%02X reads=%d", tile, totals[tile])
            end
        end
        table.sort(tiles)
        writeFile("match_glyph_usage.txt", table.concat(tiles, "\n"))
        local slots = {}
        for tile = 0, 255 do
            slots[#slots + 1] = string.format("%02X", tile)
        end
        writeFile("match_observer_slots.txt", table.concat(slots, " "))
        writeFile("match_observer_calibration.txt", string.format(
            "tile=64 callback_reads=%d counter_reads=%d\n", matchCalibrationReads, totals[0x64]))
    end
    if os.getenv("CT1_TRACE_ENGINE") == "1" then
        writeFile("mapper_calls.txt", table.concat(mapperCalls, "\n"))
        local accesses = {}
        for key, count in pairs(wramAccess) do
            accesses[#accesses + 1] = key .. " count=" .. count
        end
        table.sort(accesses)
        writeFile("wram_access.txt", table.concat(accesses, "\n"))
    end
    emu.log(label .. ": frame=" .. frame)
end

emu.addEventCallback(function()
    assert(emu.getInput(0).start ~= nil, "Port 1 must be an NES controller")
    local input = {a = false, b = false, select = false, start = false,
                   up = false, down = false, left = false, right = false}
    if button and frame < releaseFrame then
        input[button] = true
    end
    emu.setInput(input, 0)
end, emu.eventType.inputPolled)

emu.addEventCallback(function()
    -- takeScreenshot returns the preceding decoded frame, not the next OAM buffer.
    local renderedCursorOam = cursorOam
    local cursorBytes = {}
    for address = 0, 15, 4 do
        cursorBytes[#cursorBytes + 1] = string.pack("<I4", emu.read32(address, emu.memType.nesSpriteRam))
    end
    cursorOam = table.concat(cursorBytes)
    frame = frame + 1
    if traceMatch and nextFrame and frame == nextFrame - 1 then
        renderedMatchMemory = {
            ppu = memoryBytes(emu.memType.nesPpuDebug, 0x4000),
            font = memoryBytes(matchMemoryType, 0x1000),
            wram = memoryBytes(emu.memType.nesDebug, 0x2000, 0x6000)
        }
    end
    if frame ~= nextFrame then return end
    snapshot(string.format("%02d", step), renderedCursorOam)
    step = step + 1
    if step > #actions then
        if briefingFixture then
            assert(briefingInjected, "Briefing fixture was never reached")
            assert(briefingRestored, "Briefing fixture did not restore the original opponent")
        end
        if os.getenv("CT1_DUMP_CHR_RAM") == "1" then
            dumpMemory("final.chr-ram", assert(emu.memType.nesChrRam), 0x20000)
        end
        writeFile("completed.txt", "all snapshots completed\n")
        emu.stop(0)
        return
    end
    local action = actions[step]
    button = action.name ~= "Wait" and string.lower(action.name) or nil
    releaseFrame = frame + 8
    nextFrame = frame + 8 + action.delay
end, emu.eventType.endFrame)
