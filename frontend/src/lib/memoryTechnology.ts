// Flash identifies a family but cannot establish NAND or NOR.
const technologies = new Set(["DRAM","SRAM","NAND","NOR","FLASH","UV EPROM","NON-FLASH EEPROM"]);
export const identifiedTechnology = (label:string) => technologies.has(label.toUpperCase());

export const techZh:Record<string,string> = {"Flash":"闪存","FLASH":"闪存","Other RAM":"其他 RAM","Other ROM":"其他 ROM",
    "Unmounted memory":"未封装存储芯片","Other unmounted memory":"其他未封装存储芯片","Unspecified ICs":"未细分存储芯片","Unallocated (XX)":"未分配（XX）",
    "Multi-component ICs":"多元件集成电路","Multichip ICs":"多芯片集成电路","UV EPROM":"紫外线可擦除 EPROM",
    "Non-flash EEPROM":"非闪存 EEPROM","Other memory":"其他存储芯片"};
