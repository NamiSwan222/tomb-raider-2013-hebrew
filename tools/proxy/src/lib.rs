//! Tirgumim proxy `faultrep.dll` for Tomb Raider (2013, Steam 203160, 32-bit).
//!
//! The game imports `faultrep.dll` (ReportFault); Windows loads a DLL of that name from the game folder first,
//! so this file is loaded on every start. All 18 exports jump straight into the system `faultrep.dll`.
//! (Not `version.dll`: Windows applies an AppCompat shim to TombRaider.exe, and its AcGenral.dll loads the
//! system `version.dll` before the game's own imports are resolved, so a `version.dll` in the game folder
//! is never loaded. `faultrep.dll` is not a KnownDLL and nothing loads it before the game's imports.)
//!
//! It does nothing else unless the Tirgumim launcher started the game (`-tirgumim-he` on the command
//! line, through `steam -applaunch 203160 -tirgumim-he`, or `TIRGUMIM_LANG=he`). Then it reads
//! `<game folder>\tirgumim\he\tirgumim.cfg`:
//!   `TIRGUMIM-TR 1`
//!   `redirect <game file name>=<file in the data folder>`  opening that game file opens ours instead
//!   `overlay <game file name>=<overlay file>`              reads of that file get these bytes laid over
//! An overlay file is binary: repeated (u64 offset, u32 length, bytes). The game's archives are never
//! changed; missing files or lines leave that part English. `-tirgumim_debug` logs opens to
//! `%TEMP%\tirgumim_proxy.log`.
#![allow(non_snake_case, clippy::missing_safety_doc)]

use core::ffi::c_void;
use core::ptr::null_mut;
use core::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::io::Write;
use std::sync::Mutex;

type Bool = i32;
type Handle = *mut c_void;

#[link(name = "kernel32")]
extern "system" {
    fn GetEnvironmentVariableA(name: *const u8, buf: *mut u8, size: u32) -> u32;
    fn GetModuleHandleA(name: *const u8) -> Handle;
    fn GetModuleFileNameA(module: Handle, buf: *mut u8, size: u32) -> u32;
    fn VirtualProtect(addr: *mut c_void, size: usize, new: u32, old: *mut u32) -> Bool;
    fn GetSystemDirectoryA(buf: *mut u8, size: u32) -> u32;
    fn LoadLibraryA(name: *const u8) -> Handle;
    fn GetProcAddress(module: Handle, name: *const u8) -> *mut c_void;
    fn GetCommandLineA() -> *const u8;
    fn SetFilePointerEx(h: Handle, dist: i64, new_pos: *mut i64, method: u32) -> Bool;
}

const INVALID_HANDLE: usize = usize::MAX;

struct Redirect {
    name: Vec<u16>, // lower-case file name or path suffix, starting with '\'
    target_w: Vec<u16>,
    target_a: Vec<u8>,
}

struct Overlay {
    name: Vec<u16>,
    patches: Vec<(u64, Vec<u8>)>, // sorted by offset, non-overlapping
}

static REDIRECTS: Mutex<Vec<Redirect>> = Mutex::new(Vec::new());
static OVERLAYS: Mutex<Vec<Overlay>> = Mutex::new(Vec::new());
static HANDLES: Mutex<Vec<(usize, usize)>> = Mutex::new(Vec::new()); // (handle, overlay index)
static DEBUG: AtomicBool = AtomicBool::new(false);
static REAL_CREATEFILEW: AtomicUsize = AtomicUsize::new(0);
static REAL_CREATEFILEA: AtomicUsize = AtomicUsize::new(0);
static REAL_READFILE: AtomicUsize = AtomicUsize::new(0);
static REAL_CLOSEHANDLE: AtomicUsize = AtomicUsize::new(0);
static REAL_GETATTRSA: AtomicUsize = AtomicUsize::new(0);
static REAL_GETATTRSW: AtomicUsize = AtomicUsize::new(0);
type GetAttrsAFn = unsafe extern "system" fn(*const u8, u32, *mut c_void) -> Bool;
type GetAttrsWFn = unsafe extern "system" fn(*const u16, u32, *mut c_void) -> Bool;

type CreateFileWFn = unsafe extern "system" fn(*const u16, u32, u32, *mut c_void, u32, u32, Handle) -> Handle;
type CreateFileAFn = unsafe extern "system" fn(*const u8, u32, u32, *mut c_void, u32, u32, Handle) -> Handle;
type ReadFileFn = unsafe extern "system" fn(Handle, *mut u8, u32, *mut u32, *mut c_void) -> Bool;
type CloseHandleFn = unsafe extern "system" fn(Handle) -> Bool;

unsafe fn cstr<'a>(p: *const u8) -> &'a [u8] {
    let mut n = 0;
    while *p.add(n) != 0 {
        n += 1;
    }
    core::slice::from_raw_parts(p, n)
}

unsafe fn wstr<'a>(p: *const u16) -> &'a [u16] {
    let mut n = 0;
    while *p.add(n) != 0 {
        n += 1;
    }
    core::slice::from_raw_parts(p, n)
}

fn fold(c: u16) -> u16 {
    if c == b'/' as u16 {
        b'\\' as u16
    } else if (b'A' as u16..=b'Z' as u16).contains(&c) {
        c + 32
    } else {
        c
    }
}

fn ends_with_folded(path: &[u16], suffix: &[u16]) -> bool {
    path.len() >= suffix.len() && path[path.len() - suffix.len()..].iter().zip(suffix).all(|(&a, &b)| fold(a) == b)
}

/// `path` names the file `key` (`\name` from `key()`): a path ending in `\name`, or the bare relative
/// `name`, which is how the game opens its archives (`BIGFILE_ENGLISH.000.tiger`, upper-case).
fn names_file(path: &[u16], key: &[u16]) -> bool {
    ends_with_folded(path, key) || (path.len() + 1 == key.len() && ends_with_folded(path, &key[1..]))
}

fn log(msg: &str) {
    if !DEBUG.load(Ordering::Relaxed) {
        return;
    }
    let path = std::env::temp_dir().join("tirgumim_proxy.log");
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(f, "{msg}");
    }
}

/// Redirect target for `path`, plus the overlay index for it.
fn resolve(path: &[u16]) -> (Option<(Vec<u16>, Vec<u8>)>, Option<usize>) {
    let r = REDIRECTS.lock().ok().and_then(|m| m.iter().find(|m| names_file(path, &m.name)).map(|m| (m.target_w.clone(), m.target_a.clone())));
    let o = OVERLAYS.lock().ok().and_then(|m| m.iter().position(|o| names_file(path, &o.name)));
    (r, o)
}

fn track(h: Handle, overlay: Option<usize>) {
    if let Some(i) = overlay {
        if h as usize != INVALID_HANDLE && !h.is_null() {
            if let Ok(mut l) = HANDLES.lock() {
                l.push((h as usize, i));
            }
        }
    }
}

unsafe extern "system" fn hook_createfilew(
    path: *const u16, access: u32, share: u32, sa: *mut c_void, disp: u32, flags: u32, tmpl: Handle,
) -> Handle {
    let real: CreateFileWFn = core::mem::transmute(REAL_CREATEFILEW.load(Ordering::Relaxed));
    if path.is_null() || access & 0x4000_0000 != 0 {
        return real(path, access, share, sa, disp, flags, tmpl);
    }
    let p = wstr(path);
    let (r, o) = resolve(p);
    if DEBUG.load(Ordering::Relaxed) && ends_with_folded(p, &".tiger".encode_utf16().collect::<Vec<_>>()) {
        log(&format!("CreateFileW {} flags={flags:#x} redirect={} overlay={o:?}", String::from_utf16_lossy(p), r.is_some()));
    }
    let h = match r {
        Some((t, _)) => real(t.as_ptr(), access, share, sa, disp, flags, tmpl),
        None => real(path, access, share, sa, disp, flags, tmpl),
    };
    track(h, o);
    h
}

unsafe extern "system" fn hook_createfilea(
    path: *const u8, access: u32, share: u32, sa: *mut c_void, disp: u32, flags: u32, tmpl: Handle,
) -> Handle {
    let real: CreateFileAFn = core::mem::transmute(REAL_CREATEFILEA.load(Ordering::Relaxed));
    if path.is_null() || access & 0x4000_0000 != 0 {
        return real(path, access, share, sa, disp, flags, tmpl);
    }
    let wide: Vec<u16> = cstr(path).iter().map(|&b| b as u16).collect();
    let (r, o) = resolve(&wide);
    if DEBUG.load(Ordering::Relaxed) && ends_with_folded(&wide, &".tiger".encode_utf16().collect::<Vec<_>>()) {
        log(&format!("CreateFileA {} flags={flags:#x} redirect={} overlay={o:?}", String::from_utf16_lossy(&wide), r.is_some()));
    }
    let h = match r {
        Some((_, t)) => real(t.as_ptr(), access, share, sa, disp, flags, tmpl),
        None => real(path, access, share, sa, disp, flags, tmpl),
    };
    track(h, o);
    h
}

// The game takes each archive's size from GetFileAttributesExA before it reads, and refuses reads past it:
// a redirected file must report its own size (the patch3 copy is longer than the original).
unsafe extern "system" fn hook_getattrsa(path: *const u8, level: u32, info: *mut c_void) -> Bool {
    let real: GetAttrsAFn = core::mem::transmute(REAL_GETATTRSA.load(Ordering::Relaxed));
    if path.is_null() {
        return real(path, level, info);
    }
    let wide: Vec<u16> = cstr(path).iter().map(|&b| b as u16).collect();
    let r = resolve(&wide).0;
    if DEBUG.load(Ordering::Relaxed) && ends_with_folded(&wide, &".tiger".encode_utf16().collect::<Vec<_>>()) {
        log(&format!("GetFileAttributesExA {} redirect={}", String::from_utf16_lossy(&wide), r.is_some()));
    }
    match r {
        Some((_, t)) => real(t.as_ptr(), level, info),
        None => real(path, level, info),
    }
}

unsafe extern "system" fn hook_getattrsw(path: *const u16, level: u32, info: *mut c_void) -> Bool {
    let real: GetAttrsWFn = core::mem::transmute(REAL_GETATTRSW.load(Ordering::Relaxed));
    if path.is_null() {
        return real(path, level, info);
    }
    match resolve(wstr(path)).0 {
        Some((t, _)) => real(t.as_ptr(), level, info),
        None => real(path, level, info),
    }
}

/// Lays the overlay patches over `buf` = bytes [pos, pos+n) of the file.
fn apply(patches: &[(u64, Vec<u8>)], pos: u64, buf: &mut [u8]) {
    let end = pos + buf.len() as u64;
    // first patch that may end after pos
    let mut i = patches.partition_point(|(off, b)| off + b.len() as u64 <= pos);
    while i < patches.len() && patches[i].0 < end {
        let (off, bytes) = &patches[i];
        let a = (*off).max(pos);
        let b = (off + bytes.len() as u64).min(end);
        if a < b {
            buf[(a - pos) as usize..(b - pos) as usize].copy_from_slice(&bytes[(a - off) as usize..(b - off) as usize]);
        }
        i += 1;
    }
}

unsafe extern "system" fn hook_readfile(h: Handle, buf: *mut u8, len: u32, read: *mut u32, ov: *mut c_void) -> Bool {
    let real: ReadFileFn = core::mem::transmute(REAL_READFILE.load(Ordering::Relaxed));
    let idx = HANDLES.lock().ok().and_then(|l| l.iter().find(|(x, _)| *x == h as usize).map(|&(_, i)| i));
    let Some(idx) = idx else { return real(h, buf, len, read, ov) };
    let pos: u64 = if ov.is_null() {
        let mut p = 0i64;
        if SetFilePointerEx(h, 0, &mut p, 1) == 0 {
            return real(h, buf, len, read, ov);
        }
        p as u64
    } else {
        let o = ov as *const u32; // OVERLAPPED: Internal, InternalHigh, Offset, OffsetHigh
        (*o.add(2) as u64) | ((*o.add(3) as u64) << 32)
    };
    let mut got = 0u32;
    let ok = real(h, buf, len, if read.is_null() { &mut got } else { read }, ov);
    let n = if read.is_null() { got } else { *read };
    if ok == 0 && !ov.is_null() {
        log("ReadFile: pending overlapped read on an overlay file (not patched)");
    }
    if DEBUG.load(Ordering::Relaxed) && (ok == 0 || n < len || has_arg(b"-tirgumim_debugreads")) {
        log(&format!("ReadFile overlay {idx} pos={pos:#x} len={len:#x} got={n:#x} ok={ok}"));
    }
    if ok != 0 && n > 0 {
        if let Ok(ovs) = OVERLAYS.lock() {
            if let Some(o) = ovs.get(idx) {
                apply(&o.patches, pos, core::slice::from_raw_parts_mut(buf, n as usize));
            }
        }
    }
    ok
}

unsafe extern "system" fn hook_closehandle(h: Handle) -> Bool {
    if let Ok(mut l) = HANDLES.lock() {
        l.retain(|&(x, _)| x != h as usize);
    }
    let real: CloseHandleFn = core::mem::transmute(REAL_CLOSEHANDLE.load(Ordering::Relaxed));
    real(h)
}

/// Replace `func` imported from `dll` in the main executable's import table (PE32). Returns the old pointer.
unsafe fn patch_iat(dll: &[u8], func: &[u8], new: usize) -> usize {
    let base = GetModuleHandleA(core::ptr::null()) as *const u8;
    if base.is_null() {
        return 0;
    }
    let rd32 = |off: usize| core::ptr::read_unaligned(base.add(off) as *const u32) as usize;
    let nt = rd32(0x3c);
    if rd32(nt) != 0x4550 || core::ptr::read_unaligned(base.add(nt + 24) as *const u16) != 0x10b {
        return 0;
    }
    let imp = rd32(nt + 24 + 96 + 8);
    if imp == 0 {
        return 0;
    }
    let mut d = imp;
    loop {
        let oft = rd32(d);
        let name = rd32(d + 12);
        let ft = rd32(d + 16);
        if name == 0 && ft == 0 {
            break;
        }
        if cstr(base.add(name)).eq_ignore_ascii_case(dll) {
            let lookup = if oft != 0 { oft } else { ft };
            let mut i = 0usize;
            loop {
                let ent = rd32(lookup + i * 4);
                if ent == 0 {
                    break;
                }
                if ent & 0x8000_0000 == 0 && cstr(base.add(ent + 2)) == func {
                    let slot = base.add(ft + i * 4) as *mut usize;
                    let mut old = 0u32;
                    if VirtualProtect(slot as *mut c_void, 4, 0x04, &mut old) == 0 {
                        return 0;
                    }
                    let prev = core::ptr::read(slot);
                    core::ptr::write(slot, new);
                    VirtualProtect(slot as *mut c_void, 4, old, &mut old);
                    return prev;
                }
                i += 1;
            }
        }
        d += 20;
    }
    0
}

fn key(name: &str) -> Vec<u16> {
    let n = name.trim().trim_start_matches(['\\', '/']);
    "\\".encode_utf16().chain(n.encode_utf16()).map(fold).collect()
}

/// Binary overlay file: repeated (u64 offset, u32 length, bytes).
fn parse_overlay(data: &[u8]) -> Option<Vec<(u64, Vec<u8>)>> {
    let mut out = Vec::new();
    let mut p = 0usize;
    while p < data.len() {
        let off = u64::from_le_bytes(data.get(p..p + 8)?.try_into().ok()?);
        let len = u32::from_le_bytes(data.get(p + 8..p + 12)?.try_into().ok()?) as usize;
        out.push((off, data.get(p + 12..p + 12 + len)?.to_vec()));
        p += 12 + len;
    }
    out.sort_by_key(|x| x.0);
    Some(out)
}

fn parse_config(text: &str, dir: &str) -> (Vec<Redirect>, Vec<Overlay>) {
    let mut reds = Vec::new();
    let mut ovs = Vec::new();
    let mut lines = text.lines();
    if lines.next().map(|l| l.trim().trim_start_matches('\u{feff}')) != Some("TIRGUMIM-TR 1") {
        return (reds, ovs);
    }
    for line in lines {
        let line = line.trim();
        let Some((kind, rest)) = line.split_once(' ') else { continue };
        let Some((game, file)) = rest.split_once('=') else { continue };
        let target = format!("{dir}\\{}", file.trim());
        match kind {
            "redirect" if std::path::Path::new(&target).is_file() => {
                let mut target_w: Vec<u16> = target.encode_utf16().collect();
                target_w.push(0);
                let mut target_a = target.clone().into_bytes();
                target_a.push(0);
                reds.push(Redirect { name: key(game), target_w, target_a });
            }
            "overlay" => {
                if let Some(patches) = std::fs::read(&target).ok().and_then(|d| parse_overlay(&d)) {
                    ovs.push(Overlay { name: key(game), patches });
                }
            }
            _ => {}
        }
    }
    (reds, ovs)
}

unsafe fn data_dir() -> Option<String> {
    let mut buf = [0u8; 1024];
    let n = GetEnvironmentVariableA(b"TIRGUMIM_DATA_DIR\0".as_ptr(), buf.as_mut_ptr(), buf.len() as u32) as usize;
    if n > 0 && n < buf.len() {
        return Some(String::from_utf8_lossy(&buf[..n]).trim_end_matches(['\\', '/']).to_string());
    }
    let n = GetModuleFileNameA(null_mut(), buf.as_mut_ptr(), buf.len() as u32) as usize;
    if n == 0 || n >= buf.len() {
        return None;
    }
    let exe = String::from_utf8_lossy(&buf[..n]).to_string();
    let dir = &exe[..exe.rfind(['\\', '/'])?];
    Some(format!("{dir}\\tirgumim\\he"))
}

unsafe fn has_arg(arg: &[u8]) -> bool {
    let cmd = cstr(GetCommandLineA()).to_ascii_lowercase();
    cmd.split(|&c| c == b' ' || c == b'\t' || c == b'"').any(|t| t == arg)
}

unsafe fn started_for_hebrew() -> bool {
    if has_arg(b"-tirgumim-he") {
        return true;
    }
    let mut lang = [0u8; 16];
    let n = GetEnvironmentVariableA(b"TIRGUMIM_LANG\0".as_ptr(), lang.as_mut_ptr(), lang.len() as u32) as usize;
    n > 0 && n < lang.len() && lang[..n].eq_ignore_ascii_case(b"he")
}

unsafe fn activate() {
    if !started_for_hebrew() {
        return;
    }
    DEBUG.store(has_arg(b"-tirgumim_debug"), Ordering::Relaxed);
    let Some(dir) = data_dir() else { return };
    let Ok(text) = std::fs::read_to_string(format!("{dir}\\tirgumim.cfg")) else { return };
    let (reds, ovs) = parse_config(&text, &dir);
    log(&format!("activate: {} redirects, {} overlays ({} patches)", reds.len(), ovs.len(), ovs.iter().map(|o| o.patches.len()).sum::<usize>()));
    if reds.is_empty() && ovs.is_empty() {
        return;
    }
    if let Ok(mut m) = REDIRECTS.lock() {
        *m = reds;
    }
    if let Ok(mut m) = OVERLAYS.lock() {
        *m = ovs;
    }
    for (func, hook, slot) in [
        (&b"CreateFileW"[..], hook_createfilew as *const () as usize, &REAL_CREATEFILEW),
        (&b"CreateFileA"[..], hook_createfilea as *const () as usize, &REAL_CREATEFILEA),
        (&b"ReadFile"[..], hook_readfile as *const () as usize, &REAL_READFILE),
        (&b"CloseHandle"[..], hook_closehandle as *const () as usize, &REAL_CLOSEHANDLE),
        (&b"GetFileAttributesExA"[..], hook_getattrsa as *const () as usize, &REAL_GETATTRSA),
        (&b"GetFileAttributesExW"[..], hook_getattrsw as *const () as usize, &REAL_GETATTRSW),
    ] {
        let real = GetProcAddress(GetModuleHandleA(b"kernel32.dll\0".as_ptr()), [func, b"\0"].concat().as_ptr()) as usize;
        slot.store(real, Ordering::Relaxed);
        let prev = patch_iat(b"KERNEL32.dll", func, hook);
        if prev != 0 {
            slot.store(prev, Ordering::Relaxed);
        }
    }
}

// ---------- faultrep.dll forwarding ----------
// All 18 exports of the system faultrep.dll (ordinals 1-18, 1 and 2 without a name; exports.def keeps the
// same names and ordinals) jump through TIRGUMIM_SLOTS[ordinal - 1].

#[no_mangle]
pub static mut TIRGUMIM_SLOTS: [usize; 18] = [0; 18];

unsafe fn load_real() {
    let mut path = [0u8; 600];
    let n = GetSystemDirectoryA(path.as_mut_ptr(), 560) as usize;
    if n == 0 || n >= 560 {
        return;
    }
    let tail = b"\\faultrep.dll\0";
    path[n..n + tail.len()].copy_from_slice(tail);
    let m = LoadLibraryA(path.as_ptr());
    if m.is_null() {
        return;
    }
    for i in 0..18 {
        TIRGUMIM_SLOTS[i] = GetProcAddress(m, (i + 1) as *const u8) as usize;
    }
}

#[cfg(target_arch = "x86")]
core::arch::global_asm!(
    ".globl _tg_ord1", "_tg_ord1: jmp dword ptr [{s} + 0]",
    ".globl _tg_ord2", "_tg_ord2: jmp dword ptr [{s} + 4]",
    ".globl _tg_ord3", "_tg_ord3: jmp dword ptr [{s} + 8]",
    ".globl _tg_ord4", "_tg_ord4: jmp dword ptr [{s} + 12]",
    ".globl _tg_ord5", "_tg_ord5: jmp dword ptr [{s} + 16]",
    ".globl _tg_ord6", "_tg_ord6: jmp dword ptr [{s} + 20]",
    ".globl _tg_ord7", "_tg_ord7: jmp dword ptr [{s} + 24]",
    ".globl _tg_ord8", "_tg_ord8: jmp dword ptr [{s} + 28]",
    ".globl _tg_ord9", "_tg_ord9: jmp dword ptr [{s} + 32]",
    ".globl _tg_ord10", "_tg_ord10: jmp dword ptr [{s} + 36]",
    ".globl _tg_ord11", "_tg_ord11: jmp dword ptr [{s} + 40]",
    ".globl _tg_ord12", "_tg_ord12: jmp dword ptr [{s} + 44]",
    ".globl _tg_ord13", "_tg_ord13: jmp dword ptr [{s} + 48]",
    ".globl _tg_ord14", "_tg_ord14: jmp dword ptr [{s} + 52]",
    ".globl _tg_ord15", "_tg_ord15: jmp dword ptr [{s} + 56]",
    ".globl _tg_ord16", "_tg_ord16: jmp dword ptr [{s} + 60]",
    ".globl _tg_ord17", "_tg_ord17: jmp dword ptr [{s} + 64]",
    ".globl _tg_ord18", "_tg_ord18: jmp dword ptr [{s} + 68]",
    s = sym TIRGUMIM_SLOTS,
);

#[no_mangle]
pub unsafe extern "system" fn DllMain(_inst: Handle, reason: u32, _res: *mut c_void) -> Bool {
    if reason == 1 {
        load_real();
        activate();
    }
    1
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn overlay_apply() {
        let mut data = Vec::new();
        for (off, b) in [(10u64, b"AB".to_vec()), (2u64, b"xyz".to_vec())] {
            data.extend_from_slice(&off.to_le_bytes());
            data.extend_from_slice(&(b.len() as u32).to_le_bytes());
            data.extend_from_slice(&b);
        }
        let p = parse_overlay(&data).unwrap();
        assert_eq!(p[0].0, 2);
        let mut buf = vec![b'.'; 10];
        apply(&p, 3, &mut buf); // bytes 3..13
        assert_eq!(&buf, b"yz.....AB.");
        let k = key("bigfile_ENGLISH.000.tiger");
        let path: Vec<u16> = "D:\\Games\\Tomb Raider\\BIGFILE_english.000.TIGER".encode_utf16().collect();
        assert!(names_file(&path, &k));
        let w = |s: &str| s.encode_utf16().collect::<Vec<u16>>();
        assert!(names_file(&w("BIGFILE_ENGLISH.000.tiger"), &k));
        assert!(!names_file(&w("XBIGFILE_ENGLISH.000.tiger"), &k));
        assert!(!names_file(&w("bigfile_JAPANESE.000.tiger"), &k));
        assert!(!names_file(&w("ENGLISH.000.tiger"), &k));
    }
}
