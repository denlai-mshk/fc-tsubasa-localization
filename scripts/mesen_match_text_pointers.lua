local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local base = assert(os.getenv("CT1_CDL_BASE_SCRIPT"), "CT1_CDL_BASE_SCRIPT is required")
local words = {}
emu.addMemoryCallback(function()
    local state = emu.getState()
    local address = (emu.read(0x27, emu.memType.nesDebug)
        | emu.read(0x28, emu.memType.nesDebug) << 8) + state["cpu.y"]
    local physical, high = emu.convertAddress(address), emu.convertAddress(address + 1)
    if not physical or not high or physical.memType ~= emu.memType.nesPrgRom
        or high.memType ~= physical.memType or high.address ~= physical.address + 1 then
        local file = assert(io.open(out .. "\\match_pointer_failure.txt", "wb"))
        assert(file:write(string.format("Match text pointer is not contiguous PRG ROM: address=%04X\n", address)))
        assert(file:close())
        emu.stop(1)
        error("Match text pointer is not contiguous PRG ROM")
    end
    local value = emu.read(address, emu.memType.nesDebug)
        | emu.read(address + 1, emu.memType.nesDebug) << 8
    assert(not words[physical.address] or words[physical.address] == value, "match text pointer changed")
    words[physical.address] = value
end, emu.callbackType.exec, 0x367B, 0x367B, emu.cpuType.nes, emu.memType.nesPrgRom)
local stop = emu.stop
emu.stop = function(code)
    if code == 0 then
        local offsets = {}
        for offset in pairs(words) do offsets[#offsets + 1] = offset end
        table.sort(offsets)
        local file = assert(io.open(out .. "\\typed_pointer_words.tsv", "wb"))
        assert(file:write("prg_offset\tconsumer_prg\tvalue\n"))
        for _, offset in ipairs(offsets) do
            assert(file:write(string.format("%05X\t0367B\t%04X\n", offset, words[offset])))
        end
        assert(file:close())
    end
    stop(code)
end
local input = assert(io.open(base, "rb"))
local script = assert(input:read("*a"))
assert(input:close())
local snapshot = assert(io.open(out .. "\\match_pointer_base_script.lua", "wb"))
assert(snapshot:write(script))
assert(snapshot:close())
assert(load(script, "@" .. base))()
