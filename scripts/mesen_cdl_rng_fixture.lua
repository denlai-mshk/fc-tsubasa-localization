local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local producer = assert(os.getenv("CT1_CDL_WRAPPER_SCRIPT"), "CT1_CDL_WRAPPER_SCRIPT is required")
local used = false
emu.addMemoryCallback(function()
    if used then return end
    used = true
    local previous = emu.read(0x05BB, emu.memType.nesDebug)
    emu.write(0x05BB, 0x06, emu.memType.nesDebug)
    local log = assert(io.open(out .. "\\rng_fixture.tsv", "wb"))
    assert(log:write(string.format("prg_offset\tcpu_address\tprevious\tfixture\n01A96\t9A96\t%02X\t06\n", previous)))
    assert(log:close())
end, emu.callbackType.exec, 0x01A96, 0x01A96, emu.cpuType.nes, emu.memType.nesPrgRom)
local stop = emu.stop
emu.stop = function(code)
    assert(code ~= 0 or used, "Original-game RNG branch fixture was not reached")
    stop(code)
end
local input = assert(io.open(producer, "rb"))
local script = assert(input:read("*a"))
assert(input:close())
local snapshot = assert(io.open(out .. "\\rng_fixture_cdl.lua", "wb"))
assert(snapshot:write(script))
assert(snapshot:close())
assert(load(script, "@" .. producer))()
