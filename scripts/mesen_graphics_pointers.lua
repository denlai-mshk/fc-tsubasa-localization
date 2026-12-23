local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local base = assert(os.getenv("CT1_CDL_BASE_SCRIPT"), "CT1_CDL_BASE_SCRIPT is required")
local stop = emu.stop
local words = {}
local failed = false
local function abort(message)
    if failed then return end
    failed = true
    local file = assert(io.open(out .. "\\graphics_pointer_failure.txt", "wb"))
    assert(file:write(message .. "\n"))
    assert(file:close())
    stop(1)
    error(message)
end
for _, hook in ipairs({
    {0x32F4, 0x45, false, "plain"},
    {0x33C5, 0x45, true, "plain"},
    {0x350B, 0x00, false, "packed"},
    {0x3520, 0x27, true, "plain"},
    {0x361A, 0x27, true, "plain"},
    {0x38D8, 0, false, "ui"},
    {0x3911, 0x2B, true, "plain"},
}) do
    local consumer, zeroPage, indexed, kind = table.unpack(hook)
    emu.addMemoryCallback(function()
        if failed then return end
        local state = emu.getState()
        local address
        if kind == "ui" then
            address = 0xBA9A + state["cpu.x"]
        else
            address = emu.read(zeroPage, emu.memType.nesDebug)
                | (emu.read(zeroPage + 1, emu.memType.nesDebug) << 8)
            if indexed then address = address + state["cpu.y"] end
        end
        address = address & 0xFFFF
        local physical, high = emu.convertAddress(address), emu.convertAddress(address + 1)
        if not physical or not high or physical.memType ~= emu.memType.nesPrgRom
            or high.memType ~= physical.memType or high.address ~= physical.address + 1 then
            abort(string.format("Graphics pointer is not contiguous PRG ROM: consumer=%05X address=%04X", consumer, address))
            return
        end
        local value = emu.read(address, emu.memType.nesDebug)
            | (emu.read(address + 1, emu.memType.nesDebug) << 8)
        local key = physical.address * 65536 + consumer
        local previous = words[key]
        if previous and previous.value ~= value then abort("Graphics pointer changed during observation"); return end
        words[key] = {offset = physical.address, consumer = consumer, value = value, kind = kind == "packed" and "packed" or "plain"}
    end, emu.callbackType.exec, consumer, consumer, emu.cpuType.nes, emu.memType.nesPrgRom)
end
emu.stop = function(code)
    if failed then stop(1); return end
    if code == 0 then
        local keys = {}
        for key in pairs(words) do keys[#keys + 1] = key end
        table.sort(keys)
        local file = assert(io.open(out .. "\\graphics_pointer_words.tsv", "wb"))
        assert(file:write("prg_offset\tconsumer_prg\tvalue\tkind\n"))
        for _, key in ipairs(keys) do
            local word = words[key]
            assert(file:write(string.format("%05X\t%05X\t%04X\t%s\n", word.offset, word.consumer, word.value, word.kind)))
        end
        assert(file:close())
    end
    stop(code)
end
local input = assert(io.open(base, "rb"))
local script = assert(input:read("*a"))
assert(input:close())
local snapshot = assert(io.open(out .. "\\graphics_base_script.lua", "wb"))
assert(snapshot:write(script))
assert(snapshot:close())
assert(load(script, "@" .. base))()
