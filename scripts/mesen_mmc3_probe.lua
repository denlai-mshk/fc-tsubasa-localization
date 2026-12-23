local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local frames = 0
emu.addEventCallback(function()
    frames = frames + 1
    assert(frames < 120, "MMC3 homebrew probe did not finish")
    if emu.read(0x60FF, emu.memType.nesDebug) ~= 0xA5 then return end
    local file = assert(io.open(out .. "\\result.txt", "wb"))
    local function record(label, addresses, kind, expected)
        local values = {}
        for _, address in ipairs(addresses) do
            values[#values + 1] = string.format("%02X", emu.read(address, kind))
        end
        local actual = table.concat(values, " ")
        assert(file:write(label .. "=" .. actual .. "\n"))
        assert(actual == expected, label .. ": expected " .. expected .. "; got " .. actual)
    end
    record("prg_mode0", {0x6000, 0x6001, 0x6002, 0x6003}, emu.memType.nesDebug, "04 05 1E 1F")
    record("prg_mode1", {0x6004, 0x6005, 0x6006, 0x6007}, emu.memType.nesDebug, "1E 05 04 1F")
    record("chr_ppu_readback", {0x6010, 0x6011, 0x6012}, emu.memType.nesDebug, "55 AA C3")
    record("chr_physical", {0x20000, 0x00000, 0x3FC00}, assert(emu.memType.nesChrRam), "55 AA C3")
    assert(file:close())
    file = assert(io.open(out .. "\\mapper_result.txt", "wb"))
    record("native_prg", {0x6020, 0x6021, 0x6022, 0x6023}, emu.memType.nesDebug, "1E 0A 0B 1F")
    record("native_chr", {0x6030, 0x6031, 0x6032, 0x6033, 0x6034, 0x6035, 0x6036, 0x6037},
        emu.memType.nesDebug, "34 35 36 37 78 79 7A 7B")
    record("native_mirroring", {0x6040, 0x6041, 0x6042, 0x6043}, emu.memType.nesDebug, "55 AA CC CC")
    record("native_status", {0x6044}, emu.memType.nesDebug, "00")
    assert(file:close())
    local complete = assert(io.open(out .. "\\completed.txt", "wb"))
    assert(complete:write("all hardware and native-protocol probes completed\n"))
    assert(complete:close())
    emu.stop(0)
end, emu.eventType.endFrame)
