local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local source = assert(os.getenv("CT1_CDL_BASE_SCRIPT"), "CT1_CDL_BASE_SCRIPT is required")
local stop = emu.stop
local pointers = {}
local failed = false
local function abort(message)
    if failed then return end
    failed = true
    local file = assert(io.open(out .. "\\pointer_capture_failure.txt", "wb"))
    assert(file:write(message .. "\n"))
    assert(file:close())
    stop(1)
    error(message)
end
local function capture(address, consumer)
    if failed then return end
    local physical = emu.convertAddress(address)
    local high = emu.convertAddress(address + 1)
    if not physical or not high or physical.memType ~= emu.memType.nesPrgRom
        or high.memType ~= physical.memType or high.address ~= physical.address + 1 then
        abort(string.format("Pointer word is not contiguous PRG ROM: address=%04X consumer=%05X", address, consumer))
        return
    end
    local value = emu.read(address, emu.memType.nesDebug)
        | (emu.read(address + 1, emu.memType.nesDebug) << 8)
    local key = physical.address * 65536 + consumer
    local entry = pointers[key]
    if entry and entry.value ~= value then abort("Original pointer word changed during capture") end
    pointers[key] = {offset = physical.address, consumer = consumer, value = value}
end
emu.addMemoryCallback(function()
    local base = emu.read(0x14, emu.memType.nesDebug)
        | (emu.read(0x15, emu.memType.nesDebug) << 8)
    capture((base + emu.getState()["cpu.y"]) & 0xFFFF, 0x0356)
end, emu.callbackType.exec, 0x0356, 0x0356, emu.cpuType.nes, emu.memType.nesPrgRom)
emu.addMemoryCallback(function()
    capture(0xC000 + emu.getState()["cpu.x"], 0x03F0)
end, emu.callbackType.exec, 0x03F0, 0x03F0, emu.cpuType.nes, emu.memType.nesPrgRom)
emu.addMemoryCallback(function()
    local base = emu.read(0xD0, emu.memType.nesDebug)
        | (emu.read(0xD1, emu.memType.nesDebug) << 8)
    local index = emu.read(0xD2, emu.memType.nesDebug)
    if index == 255 then abort("Text pointer crosses the native byte-sized script cursor") end
    capture((base + index) & 0xFFFF, 0x19686)
end, emu.callbackType.exec, 0x19686, 0x19686, emu.cpuType.nes, emu.memType.nesPrgRom)
emu.addMemoryCallback(function()
    capture(0xE170 + emu.getState()["cpu.x"], 0x19ACD)
end, emu.callbackType.exec, 0x19ACD, 0x19ACD, emu.cpuType.nes, emu.memType.nesPrgRom)
emu.stop = function(code)
    if failed then stop(1); return end
    if code == 0 then
        local keys = {}
        for key in pairs(pointers) do keys[#keys + 1] = key end
        table.sort(keys)
        local file = assert(io.open(out .. "\\typed_pointer_words.tsv", "wb"))
        assert(file:write("prg_offset\tconsumer_prg\tvalue\n"))
        for _, key in ipairs(keys) do
            local entry = pointers[key]
            assert(file:write(string.format("%05X\t%05X\t%04X\n", entry.offset, entry.consumer, entry.value)))
        end
        assert(file:close())
    end
    stop(code)
end
local input = assert(io.open(source, "rb"))
local script = assert(input:read("*a"))
assert(input:close())
local snapshot = assert(io.open(out .. "\\pointer_base_script.lua", "wb"))
assert(snapshot:write(script))
assert(snapshot:close())
assert(load(script, "@" .. source))()
