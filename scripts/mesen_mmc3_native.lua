local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local guardsPath = assert(os.getenv("CT1_MMC3_OPCODE_GUARD"), "CT1_MMC3_OPCODE_GUARD is required")
local base = assert(os.getenv("CT1_CDL_BASE_SCRIPT"), "CT1_CDL_BASE_SCRIPT is required")
local guards = {}
for line in io.lines(guardsPath) do
    local offset, pc = assert(string.match(line, "^(%x+)\t(%x+)$"))
    guards[tonumber(offset, 16) * 65536 + tonumber(pc, 16)] = true
end
local entered = false
local recentPc, recentPhysical, recentType = {}, {}, {}
local pointerWrites = {}
local writeCursor = 0
local cursor = 0
local failed = false
local function recentEntry(index)
    if not recentPc[index] then return nil end
    return string.format("pc=%04X physical=%05X type=%d",
        recentPc[index], recentPhysical[index], recentType[index])
end
local function fail(message)
    if failed then return end
    failed = true
    local file = assert(io.open(out .. "\\native_guard_failure.txt", "wb"))
    assert(file:write(message .. "\n"))
    for index = 1, 64 do
        local entry = recentEntry((cursor + index - 1) % 64 + 1)
        if entry then assert(file:write(entry .. "\n")) end
    end
    for index = 1, 128 do
        local entry = pointerWrites[(writeCursor + index - 1) % 128 + 1]
        if entry then assert(file:write(entry .. "\n")) end
    end
    assert(file:close())
    local bytes = {}
    for address = 0, 0x7FF do
        bytes[#bytes + 1] = string.char(emu.read(address, emu.memType.nesDebug))
    end
    local ram = assert(io.open(out .. "\\native_guard_failure.ram", "wb"))
    assert(ram:write(table.concat(bytes)))
    assert(ram:close())
    emu.stop(1)
    error(message)
end
emu.addMemoryCallback(function(pc)
    if failed then return end
    local physical = emu.convertAddress(pc)
    if not physical then fail(string.format("Unmapped MMC3 execution pc=%04X", pc)) end
    cursor = cursor % 64 + 1
    recentPc[cursor], recentPhysical[cursor], recentType[cursor] = pc, physical.address, physical.memType
    if pc == 0xED9A then
        local state = emu.getState()
        if state["cpu.a"] % 128 >= 109 then
            fail(string.format("Native name index exceeds typed table A=%02X X=%02X Y=%02X SP=%02X",
                state["cpu.a"], state["cpu.x"], state["cpu.y"], state["cpu.sp"]))
        end
    end
    if not entered and pc == 0x809B then entered = true end
    if pc >= 0x6260 and pc <= 0x62FB or pc == 0x03D0 or pc == 0x03D5 then return end
    if not entered and (pc >= 0xFFDA or pc >= 0x6300 and pc < 0x6400
        or physical.memType == emu.memType.nesPrgRom
        and (physical.address >= 8 * 0x4000 and physical.address < 8 * 0x4000 + 256
            or physical.address >= 8 * 0x4000 + 0x200 and physical.address < 8 * 0x4000 + 0x300)) then return end
    local offset = physical.address
    if physical.memType == emu.memType.nesPrgRom and offset >= 31 * 0x4000 then
        offset = offset - 31 * 0x4000
    end
    if physical.memType == emu.memType.nesPrgRom and guards[offset * 65536 + pc] then return end
    local state = emu.getState()
    local message = string.format("Unverified MMC3 execution pc=%04X source_prg=%05X type=%d A=%02X X=%02X Y=%02X SP=%02X",
        pc, offset, physical.memType, state["cpu.a"], state["cpu.x"], state["cpu.y"], state["cpu.sp"])
    fail(message)
end, emu.callbackType.exec, 0x0000, 0xFFFF, emu.cpuType.nes)
emu.addMemoryCallback(function(address, value)
    if not failed then
        writeCursor = writeCursor % 128 + 1
        pointerWrites[writeCursor] = string.format("task_write address=%04X value=%02X E0=%02X %s",
            address, value, emu.read(0xE0, emu.memType.nesDebug), recentEntry(cursor) or "before first instruction")
    end
end, emu.callbackType.write, 0x00E0, 0x00E2, emu.cpuType.nes)
emu.addMemoryCallback(function(_, value)
    if not failed and value >= 8 then
        fail(string.format("Native phase table overrun value=%02X %s", value, recentEntry(cursor)))
    end
end, emu.callbackType.write, 0x03CA, 0x03CA, emu.cpuType.nes)
emu.addEventCallback(function()
    if not failed and emu.read(0x62FF, emu.memType.nesDebug) ~= 0 then
        fail("MMC3 frontend rejected an unsupported native request")
    end
end, emu.eventType.endFrame)
local register = emu.addMemoryCallback
emu.addMemoryCallback = function(callback, kind, first, last, ...)
    local cpu, memory = ...
    if kind == emu.callbackType.exec and first == 0x009B and last == 0x009B
        and cpu == emu.cpuType.nes and memory == emu.memType.nesPrgRom then
        -- Adapt the shared trace's physical boot hook to the relocated fixed bank.
        first = first + 31 * 0x4000
        last = first
    end
    return register(callback, kind, first, last, ...)
end
dofile(base)
emu.addMemoryCallback = register
