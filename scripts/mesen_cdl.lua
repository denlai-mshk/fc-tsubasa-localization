local out = assert(os.getenv("CT1_TRACE_DIR"), "CT1_TRACE_DIR is required")
local source = assert(os.getenv("CT1_CDL_BASE_SCRIPT"), "CT1_CDL_BASE_SCRIPT is required")
local stop = emu.stop
local opcodes = {}

emu.addMemoryCallback(function(address)
    local physical = assert(emu.convertAddress(address))
    assert(physical.memType == emu.memType.nesPrgRom, "Execution is not mapped to PRG ROM")
    local views = opcodes[physical.address]
    if not views then
        views = {}
        opcodes[physical.address] = views
    end
    views[address] = true
end, emu.callbackType.exec, 0x8000, 0xFFFF, emu.cpuType.nes)

emu.stop = function(code)
    if code == 0 then
        local cdl = emu.getCdlData(assert(emu.memType.nesPrgRom))
        local file = assert(io.open(out .. "\\prg.cdl", "wb"))
        local chunk = {}
        local offset = 0
        while cdl[offset] ~= nil do
            chunk[#chunk + 1] = string.char(cdl[offset])
            offset = offset + 1
            if #chunk == 8192 then
                assert(file:write(table.concat(chunk)))
                chunk = {}
            end
        end
        if #chunk > 0 then assert(file:write(table.concat(chunk))) end
        assert(file:close())
        assert(offset > 0, "Mesen returned empty PRG CDL data")
        local instructions = assert(io.open(out .. "\\prg_opcodes.tsv", "wb"))
        assert(instructions:write("prg_offset\tcpu_address\n"))
        for address = 0, offset - 1 do
            if opcodes[address] then
                local views = {}
                for pc in pairs(opcodes[address]) do views[#views + 1] = pc end
                table.sort(views)
                for _, pc in ipairs(views) do
                    assert(instructions:write(string.format("%05X\t%04X\n", address, pc)))
                end
            end
        end
        assert(instructions:close())
    end
    stop(code)
end

local input = assert(io.open(source, "rb"))
local script = assert(input:read("*a"))
assert(input:close())
local snapshot = assert(io.open(out .. "\\cdl_base_script.lua", "wb"))
assert(snapshot:write(script))
assert(snapshot:close())
assert(load(script, "@" .. source))()
