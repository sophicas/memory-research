import { useEffect, useId, useRef, useState } from "react";

export type MapOption = { code: string; label: string; terms: string; codes: string[] };

export function MapSearch({label, items, empty, onPick, disabled}: {
  label: string; items: MapOption[]; empty: string; disabled?: boolean;
  onPick: (code: string, input: HTMLInputElement) => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [query,setQuery] = useState("");
  const [active,setActive] = useState(0);
  const [open,setOpen] = useState(false);
  const words = query.toUpperCase().split(/[\s→↔-]+/).filter(Boolean);
  const matches = !open ? [] : items.filter(row=>words.every(word=>row.terms.includes(word)))
    .sort((a,b)=>Number(b.codes.includes(words[0]))-Number(a.codes.includes(words[0])));
  const index = Math.min(active,matches.length-1);
  useEffect(()=>{
    const menu = list.current;
    const row = menu?.children[index] as HTMLElement | undefined;
    if (!menu || !row) return;
    if (row.offsetTop < menu.scrollTop) menu.scrollTop = row.offsetTop;
    else if (row.offsetTop + row.offsetHeight > menu.scrollTop + menu.clientHeight)
      menu.scrollTop = row.offsetTop + row.offsetHeight - menu.clientHeight;
  },[open,index,query]);
  useEffect(()=>{ if (disabled) setOpen(false); },[disabled]);
  function close() {
    setQuery("");
    setActive(0);
    setOpen(false);
  }
  function pick(code:string) {
    close();
    if (input.current) onPick(code,input.current);
  }
  return <div className="relative">
    <input ref={input} type="text" role="combobox" aria-label={label} placeholder={label+"…"}
      aria-expanded={open} aria-autocomplete="list" aria-controls={open?id:undefined}
      aria-activedescendant={index>=0?id+"-"+index:undefined}
      className="w-36 rounded border border-slate-300 bg-white px-2 py-1 disabled:opacity-50"
      disabled={disabled} value={query} autoComplete="off" onBlur={close}
      onChange={e=>{setQuery(e.target.value); setActive(0); setOpen(true);}}
      onClick={()=>setOpen(true)}
      onKeyDown={e=>{
        if (e.nativeEvent.isComposing) return;
        if (e.key==="Escape" && open) {
          e.stopPropagation(); e.preventDefault(); close();
        } else if (e.key==="Enter" && matches[index]) {
          e.preventDefault(); pick(matches[index].code);
        } else if (e.key==="ArrowDown" || e.key==="ArrowUp") {
          e.preventDefault();
          if (!open) { setOpen(true); setActive(0); }
          else if (matches.length) setActive((index+(e.key==="ArrowDown"?1:-1)+matches.length)%matches.length);
        }
      }}/>
    {open && <div ref={list} id={id} role="listbox" aria-label={label}
      className="absolute top-full left-0 z-30 mt-1 max-h-56 overflow-y-auto overscroll-contain rounded border bg-white shadow-lg"
      style={{width: Math.min(290,window.innerWidth-32),
        left:Math.min(0,window.innerWidth-16-(input.current?.getBoundingClientRect().left??0)-Math.min(290,window.innerWidth-32))}}>
      {matches.map((item,i)=><div key={item.code} role="option" id={id+"-"+i}
        aria-selected={i===index} onMouseDown={e=>e.preventDefault()} onClick={()=>pick(item.code)}
        className="flex min-h-11 cursor-pointer items-center px-3 py-2 hover:bg-slate-100 aria-selected:bg-sky-100">
        {item.label}
      </div>)}
      {!matches.length && <div role="option" aria-selected={false} aria-disabled="true" className="p-3">{empty}</div>}
    </div>}
  </div>;
}
