import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { NES, Controller } from "jsnes";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const romPath = process.argv[2] || path.join(root, "Captain Tsubasa (Japan).nes");
const output = process.argv[3] || path.join(root, "build", "trace");
const actions = process.argv.slice(4);
fs.mkdirSync(output, { recursive: true });

let frame = 0;
let pixels;
const nes = new NES({
  emulateSound: false,
  onFrame(buffer) {
    frame++;
    pixels = Uint32Array.from(buffer);
  },
});
nes.loadROM(fs.readFileSync(romPath).toString("latin1"));
const prg = [0, nes.rom.romCount - 1];
const chr = [0, 1];
const mapper = nes.mmap;
const loadPrg = mapper.loadRomBank.bind(mapper);
mapper.loadRomBank = (bank, address) => {
  prg[(address - 0x8000) >> 14] = bank % nes.rom.romCount;
  return loadPrg(bank, address);
};
const loadChr = mapper.loadVromBank.bind(mapper);
mapper.loadVromBank = (bank, address) => {
  chr[address >> 12] = bank % nes.rom.vromCount;
  return loadChr(bank, address);
};

const writes = new Map();
const writeVram = nes.ppu.vramWrite.bind(nes.ppu);
nes.ppu.vramWrite = (value) => {
  const address = nes.ppu.vramAddress & 0x3fff;
  if (address >= 0x2000 && address < 0x3000) {
    const pc = nes.cpu.REG_PC;
    const key = `${pc}:${address}:${value}`;
    if (!writes.has(key)) {
      writes.set(key, { pc, address, value, frame, prg: [...prg] });
    }
  }
  return writeVram(value);
};

function wait(frames) {
  for (let i = 0; i < frames; i++) nes.frame();
}

function snapshot(label) {
  const rgb = Buffer.alloc(256 * 240 * 3);
  for (let i = 0; i < pixels.length; i++) {
    rgb[3 * i] = pixels[i] & 255;
    rgb[3 * i + 1] = (pixels[i] >> 8) & 255;
    rgb[3 * i + 2] = (pixels[i] >> 16) & 255;
  }
  fs.writeFileSync(path.join(output, `${label}.ppm`), Buffer.concat([
    Buffer.from("P6\n256 240\n255\n"), rgb,
  ]));
  fs.writeFileSync(path.join(output, `${label}.ram`), nes.cpu.mem.subarray(0, 0x800));
  fs.writeFileSync(path.join(output, `${label}.ppu`), nes.ppu.vramMem);
  fs.writeFileSync(path.join(output, `${label}.json`), JSON.stringify({
    frame, prg, chr,
    pattern: nes.ppu.f_bgPatternTable,
    writes: [...writes.values()],
  }));
  console.log(`${label}: frame=${frame} PRG=${prg} CHR=${chr}`);
}

wait(250);
snapshot("00-boot");
for (let i = 0; i < actions.length; i++) {
  const [name, delay = "180"] = actions[i].split(":");
  const button = Controller[`BUTTON_${name.toUpperCase()}`];
  if (name !== "wait") {
    if (button === undefined) throw new Error(`Unknown button: ${name}`);
    nes.buttonDown(1, button);
    wait(2);
    nes.buttonUp(1, button);
  }
  wait(Number(delay));
  snapshot(`${String(i + 1).padStart(2, "0")}-${name}`);
}
